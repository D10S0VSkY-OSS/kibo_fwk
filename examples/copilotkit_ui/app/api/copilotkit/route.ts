/**
 * CopilotKit runtime route — bridges the React frontend to the kibo_fwk
 * AG-UI backend.
 *
 * `HttpAgent` (from the AG-UI client) speaks the AG-UI protocol to our Python
 * endpoint; `CopilotRuntime` exposes it to the `<CopilotKit>` provider. This is
 * the production-recommended path (the frontend never talks to the agent
 * directly). No CopilotKit *Python* package is involved — the backend only
 * emits native AG-UI events.
 */
import {
  CopilotRuntime,
  ExperimentalEmptyAdapter,
  copilotRuntimeNextJSAppRouterEndpoint,
} from "@copilotkit/runtime";
import { HttpAgent } from "@ag-ui/client";
import { NextRequest } from "next/server";

// URL of the kibo_fwk AG-UI endpoint (examples/agui_server_example.py).
const AGUI_ENDPOINT = process.env.AGUI_ENDPOINT ?? "http://localhost:8000/";
const AGUI_API_KEY = process.env.AGUI_API_KEY ?? "sk-agui-xyz";

const runtime = new CopilotRuntime({
  agents: {
    // The key is the agent name referenced by <CopilotKit agent="kibo_agent">.
    kibo_agent: new HttpAgent({
      url: AGUI_ENDPOINT,
      headers: { "x-api-key": AGUI_API_KEY },
    }),
  },
});

export const POST = async (req: NextRequest) => {
  const { handleRequest } = copilotRuntimeNextJSAppRouterEndpoint({
    runtime,
    serviceAdapter: new ExperimentalEmptyAdapter(),
    endpoint: "/api/copilotkit",
  });
  const response = await handleRequest(req);
  // Without it, nginx with gzip holds the events until the answer ends.
  response.headers.set("X-Accel-Buffering", "no");
  return response;
};
