import { checkBackendHealth, sendCaptureToBackend } from "./apiClient";
import { loadOfflineQueue, loadSettings, saveOfflineQueue } from "./storage";
import type { CaptureResult, ExtensionSettings, NormalizedConversation } from "./types";

async function flushOfflineQueue(): Promise<{ sent: number; remaining: number }> {
  const settings = await loadSettings();
  const queue = await loadOfflineQueue();
  if (queue.length === 0) return { sent: 0, remaining: 0 };

  const remaining = [];
  let sent = 0;
  for (const entry of queue) {
    if (entry.conversation.vault_id !== settings.vaultId) {
      remaining.push(entry);
      continue;
    }
    const res = await sendCaptureToBackend(settings, entry.conversation);
    if (res.ok) {
      sent += 1;
    } else {
      remaining.push({
        ...entry,
        attempts: entry.attempts + 1,
        lastError: res.message,
      });
    }
  }
  await saveOfflineQueue(remaining);
  return { sent, remaining: remaining.length };
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message?.type === "NEXUS_SEND_CAPTURE") {
    void (async () => {
      const res: CaptureResult = await sendCaptureToBackend(
        message.settings as ExtensionSettings,
        message.conversation as NormalizedConversation
      );
      sendResponse(res);
    })();
    return true;
  }

  if (message?.type === "NEXUS_FLUSH_QUEUE") {
    void flushOfflineQueue().then(sendResponse);
    return true;
  }

  if (message?.type === "NEXUS_HEALTH_CHECK") {
    void (async () => {
      const settings = await loadSettings();
      sendResponse(await checkBackendHealth(settings));
    })();
    return true;
  }

  return false;
});
