"use client";

/**
 * CopilotKit chat UI wired to the kibo_fwk AG-UI agent.
 *
 * - `<CopilotKit runtimeUrl agent>` points at the runtime route which proxies
 *   to our AG-UI backend.
 * - `<CopilotChat>` renders a full chat surface; assistant text streams in via
 *   the backend's TEXT_MESSAGE_* events.
 * - `useCoAgent` reads the agent's **shared state**, populated by the
 *   StateSnapshotEvent the backend emits (passthrough) — demonstrating that
 *   advanced AG-UI events surface in the UI.
 */
import { CopilotKit, useCoAgent } from "@copilotkit/react-core";
import { CopilotChat } from "@copilotkit/react-ui";
import "@copilotkit/react-ui/styles.css";

type AgentState = {
  last_question?: string;
  answer?: string;
};

function StatePanel() {
  // Mirrors the shared state synced from the backend StateSnapshotEvent.
  const { state } = useCoAgent<AgentState>({
    name: "kibo_agent",
    initialState: {},
  });

  return (
    <aside style={{ padding: 16, borderLeft: "1px solid #eee", width: 320 }}>
      <h3>Shared agent state</h3>
      <p style={{ color: "#666", fontSize: 13 }}>
        Synced from the backend <code>StateSnapshotEvent</code> (AG-UI
        passthrough).
      </p>
      <pre style={{ background: "#f6f8fa", padding: 12, borderRadius: 8 }}>
        {JSON.stringify(state ?? {}, null, 2)}
      </pre>
    </aside>
  );
}

export default function Page() {
  return (
    <CopilotKit runtimeUrl="/api/copilotkit" agent="kibo_agent">
      <main style={{ display: "flex", height: "100vh" }}>
        <div style={{ flex: 1, maxWidth: 720 }}>
          <CopilotChat
            labels={{
              title: "Kibo AG-UI Agent",
              initial: "Ask me anything — answers stream over AG-UI.",
            }}
          />
        </div>
        <StatePanel />
      </main>
    </CopilotKit>
  );
}
