import type { RawExtractedConversation } from "./types";

type Snapshot = RawExtractedConversation;

// Only join windows with a shared message ID. Never infer missing turns from text.
export function joinWindows(before: Snapshot, after: Snapshot): Snapshot | null {
  if (before.sourceConversationId !== after.sourceConversationId) return null;
  const start = before.messages.findIndex(m => m.messageId === after.messages[0]?.messageId);
  if (start < 0) return null;
  const overlap = before.messages.slice(start, start + after.messages.length);
  if (overlap.some((m, i) => m.messageId !== after.messages[i]?.messageId)) return null;
  const attachments = new Map([...before.attachments, ...after.attachments].map(a => [a.attachment_id, a]));
  return { ...after, messages: [...before.messages.slice(0, start), ...after.messages, ...before.messages.slice(start + after.messages.length)],
    attachments: Array.from(attachments.values()) };
}

export function scrollHost(doc: Document): HTMLElement | null {
  return doc.querySelector("main [data-mcp-app-scroll-host].thread-scroll-container");
}

// Keep the final visible turn in view so consecutive snapshots overlap.
// Give React time to mount messages and resolve thumbnail placeholders.
export async function collectTranscript(
  doc: Document, url: string, read: () => Snapshot
): Promise<Snapshot> {
  const host = scrollHost(doc);
  if (!host || !host.clientHeight || !doc.querySelector("[data-virtualized-turn]")) return read();
  const original = host.scrollTop;
  const atEnd = host.scrollHeight - original - host.clientHeight < 4;
  const expired = Date.now() + 90000;
  const move = (top: number) => host.scrollTo({ top, behavior: "instant" });
  const wait = (ms: number) => new Promise(resolve => setTimeout(resolve, ms));
  let combined: Snapshot | undefined;
  let position = 0;
  let interrupted = false;
  const interrupt = () => { interrupted = true; };
  const inputs = ["wheel", "touchstart", "pointerdown", "keydown"];
  for (const type of inputs) doc.addEventListener(type, interrupt, true);
  try {
    while (!interrupted && Date.now() < expired && doc.location.href === url && host.isConnected) {
      move(position);
      await wait(combined ? 160 : 450);
      // ChatGPT prepends older batches at the top and anchors the prior scroll position.
      if (!combined && host.scrollTop > 4) continue;
      let next = read();
      for (let tries = 0; tries < 8 && next.captureStatus !== "complete"; tries++) {
        if (next.captureStatus === "streaming") break;
        await wait(250);
        next = read();
      }
      if (interrupted || doc.location.href !== url || !host.isConnected) break;
      if (next.captureStatus !== "complete" || !next.messages.length) {
        throw new Error("Incomplete transcript. " + next.captureStatus + " at " + Math.round(host.scrollTop) +
          ", roles " + next.messages.map(m => m.role[0]).join("") + ". Wait for loading to finish.");
      }
      if (!combined && host.scrollTop > 4) continue;
      const merged = combined ? joinWindows(combined, next) : next;
      if (!merged) throw new Error("Incomplete transcript. Missing overlap at " + Math.round(host.scrollTop) +
        " after " + combined?.messages.length + " messages.");
      combined = merged;
      if (host.scrollTop + host.clientHeight >= host.scrollHeight - 4) return combined;
      const last = Array.from(host.querySelectorAll("[data-virtualized-turn]"))
        .filter(el => el.getBoundingClientRect().top < host.getBoundingClientRect().bottom).at(-1);
      const distance = last ? last.getBoundingClientRect().bottom - host.getBoundingClientRect().top : 0;
      position = host.scrollTop + Math.max(1, Math.floor(Math.max(host.clientHeight * 0.75, distance - 220)));
    }
    throw new Error("Incomplete transcript. Conversation changed or timed out after " + (combined?.messages.length ?? 0) + " messages.");
  } finally {
    for (const type of inputs) doc.removeEventListener(type, interrupt, true);
    if (!interrupted && doc.location.href === url && host.isConnected) move(atEnd ? host.scrollHeight : original);
  }
}
