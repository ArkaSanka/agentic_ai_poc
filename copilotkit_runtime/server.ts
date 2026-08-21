import express from "express";
import cors from "cors";
import { Readable } from "node:stream";
import type { ReadableStream as WebReadableStream } from "node:stream/web";
import { CopilotRuntime, createCopilotRuntimeHandler } from "@copilotkit/runtime/v2";
import { TemporalAgent } from "./temporalAgent.js";

const app = express();
app.use(cors());

const BASE_PATH = "/copilotkit";

const runtime = new CopilotRuntime({
  agents: {
    default: new TemporalAgent(),
  },
});

const handler = createCopilotRuntimeHandler({ runtime, basePath: BASE_PATH });

// Express (Node's http req/res) -> Web fetch Request/Response bridge, per
// CopilotKit's current docs: createCopilotRuntimeHandler is a
// (Request) => Promise<Response> fetch primitive, not an Express middleware.
// The response must be streamed through, not buffered — /agent/*/run and
// /agent/*/connect are SSE, and buffering would collapse the stream so all
// events arrive at once instead of incrementally.
async function bridgeToFetchHandler(req: express.Request, res: express.Response) {
  const url = new URL(req.url, `http://${req.headers.host}`);
  console.log(`[copilotkit] ${req.method} ${url.pathname}${url.search}`);

  const webReq = new Request(url, {
    method: req.method,
    headers: req.headers as Record<string, string>,
    body: ["GET", "HEAD"].includes(req.method ?? "GET") ? undefined : (req as unknown as BodyInit),
    duplex: "half",
  } as RequestInit);

  let webRes: Response;
  try {
    webRes = await handler(webReq);
  } catch (err) {
    console.error(`[copilotkit] handler threw for ${req.method} ${url.pathname}:`, err);
    res.status(500).json({ error: String(err) });
    return;
  }

  console.log(`[copilotkit] -> ${webRes.status} for ${url.pathname}`);
  res.status(webRes.status);
  webRes.headers.forEach((value, key) => res.setHeader(key, value));

  if (webRes.body) {
    Readable.fromWeb(webRes.body as unknown as WebReadableStream).pipe(res);
  } else {
    res.end();
  }
}

// Express 5's router (path-to-regexp@8) requires a named wildcard segment —
// a bare "/*" throws "Missing parameter name" at route registration time.
// The exact base path (no trailing segment) is registered separately since
// "/*splat" alone doesn't match a zero-segment request.
app.all(BASE_PATH, bridgeToFetchHandler);
app.all(`${BASE_PATH}/*splat`, bridgeToFetchHandler);

app.get("/health", (_req, res) => {
  res.json({ status: "ok" });
});

const PORT = process.env.PORT ? Number(process.env.PORT) : 3001;
app.listen(PORT, () => {
  console.log(`CopilotKit Runtime sidecar listening on :${PORT}`);
});
