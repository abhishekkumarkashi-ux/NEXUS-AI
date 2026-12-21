import {
  cleanTitle,
  extractBlocksFromElement,
  hostnameMatches,
  type PlatformAdapter,
} from "./base";
import type { ArchiveAttachmentRef, RawExtractedConversation, RawExtractedMessage } from "../types";

export class GeminiAdapter implements PlatformAdapter {
  readonly id = "gemini" as const;
  readonly displayName = "Gemini";
  readonly domains = ["gemini.google.com"] as const;

  matchesUrl(url: string): boolean {
    return hostnameMatches(url, this.domains);
  }

  private extractConversationId(url: string): string | null {
    const m = url.match(/\/app\/([a-zA-Z0-9_-]{6,})/);
    return m ? m[1] : null;
  }

  extractConversation(doc: Document, url: string): RawExtractedConversation {
    const warnings: string[] = [];
    const attachments: ArchiveAttachmentRef[] = [];
    const messages: RawExtractedMessage[] = [];

    // Semantic custom elements & data attributes used across Gemini UI versions
    const nodes = Array.from(
      doc.querySelectorAll("user-query, model-response, [data-gemini-role], [data-message-role]")
    );

    nodes.forEach((node, idx) => {
      const tag = node.tagName.toLowerCase();
      const attrRole = (
        node.getAttribute("data-gemini-role") ||
        node.getAttribute("data-message-role") ||
        ""
      ).toLowerCase();
      const role =
        tag === "user-query" || attrRole === "user"
          ? "user"
          : tag === "model-response" || attrRole === "model" || attrRole === "assistant"
            ? "assistant"
            : "unknown";

      const contentRoot =
        node.querySelector(".query-text, .model-response-text, message-content, .markdown") || node;
      const msgId = node.getAttribute("data-message-id") || `gemini-${idx}`;
      const blocks = extractBlocksFromElement(contentRoot, attachments, msgId);
      if (blocks.length > 0) {
        messages.push({ messageId: msgId, role, blocks });
      }
    });

    const isStreaming = Boolean(
      doc.querySelector("[data-is-streaming='true'], button[aria-label*='Stop response'], button[aria-label*='Stop']")
    );
    if (messages.length === 0) {
      warnings.push("No Gemini conversation turns detected on the active page.");
    }

    return {
      platform: this.id,
      title: cleanTitle(doc.title, /\s*[-|–—]\s*(?:Google\s+)?Gemini$/i, "Gemini Conversation"),
      sourceUrl: url,
      sourceConversationId: this.extractConversationId(url),
      messages,
      attachments,
      captureStatus: messages.length === 0 ? "incomplete" : isStreaming ? "streaming" : "complete",
      warnings,
    };
  }
}
