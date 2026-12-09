import type { StreamEvent } from "./types";

export function parseEvent(block: string): StreamEvent | null {
  const fields: Record<string, string> = {};
  for (const line of block.split("\n")) {
    if (!line || line.startsWith(":")) continue;
    const mark = line.indexOf(": ");
    if (mark === -1) continue;
    fields[line.slice(0, mark)] = line.slice(mark + 2);
  }
  if (!fields.data) return null;
  return { event: fields.event || "message", data: JSON.parse(fields.data) as Record<string, unknown> };
}

export async function readEvents(response: Response, onEvent: (event: StreamEvent) => void) {
  const reader = response.body?.getReader();
  if (!reader) return;
  const decoder = new TextDecoder();
  let buffer = "";
  const emit = (block: string) => {
    const parsed = parseEvent(block);
    if (parsed) onEvent(parsed);
  };
  while (true) {
    const chunk = await reader.read();
    if (chunk.done) {
      buffer += decoder.decode();
      break;
    }
    buffer += decoder.decode(chunk.value, { stream: true });
    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() || "";
    for (const block of blocks) emit(block);
  }
  if (buffer.trim()) emit(buffer);
}
