import { CaptureEngine } from "./captureEngine";
import { enqueueOffline, loadSettings } from "./storage";
import type { CaptureResult, ExtensionSettings, NormalizedConversation } from "./types";

const engine = new CaptureEngine();

const transport = {
  async send(settings: ExtensionSettings, conv: NormalizedConversation): Promise<CaptureResult> {
    return (await chrome.runtime.sendMessage({
      type: "NEXUS_SEND_CAPTURE",
      settings,
      conversation: conv,
    })) as CaptureResult;
  },
  async enqueueOffline(conv: NormalizedConversation, error: string): Promise<void> {
    await enqueueOffline({
      conversation: conv,
      attempts: 1,
      lastError: error,
      queuedAt: Date.now(),
    });
  },
};

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message?.type === "NEXUS_INSPECT_PAGE") {
    const inspected = engine.inspectPage(document, window.location.href);
    if (typeof console !== "undefined" && typeof console.info === "function") {
      console.info("[NEXUS Chat Archive][content] inspect", {
        supported: Boolean(inspected),
        platform: inspected?.adapter.id ?? null,
        messageCount: inspected?.data.messages.length ?? 0,
        captureStatus: inspected?.data.captureStatus ?? null,
      });
    }
    if (!inspected) {
      sendResponse({ supported: false });
    } else {
      sendResponse({
        supported: true,
        platform: inspected.adapter.id,
        displayName: inspected.adapter.displayName,
        title: inspected.data.title,
        messageCount: inspected.data.messages.length,
        captureStatus: inspected.data.captureStatus,
        warnings: inspected.data.warnings,
      });
    }
    return true;
  }

  if (message?.type === "NEXUS_MANUAL_CAPTURE") {
    void (async () => {
      const settings = await loadSettings();
      const result = await engine.captureNow(document, window.location.href, settings, transport, {
        manual: true,
        explicitRecapture: Boolean(message.explicitRecapture),
      });
      sendResponse(result);
    })().catch(() => sendResponse({ ok: false, status: "error", message: "Capture interrupted. Reload the chat tab." }));
    return true;
  }

  return false;
});

engine.startAutoWatch(document, () => window.location.href, loadSettings, transport);
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "local" && changes.nexus_archive_settings) {
    engine.startAutoWatch(document, () => window.location.href, loadSettings, transport);
  }
});
