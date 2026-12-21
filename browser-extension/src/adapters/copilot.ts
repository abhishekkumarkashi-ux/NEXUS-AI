import {
  cleanTitle,
  extractBlocksFromElement,
  hostnameMatches,
  type PlatformAdapter,
} from "./base";
import type { ArchiveAttachmentRef, RawExtractedConversation, RawExtractedMessage } from "../types";

export class CopilotAdapter implements PlatformAdapter {
  readonly id = "copilot" as const;
  readonly displayName = "Microsoft Copilot";
  readonly domains = ["copilot.microsoft.com"] as const;

  matchesUrl(url: string): boolean {
    return hostnameMatches(url, this.domains);
  }

  private extractConversationId(url: string): string | null {
    const m = url.match(/\/chats\/([a-zA-Z0-9_-]{6,})/);
    return m ? m[1] : null;
  }

  extractConversation(doc: Document, url: string): RawExtractedConversation {
    const warnings: string[] = [];
    const attachments: ArchiveAttachmentRef[] = [];
    const messages: RawExtractedMessage[] = [];

    const nodes = Array.from(
      doc.querySelectorAll("[data-content='user-message'], [data-content='ai-message'], [data-copilot-role], [role='article']")
    );

    nodes.forEach((node, idx) => {
      const dc = (node.getAttribute("data-content") || "").toLowerCase();
      const attrRole = (node.getAttribute("data-copilot-role") || "").toLowerCase();
      const role =
        dc === "user-message" || attrRole === "user"
          ? "user"
          : dc === "ai-message" || attrRole === "assistant"
            ? "assistant"
            : "unknown";

      const msgId = node.getAttribute("data-message-id") || `copilot-${idx}`;
      const blocks = extractBlocksFromElement(node, attachments, msgId);
      if (blocks.length > 0) {
        messages.push({ messageId: msgId, role, blocks });
      }
    });

    const isStreaming = Boolean(
      doc.querySelector("[data-streaming='true'], button[aria-label*='Stop responding'], button[aria-label*='Stop']")
    );
    if (messages.length === 0) {
      warnings.push("No Microsoft Copilot message elements detected on the active page.");
    }

    return {
      platform: this.id,
      title: cleanTitle(doc.title, /\s*[-|–—]\s*(?:Microsoft\s+)?Copilot$/i, "Copilot Conversation"),
      sourceUrl: url,
      sourceConversationId: this.extractConversationId(url),
      messages,
      attachments,
      captureStatus: messages.length === 0 ? "incomplete" : isStreaming ? "streaming" : "complete",
      warnings,
    };
  }
}
