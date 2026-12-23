import { AdapterRegistry } from "./adapters/registry";
import { collectTranscript, joinWindows, scrollHost } from "./chatgptTranscript";
import { normalizeConversation } from "./normalizer";
import type { RawExtractedConversation, CaptureResult, ExtensionSettings, NormalizedConversation } from "./types";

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
  private collecting = false;
  private transcript?: RawExtractedConversation;
  private autoScanUrl = "";
  private lastFailure = "";
  private stopNavigation?: () => void;

  constructor(registry?: AdapterRegistry) {
    this.registry = registry ?? new AdapterRegistry();
  }

  inspectPage(doc: Document, url: string) {
    const inspected = this.registry.safeExtract(doc, url);
    if (inspected?.adapter.id === "chatgpt" && url === this.lastUrl && inspected.data.messages.length) {
      const host = scrollHost(doc);
      if (host && doc.querySelector("[data-virtualized-turn]") && inspected.data.captureStatus !== "streaming") {
        const tail = inspected.adapter.extractConversation(doc, url, true);
        const merged = this.transcript && tail.captureStatus === "complete" && joinWindows(this.transcript, tail);
        if (merged && merged.messages.at(-1)?.messageId === tail.messages.at(-1)?.messageId) {
          inspected.data = merged;
        } else if (host.scrollHeight > host.clientHeight + 4) {
          inspected.data.captureStatus = "partial";
        }
      }
    }
    if (inspected && this.lastFailure && url === this.lastUrl) inspected.data.warnings.unshift(this.lastFailure);
    return inspected;
  }

  async captureNow(
    doc: Document,
    url: string,
    settings: ExtensionSettings,
    transport: CaptureTransport,
    options: { manual: boolean; explicitRecapture?: boolean }
  ): Promise<CaptureResult> {
    if (this.collecting) return { ok: false, status: "paused", message: "Capture already in progress." };
    if (url !== this.lastUrl) {
      this.lastUrl = url;
      this.lastFailure = "";
      this.autoScanUrl = "";
      this.transcript = undefined;
    }
    if (!options.manual && settings.globalPaused) {
      return { ok: false, status: "paused", message: "Global capture is paused." };
    }
    if (!options.manual && !Object.values(settings.platformAutoCapture).some(Boolean)) {
      return { ok: false, status: "paused", message: "Automatic capture is disabled." };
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
    if (extracted.adapter.id !== "chatgpt" && !extracted.data.messages.some(m => m.role === "user" || m.role === "assistant")) {
      return { ok: false, status: "error", message: "No identifiable conversation turns found." };
    }
    if (extracted.adapter.id === "chatgpt") {
      const host = scrollHost(doc);
      if (host && doc.querySelector("[data-virtualized-turn]")) {
        const atBottom = host.scrollHeight - host.clientHeight - host.scrollTop < 4;
        // Bootstrap a virtualized chat once when auto-capture is enabled. Later
        // mutations merge the rendered suffix without scrolling through history.
        const bootstrap = !this.transcript && this.autoScanUrl !== url && atBottom &&
          host.scrollTop > 4 && settings.authToken && settings.vaultId &&
          extracted.data.captureStatus !== "streaming" && doc.visibilityState === "visible";
        if (options.manual || bootstrap) {
          this.autoScanUrl = url;
          this.collecting = true;
          try {
            extracted.data = await collectTranscript(doc, url, () => extracted.adapter.extractConversation(doc, url, true));
          } catch (error) {
            return { ok: false, status: "error", message: error instanceof Error && error.message.startsWith("Incomplete transcript") ? error.message : "Incomplete transcript. Retry once the page has settled." };
          } finally {
            this.collecting = false;
          }
        } else if (host.scrollTop > 4) {
          if (extracted.data.captureStatus === "partial") {
            extracted.data = extracted.adapter.extractConversation(doc, url, true);
          }
          const merged = this.transcript && joinWindows(this.transcript, extracted.data);
          if (merged) extracted.data = merged;
          else extracted.data.captureStatus = "partial";
        }
        if (extracted.data.captureStatus === "complete" && (options.manual || bootstrap || atBottom)) {
          this.transcript = extracted.data;
        }
        if (!options.manual && host.scrollTop + host.clientHeight < host.scrollHeight - 4) {
          return { ok: false, status: "paused", message: "Waiting for the end of the conversation." };
        }
      }
      if (!extracted.data.messages.length || extracted.data.captureStatus !== "complete") {
        return { ok: false, status: "paused", message: "Conversation is incomplete or streaming. Retry when loaded." };
      }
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
    const key = JSON.stringify([settings.backendUrl, settings.vaultId, normalized.archive_id, normalized.capture_status]);
    if (doc.location?.href && doc.location.href !== url) {
      return { ok: false, status: "paused", message: "Conversation changed during capture." };
    }
    const prevFp = this.lastFingerprints.get(key);
    if (!options.explicitRecapture && prevFp === normalized.content_fingerprint) {
      return {
        ok: true,
        status: "unchanged",
        archiveId: normalized.archive_id,
        message: "No new changes since the last capture.",
      };
    }

    const res = await transport.send(settings, normalized);
    if (this.lastUrl === url) this.lastFailure = res.ok ? "" : res.message;
    if (res.ok) {
      this.lastFingerprints.set(key, normalized.content_fingerprint);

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
        if (this.collecting) return;
        const settings = await getSettings().catch(() => null);
        if (!settings) return;
        const url = getUrl();

        await this.captureNow(doc, url, settings, transport, { manual: false }).catch(() => {
          this.lastFailure = "Auto-capture interrupted. Reload the chat tab.";
        });
      }, 2500);
    };

    if (typeof MutationObserver !== "undefined" && doc.body) {
      this.observer = new MutationObserver(() => schedule());
      schedule();
      this.observer.observe(doc.body, {
        childList: true, subtree: true, characterData: true, attributes: true,
        attributeFilter: ["data-is-streaming", "data-streaming", "data-turn", "data-response-body", "aria-busy"],
      });
      const view = doc.defaultView;
      if (view) {
        view.addEventListener("popstate", schedule);
        view.addEventListener("pageshow", schedule);
        doc.addEventListener("visibilitychange", schedule);
        const navigation = (view as Window & { navigation?: EventTarget }).navigation;
        navigation?.addEventListener("currententrychange", schedule);
        this.stopNavigation = () => {
          view.removeEventListener("popstate", schedule);
          view.removeEventListener("pageshow", schedule);
          doc.removeEventListener("visibilitychange", schedule);
          navigation?.removeEventListener("currententrychange", schedule);
        };
      }
    }
  }

  stopAutoWatch(): void {
    this.lastFailure = "";
    this.stopNavigation?.();
    this.stopNavigation = undefined;
    this.transcript = undefined;
    this.autoScanUrl = "";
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
