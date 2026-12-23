import { providerMessages } from "./providerMessages";
import { sanitizeRole } from "../normalizer";
import {
  cleanTitle,
  hostnameMatches,
  type PlatformAdapter,
} from "./base";
import type { ArchiveAttachmentRef, RawExtractedConversation } from "../types";

export class GeminiAdapter implements PlatformAdapter {
  readonly id = "gemini" as const;
  readonly displayName = "Gemini";
  readonly domains = ["gemini.google.com"] as const;

  matchesUrl(url: string): boolean {
    return hostnameMatches(url, this.domains);
  }

  private extractConversationId(url: string): string | null {
    const m = url.match(/\/(?:app|share)\/([a-zA-Z0-9_-]{6,})/);
    return m ? m[1] : null;
  }

  extractConversation(doc: Document, url: string): RawExtractedConversation {
    const warnings: string[] = [];
    const attachments: ArchiveAttachmentRef[] = [];
    const messages = providerMessages(doc,
      "user-query, model-response, [data-gemini-role], [data-message-role], [data-test-id='user-query'], [data-test-id='model-response']",
      (node) => {
        const name = node.tagName.toLowerCase();
        const marker = node.getAttribute("data-test-id") || name;
        if (marker === "user-query") return "user";
        if (marker === "model-response") return "assistant";
        return sanitizeRole(node.getAttribute("data-gemini-role") || node.getAttribute("data-message-role"));
      }, this.id, attachments
    );
    const isStreaming = Boolean(doc.querySelector(
      "[data-streaming='true'], [data-is-streaming='true'], button[aria-label*='Stop'], button[data-testid='stop-button']"
    ));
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
