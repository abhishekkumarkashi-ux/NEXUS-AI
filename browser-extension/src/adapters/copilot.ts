import { providerMessages } from "./providerMessages";
import { sanitizeRole } from "../normalizer";
import {
  cleanTitle,
  hostnameMatches,
  type PlatformAdapter,
} from "./base";
import type { ArchiveAttachmentRef, RawExtractedConversation } from "../types";

export class CopilotAdapter implements PlatformAdapter {
  readonly id = "copilot" as const;
  readonly displayName = "Microsoft Copilot";
  readonly domains = ["copilot.microsoft.com"] as const;

  matchesUrl(url: string): boolean {
    return hostnameMatches(url, this.domains);
  }

  private extractConversationId(url: string): string | null {
    const m = url.match(/\/(?:chats|chat|conversations|c)\/([a-zA-Z0-9_-]{6,})/);
    return m ? m[1] : null;
  }

  extractConversation(doc: Document, url: string): RawExtractedConversation {
    const warnings: string[] = [];
    const attachments: ArchiveAttachmentRef[] = [];
    const messages = providerMessages(doc,
      "[data-content='user-message'], [data-content='ai-message'], [data-content='assistant-message'], [data-copilot-role], [data-message-author-role], [data-testid='user-message'], [data-testid='assistant-message'], [role='article']",
      (node) => {
        const marker = node.getAttribute("data-content") || node.getAttribute("data-testid");
        if (marker === "user-message") return "user";
        if (marker === "ai-message" || marker === "assistant-message") return "assistant";
        return sanitizeRole(node.getAttribute("data-copilot-role") || node.getAttribute("data-message-author-role"));
      }, this.id, attachments
    );
    const isStreaming = Boolean(doc.querySelector(
      "[data-streaming='true'], [data-is-streaming='true'], button[aria-label*='Stop'], button[data-testid='stop-button']"
    ));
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
