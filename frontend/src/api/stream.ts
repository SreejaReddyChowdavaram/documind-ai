import { ApiError, send } from "./client";
import type { Message } from "./types";

export type ChatEvent =
  | { type: "question"; message: Message }
  | { type: "status"; text: string }
  | { type: "token"; text: string }
  | { type: "done"; message: Message }
  | { type: "error"; code: string; message: string };

/** Read an answer as it is written. EventSource is not used because it cannot send a header or a body. */
export async function streamAnswer(
  conversationId: string,
  question: string,
  onEvent: (event: ChatEvent) => void,
  signal: AbortSignal,
) {
  const response = await send(`/chat/${conversationId}`, { json: { question }, signal });
  if (!response.body) throw new ApiError("Your browser can't show live answers.", 0, "no_stream");
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  let finished = false;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += value;
    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() ?? "";
    for (const block of blocks) {
      if (!block.startsWith("data: ")) continue;
      const event = JSON.parse(block.slice(6)) as ChatEvent;
      finished ||= event.type === "done" || event.type === "error";
      onEvent(event);
    }
  }
  if (!finished) throw new ApiError("The connection was lost before the answer finished.", 0, "interrupted");
}
