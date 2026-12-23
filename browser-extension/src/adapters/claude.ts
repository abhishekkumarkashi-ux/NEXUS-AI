import { providerMessages } from "./providerMessages";
import { sanitizeRole } from "../normalizer";
import {
  cleanTitle,
  hostnameMatches,
  type PlatformAdapter,
} from "./base";
import type { ArchiveAttachmentRef, RawExtractedConversation } from "../types";

export class ClaudeAdapter implements PlatformAdapter {
  readonly id = "claude" as const;
  readonly displayName = "Claude";
  readonly domains = ["claude.ai"] as const;

  matchesUrl(url: string): boolean {
    return hostnameMatches(url, this.domains);
  }

  private extractConversationId(url: string): string | null {
    const m = url.match(/\/(?:chat|share)\/([a-zA-Z0-9_-]{6,})/);
    return m ? m[1] : null;
  }

  extractConversation(doc: Document, url: string): RawExtractedConversation {
    const warnings: string[] = [];
    const attachments: ArchiveAttachmentRef[] = [];
    const messages = providerMessages(doc,
      "[data-testid='user-message'], [data-testid='assistant-message'], .font-claude-message, [data-claude-role], [data-message-author-role], [data-is-streaming]",
      (node) => {
        const tid = node.getAttribute("data-testid");
        if (tid === "user-message") return "user";
        if (tid === "assistant-message") return "assistant";
        const role = sanitizeRole(node.getAttribute("data-claude-role") || node.getAttribute("data-message-author-role"));
        if (role !== "unknown") return role;
        if (node.querySelector("[data-testid='user-message']")) return "unknown";
        return node.hasAttribute("data-is-streaming") ||
          node.getAttribute("class")?.includes("font-claude-message") ? "assistant" : "unknown";
      }, this.id, attachments
    );
    const isStreaming = Boolean(doc.querySelector(
      "[data-streaming='true'], [data-is-streaming='true'], button[aria-label*='Stop'], button[data-testid='stop-button']"
    ));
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
