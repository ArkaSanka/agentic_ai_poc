import { spawn, ChildProcessWithoutNullStreams } from "child_process";
import path from "path";
import { fileURLToPath } from "url";
import { beforeAll, afterAll, describe, it, expect } from "vitest";
import { firstValueFrom, toArray } from "rxjs";
import { EventType, type BaseEvent } from "@ag-ui/client";
import { TemporalAgent } from "../temporalAgent.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PYTHON_BIN = path.resolve(__dirname, "../../temporal_worker/.venv/bin/python");
const FAKE_WORKER_SCRIPT = path.resolve(__dirname, "fixtures/fake_worker.py");

let workerProcess: ChildProcessWithoutNullStreams;

beforeAll(async () => {
  workerProcess = spawn(PYTHON_BIN, [FAKE_WORKER_SCRIPT], {
    env: { ...process.env, REDIS_URL: "redis://localhost:6379", TEMPORAL_ADDRESS: "localhost:7233" },
  });

  await new Promise<void>((resolve, reject) => {
    const timeout = setTimeout(() => reject(new Error("fake worker did not start in time")), 15000);
    workerProcess.stdout.on("data", (data) => {
      if (data.toString().includes("FAKE_WORKER_READY")) {
        clearTimeout(timeout);
        resolve();
      }
    });
    workerProcess.stderr.on("data", (data) => process.stderr.write(`[fake_worker] ${data}`));
    workerProcess.on("error", reject);
  });
}, 20000);

afterAll(() => {
  workerProcess?.kill();
});

describe("TemporalAgent", () => {
  it("starts a real workflow and emits AG-UI text events sourced from Redis Streams", async () => {
    const agent = new TemporalAgent();

    const events = await firstValueFrom(
      agent
        .run({
          threadId: "thread-1",
          runId: "run-" + Date.now(),
          state: {},
          messages: [
            { id: "m1", role: "user", content: "what is our loan threshold?" },
          ],
          tools: [],
          context: [],
          forwardedProps: {},
        } as never)
        .pipe(toArray())
    );

    const types = events.map((e) => e.type);
    expect(types[0]).toBe(EventType.RUN_STARTED);
    expect(types).toContain(EventType.TEXT_MESSAGE_START);
    expect(types).toContain(EventType.TEXT_MESSAGE_CONTENT);
    expect(types).toContain(EventType.TEXT_MESSAGE_END);
    expect(types.at(-1)).toBe(EventType.RUN_FINISHED);

    const contentEvents = events.filter(
      (e): e is BaseEvent & { delta: string } => e.type === EventType.TEXT_MESSAGE_CONTENT
    );
    expect(contentEvents.length).toBeGreaterThan(0);
    expect(contentEvents[0].delta).toContain("what is our loan threshold?");
  }, 30000);
});
