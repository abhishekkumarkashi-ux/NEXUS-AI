import {
  cleanTitle,
  extractBlocksFromElement,
  hostnameMatches,
  type PlatformAdapter,
} from "./base";
import type { ArchiveAttachmentRef, RawExtractedConversation, RawExtractedMessage } from "../types";

export class ChatGPTAdapter implements PlatformAdapter {
  readonly id = "chatgpt" as const;
  readonly displayName = "ChatGPT";
  readonly domains = ["chatgpt.com", "chat.openai.com"] as const;

  matchesUrl(url: string): boolean {
    return hostnameMatches(url, this.domains);
  }

  private extractConversationId(url: string): string | null {
    const m = url.match(/\/(?:c|share)\/([a-zA-Z0-9_-]{8,})/);
    return m ? m[1] : null;
  }

  extractConversation(doc: Document, url: string): RawExtractedConversation {
    const warnings: string[] = [];
    const attachments: ArchiveAttachmentRef[] = [];
    const messages: RawExtractedMessage[] = [];

    const roleNodes = Array.from(doc.querySelectorAll("[data-message-author-role]"));
    const candidates =
      roleNodes.length > 0
        ? roleNodes
        : Array.from(doc.querySelectorAll("article[data-testid^='conversation-turn-']"));

    candidates.forEach((node, idx) => {
      const rawRole = node.getAttribute("data-message-author-role");
      const role =
        rawRole === "user" || rawRole === "assistant" || rawRole === "system" || rawRole === "tool"
          ? rawRole
          : node.querySelector("[data-message-author-role='user']")
            ? "user"
            : node.querySelector("[data-message-author-role='assistant']")
              ? "assistant"
              : "unknown";

      const contentRoot =
        node.querySelector(".markdown, [data-message-content]") || node;
      const msgId = node.getAttribute("data-message-id") || `chatgpt-${idx}`;
      const blocks = extractBlocksFromElement(contentRoot, attachments, msgId);
      if (blocks.length > 0) {
        messages.push({ messageId: msgId, role, blocks });
      }
    });

    const isStreaming = Boolean(
      doc.querySelector(".result-streaming, button[data-testid='stop-button'], button[aria-label*='Stop']")
    );
    if (messages.length === 0) {
      warnings.push("No ChatGPT message elements detected on the active page.");
    }

    return {
      platform: this.id,
      title: cleanTitle(doc.title, /\s*[-|–—]\s*ChatGPT$/i, "ChatGPT Conversation"),
      sourceUrl: url,
      sourceConversationId: this.extractConversationId(url),
      messages,
      attachments,
      captureStatus: messages.length === 0 ? "incomplete" : isStreaming ? "streaming" : "complete",
      warnings,
    };
  }
}
