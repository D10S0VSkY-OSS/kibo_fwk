/**
 * Conversation-history endpoint (stub).
 *
 * CopilotKit (1.59+) polls `GET /api/copilotkit/threads` to list saved
 * conversations. This example's agent does not persist threads, so we return an
 * empty list — chat works fully; this just silences the 404 and means "no
 * history". (For in-memory persistence you'd switch to the v2 CopilotRuntime,
 * but it changed the chat behavior here, so we keep the v1 runtime + this stub.)
 */
export async function GET() {
  return Response.json({ threads: [], nextCursor: null });
}
