import type { PlatformAdapter } from "./base";
import { ChatGPTAdapter } from "./chatgpt";
import { ClaudeAdapter } from "./claude";
import { CopilotAdapter } from "./copilot";
import { GeminiAdapter } from "./gemini";
import type { RawExtractedConversation } from "../types";

export class AdapterRegistry {
  private readonly adapters: PlatformAdapter[];

  constructor(adapters?: PlatformAdapter[]) {
    this.adapters = adapters ?? [
      new ChatGPTAdapter(),
      new GeminiAdapter(),
      new ClaudeAdapter(),
      new CopilotAdapter(),
    ];
  }

  getAll(): readonly PlatformAdapter[] {
    return this.adapters;
  }

  findForUrl(url: string): PlatformAdapter | null {
    return this.adapters.find((a) => a.matchesUrl(url)) ?? null;
  }

  /** Fault-isolated extraction: one adapter error never crashes the registry. */
  safeExtract(doc: Document, url: string): { adapter: PlatformAdapter; data: RawExtractedConversation } | null {
    const adapter = this.findForUrl(url);
    if (!adapter) return null;
    try {
      const data = adapter.extractConversation(doc, url);
      return { adapter, data };
    } catch (err) {
      return {
        adapter,
        data: {
          platform: adapter.id,
          title: `${adapter.displayName} Conversation`,
          sourceUrl: url,
          sourceConversationId: null,
          messages: [],
          attachments: [],
          captureStatus: "incomplete",
          warnings: [`Adapter error: ${err instanceof Error ? err.message : String(err)}`],
        },
      };
    }
  }
}
