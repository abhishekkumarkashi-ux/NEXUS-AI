import { extractBlocksFromElement } from "./base";
import type { ArchiveAttachmentRef, RawExtractedMessage, SpeakerRole } from "../types";

const excluded = "nav, aside, form, textarea, input, button, [role='navigation'], [role='toolbar'], " +
  "[role='menu'], [role='dialog'], [role='textbox'], [contenteditable='true'], [hidden], [aria-hidden='true']";

export function providerMessages(
  doc: Document,
  selector: string,
  roleOf: (node: Element) => SpeakerRole,
  platform: string,
  attachments: ArchiveAttachmentRef[]
): RawExtractedMessage[] {
  const root = doc.querySelector("main, [role='main']") ?? doc;
  const matches = Array.from(root.querySelectorAll(selector)).filter(node => !node.closest?.(excluded));
  const candidates = matches.map(node => ({ node, role: roleOf(node) }));
  const used = new Set<string>();
  const messages: RawExtractedMessage[] = [];
  for (const { node, role } of candidates) {
    // Generic articles can wrap multiple turns. Prefer the inner typed messages.
    if (role === "unknown" && candidates.some(other => other.node !== node && node.contains(other.node))) continue;
    if (candidates.some(other => other.node !== node && other.role !== "unknown" && other.node.contains(node))) continue;
    const id = (node.getAttribute("data-message-id") || node.getAttribute("data-turn-id") ||
      node.getAttribute("id") || platform + "-" + messages.length).slice(0, 110);
    let messageId = id;
    for (let suffix = 2; used.has(messageId); suffix++) messageId = id + "-" + suffix;
    const blocks = extractBlocksFromElement(node, attachments, messageId, {
      richText: true,
      shouldSkipElement: el => Boolean(el.matches?.(excluded + ", [data-testid='message-actions'], [role='status'], .sr-only")),
    });
    if (blocks.length) {
      used.add(messageId);
      messages.push({ messageId, role, blocks });
    }
  }
  return messages;
}
