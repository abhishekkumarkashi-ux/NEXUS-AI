import {
  cleanTitle,
  extractBlocksFromElement,
  hostnameMatches,
  type PlatformAdapter,
} from "./base";
import type { ArchiveAttachmentRef, RawExtractedConversation, RawExtractedMessage } from "../types";

export class ClaudeAdapter implements PlatformAdapter {
  readonly id = "claude" as const;
  readonly displayName = "Claude";
  readonly domains = ["claude.ai"] as const;

  matchesUrl(url: string): boolean {
    return hostnameMatches(url, this.domains);
  }

  private extractConversationId(url: string): string | null {
    const m = url.match(/\/chat\/([a-zA-Z0-9-]{8,})/);
    return m ? m[1] : null;
  }

  extractConversation(doc: Document, url: string): RawExtractedConversation {
    const warnings: string[] = [];
    const attachments: ArchiveAttachmentRef[] = [];
    const messages: RawExtractedMessage[] = [];

    const nodes = Array.from(
      doc.querySelectorAll(
        "[data-testid='user-message'], [data-testid='assistant-message'], [data-is-streaming], .font-claude-message, [data-claude-role]"
      )
    );

    const seen = new Set<Element>();
    const uniqueNodes = nodes.filter((el) => {
      if (seen.has(el)) return false;
      // Avoid extracting nested matches inside an already-selected container
      if (Array.from(seen).some((parent) => parent.contains(el))) return false;
      seen.add(el);
      return true;
    });

    let isStreaming = false;
    uniqueNodes.forEach((node, idx) => {
      if (node.getAttribute("data-is-streaming") === "true") isStreaming = true;
      const tid = (node.getAttribute("data-testid") || "").toLowerCase();
      const attrRole = (node.getAttribute("data-claude-role") || "").toLowerCase();
      const cls = (node.getAttribute("class") || "").toLowerCase();
      const role =
        tid === "user-message" || attrRole === "user"
          ? "user"
          : tid === "assistant-message" ||
              attrRole === "assistant" ||
              cls.includes("font-claude-message") ||
              node.hasAttribute("data-is-streaming")
            ? "assistant"
            : "unknown";

      const msgId = node.getAttribute("data-message-id") || `claude-${idx}`;
      const blocks = extractBlocksFromElement(node, attachments, msgId);
      if (blocks.length > 0) {
        messages.push({ messageId: msgId, role, blocks });
      }
    });

    if (doc.querySelector("button[aria-label*='Stop']")) isStreaming = true;
    if (messages.length === 0) {
      warnings.push("No Claude message elements detected on the active page.");
    }

    return {
      platform: this.id,
      title: cleanTitle(doc.title, /\s*[-|–—]\s*Claude$/i, "Claude Conversation"),
      sourceUrl: url,
      sourceConversationId: this.extractConversationId(url),
      messages,
      attachments,
      captureStatus: messages.length === 0 ? "incomplete" : isStreaming ? "streaming" : "complete",
      warnings,
    };
  }
}
