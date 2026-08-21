import { createHash, randomUUID } from "crypto";
import { Observable } from "rxjs";
import { AbstractAgent, EventType, type BaseEvent, type RunAgentInput } from "@ag-ui/client";
import { Client, Connection, type WorkflowHandle } from "@temporalio/client";
import { OpenTelemetryWorkflowClientInterceptor } from "@temporalio/interceptors-opentelemetry";
import { Redis } from "ioredis";

const TEMPORAL_ADDRESS = process.env.TEMPORAL_ADDRESS ?? "localhost:7233";
const TASK_QUEUE = process.env.TEMPORAL_TASK_QUEUE ?? "bank-intelligence-task-queue";
const REDIS_URL = process.env.REDIS_URL ?? "redis://localhost:6379";
const STREAM_TIMEOUT_MS = 60_000;

function extractLatestUserText(messages: RunAgentInput["messages"]): string {
  for (let i = messages.length - 1; i >= 0; i--) {
    const message = messages[i] as { role?: string; content?: string };
    if (message.role === "user" && typeof message.content === "string") {
      return message.content;
    }
  }
  return "";
}

// Namespaces the client-supplied threadId by the caller's identity so two
// different users can never collide on the same Temporal session workflow or
// Redis conversation-history key, even if they happen to pick the same
// client-side threadId. Hashed rather than using the raw token so the token
// itself never lands in a Temporal workflow ID or Redis key (both visible via
// the Temporal UI / redis-cli).
function scopeThreadId(threadId: string, sessionToken: string | undefined): string {
  const scope = sessionToken
    ? createHash("sha256").update(sessionToken).digest("hex").slice(0, 16)
    : "anon";
  return `${scope}:${threadId}`;
}

/**
 * Bridges CopilotKit's AG-UI agent protocol to the Temporal workflow layer
 * instead of a direct LLM adapter: signalWithStart delivers each chat turn to
 * one long-lived BankIntelligenceWorkflow per thread (starting it on the
 * first turn, signaling the same running execution on every turn after), then
 * reads the turn's Redis Stream via a consumer group (not Pub/Sub — a
 * reconnect resumes cleanly instead of losing whatever was published while
 * disconnected) and re-emits entries as AG-UI text-message events.
 */
export class TemporalAgent extends AbstractAgent {
  private client: Client | null = null;

  private async getClient(): Promise<Client> {
    if (!this.client) {
      const connection = await Connection.connect({ address: TEMPORAL_ADDRESS });
      // Injects the active OTel span context into workflow-start headers so
      // temporal_worker's TracingInterceptor (worker.py) continues this
      // request's trace instead of starting a disconnected one.
      this.client = new Client({
        connection,
        interceptors: { workflow: [new OpenTelemetryWorkflowClientInterceptor()] },
      });
    }
    return this.client;
  }

  run(input: RunAgentInput): Observable<BaseEvent> {
    return new Observable<BaseEvent>((subscriber) => {
      const { threadId, messages } = input;
      const runId = input.runId ?? randomUUID();
      const userText = extractLatestUserText(messages);
      // Populated via the CopilotKit provider's `properties` prop on the
      // frontend, forwarded here as RunAgentInput.forwardedProps — see
      // frontend/app/page.tsx. Absent for an unauthenticated/anonymous chat.
      const sessionToken = input.forwardedProps?.sessionToken as string | undefined;
      const scopedThreadId = scopeThreadId(threadId, sessionToken);

      (async () => {
        const client = await this.getClient();
        // signalWithStart is atomic: the first turn for a thread starts the
        // workflow and delivers this turn's signal in one call; every turn
        // after just signals the same still-running execution. If a prior
        // session already idle-timed-out, this transparently starts a fresh
        // one under the same workflow ID. Keyed by scopedThreadId, not the
        // raw client-supplied threadId, so one user can never land on
        // another's session workflow.
        const handle: WorkflowHandle = await client.workflow.signalWithStart("BankIntelligenceWorkflow", {
          taskQueue: TASK_QUEUE,
          workflowId: `chat-session-${scopedThreadId}`,
          args: [scopedThreadId],
          signal: "submit_message",
          signalArgs: [userText, runId, sessionToken ?? null],
        });

        subscriber.next({ type: EventType.RUN_STARTED, threadId, runId } as BaseEvent);

        const messageId = randomUUID();
        const redis = new Redis(REDIS_URL);
        const streamKey = `run-progress:${runId}`;
        const groupName = `sidecar-${runId}`;

        try {
          await redis.xgroup("CREATE", streamKey, groupName, "0", "MKSTREAM").catch((err: Error) => {
            if (!String(err).includes("BUSYGROUP")) throw err;
          });

          subscriber.next({
            type: EventType.TEXT_MESSAGE_START,
            messageId,
            role: "assistant",
          } as BaseEvent);

          let done = false;
          let sentAnyContent = false;
          const deadline = Date.now() + STREAM_TIMEOUT_MS;

          while (!done && Date.now() < deadline) {
            const results = (await redis.xreadgroup(
              "GROUP",
              groupName,
              "sidecar-consumer",
              "COUNT",
              10,
              "BLOCK",
              2000,
              "STREAMS",
              streamKey,
              ">"
            )) as [string, [string, string[]][]][] | null;

            if (results) {
              for (const [, entries] of results) {
                for (const [entryId, fields] of entries) {
                  const fieldMap: Record<string, string> = {};
                  for (let i = 0; i < fields.length; i += 2) {
                    fieldMap[fields[i]] = fields[i + 1];
                  }
                  await redis.xack(streamKey, groupName, entryId);

                  if (fieldMap.node === "__complete__") {
                    done = true;
                  } else if (fieldMap.response) {
                    sentAnyContent = true;
                    subscriber.next({
                      type: EventType.TEXT_MESSAGE_CONTENT,
                      messageId,
                      delta: fieldMap.response,
                    } as BaseEvent);
                  }
                }
              }
            }
          }

          // Second, independent backstop: if the stream never delivered a
          // terminal event, fall back to querying the session workflow for
          // this turn's stored result. handle.result() no longer works here —
          // the workflow now outlives a single turn, so it won't resolve
          // until the whole session idle-times-out. The query only reflects
          // state already recorded, so poll briefly rather than checking once.
          let finalResult: { response?: string } | undefined;
          if (!done || !sentAnyContent) {
            const queryDeadline = Date.now() + 10_000;
            while (!finalResult && Date.now() < queryDeadline) {
              finalResult = (await handle.query("get_result", runId)) as
                | { response?: string }
                | undefined;
              if (!finalResult) {
                await new Promise((resolve) => setTimeout(resolve, 500));
              }
            }
            if (finalResult?.response && !sentAnyContent) {
              subscriber.next({
                type: EventType.TEXT_MESSAGE_CONTENT,
                messageId,
                delta: finalResult.response,
              } as BaseEvent);
            }
          }

          subscriber.next({ type: EventType.TEXT_MESSAGE_END, messageId } as BaseEvent);
          subscriber.next({
            type: EventType.RUN_FINISHED,
            threadId,
            runId,
            result: finalResult,
          } as BaseEvent);
          subscriber.complete();
        } finally {
          redis.disconnect();
        }
      })().catch((err: unknown) => {
        subscriber.next({
          type: EventType.RUN_ERROR,
          message: err instanceof Error ? err.message : String(err),
        } as BaseEvent);
        subscriber.error(err);
      });
    });
  }
}
