import { AdapterRegistry } from "./adapters/registry";
import { normalizeConversation } from "./normalizer";
import type { CaptureResult, ExtensionSettings, NormalizedConversation } from "./types";

export interface CaptureTransport {
  send(settings: ExtensionSettings, conv: NormalizedConversation): Promise<CaptureResult>;
  enqueueOffline(conv: NormalizedConversation, error: string): Promise<void>;
}

export class CaptureEngine {
  private readonly registry: AdapterRegistry;
  private readonly lastFingerprints = new Map<string, string>();
  private debounceTimer: ReturnType<typeof setTimeout> | null = null;
  private observer: MutationObserver | null = null;
  private lastUrl = "";

  constructor(registry?: AdapterRegistry) {
    this.registry = registry ?? new AdapterRegistry();
  }

  inspectPage(doc: Document, url: string) {
    return this.registry.safeExtract(doc, url);
  }

  async captureNow(
    doc: Document,
    url: string,
    settings: ExtensionSettings,
    transport: CaptureTransport,
    options: { manual: boolean; explicitRecapture?: boolean }
  ): Promise<CaptureResult> {
    if (!options.manual && settings.globalPaused) {
      return { ok: false, status: "paused", message: "Global capture is paused." };
    }
    const extracted = this.registry.safeExtract(doc, url);
    if (!extracted) {
      return { ok: false, status: "unsupported", message: "This website is not a supported chat platform." };
    }
    if (!options.manual && !settings.platformAutoCapture[extracted.adapter.id]) {
      return {
        ok: false,
        status: "paused",
        message: `Automatic capture is disabled for ${extracted.adapter.displayName}.`,
      };
    }
    if (extracted.data.messages.length === 0) {
      return {
        ok: false,
        status: "error",
        message: extracted.data.warnings[0] || "No visible conversation messages found.",
      };
    }
    // Wait until streaming completes during automatic capture
    if (!options.manual && extracted.data.captureStatus === "streaming") {
      return {
        ok: false,
        status: "paused",
        message: "Response is still streaming; waiting before saving checkpoint.",
      };
    }

    const normalized = await normalizeConversation(
      extracted.data,
      settings.vaultId,
      Boolean(options.explicitRecapture)
    );
    const prevFp = this.lastFingerprints.get(normalized.archive_id);
    if (!options.explicitRecapture && prevFp === normalized.content_fingerprint) {
      return {
        ok: true,
        status: "unchanged",
        archiveId: normalized.archive_id,
        message: "No new changes since the last capture.",
      };
    }

    const res = await transport.send(settings, normalized);
    if (res.ok) {
      this.lastFingerprints.set(normalized.archive_id, normalized.content_fingerprint);
    } else if (res.status === "offline_queued") {
      await transport.enqueueOffline(normalized, res.message);
    }
    return res;
  }

  startAutoWatch(
    doc: Document,
    getUrl: () => string,
    getSettings: () => Promise<ExtensionSettings>,
    transport: CaptureTransport
  ): void {
    this.stopAutoWatch();
    this.lastUrl = getUrl();

    const schedule = () => {
      if (this.debounceTimer) clearTimeout(this.debounceTimer);
      this.debounceTimer = setTimeout(async () => {
        const settings = await getSettings();
        const url = getUrl();
        if (url !== this.lastUrl) {
          this.lastUrl = url;
        }
        await this.captureNow(doc, url, settings, transport, { manual: false });
      }, 2500);
    };

    if (typeof MutationObserver !== "undefined" && doc.body) {
      this.observer = new MutationObserver(() => schedule());
      this.observer.observe(doc.body, { childList: true, subtree: true, characterData: true });
    }
  }

  stopAutoWatch(): void {
    if (this.debounceTimer) {
      clearTimeout(this.debounceTimer);
      this.debounceTimer = null;
    }
    if (this.observer) {
      this.observer.disconnect();
      this.observer = null;
    }
  }
}
