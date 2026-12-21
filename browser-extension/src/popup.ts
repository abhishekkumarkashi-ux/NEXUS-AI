import { loadOfflineQueue, loadSettings, saveSettings } from "./storage";
import type { CaptureResult, PlatformId } from "./types";

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;

async function getActiveTabId(): Promise<number | null> {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  return tab?.id ?? null;
}

async function refresh(): Promise<void> {
  const settings = await loadSettings();
  ($("backend-url") as HTMLInputElement).value = settings.backendUrl;
  ($("vault-id") as HTMLInputElement).value = settings.vaultId;
  ($("auth-token") as HTMLInputElement).value = settings.authToken;
  ($("global-pause") as HTMLInputElement).checked = settings.globalPaused;

  document.querySelectorAll<HTMLInputElement>("input[data-plat]").forEach((cb) => {
    const plat = cb.dataset.plat as PlatformId;
    cb.checked = Boolean(settings.platformAutoCapture[plat]);
  });

  const q = await loadOfflineQueue();
  $("queue-count").textContent = String(q.length);

  const health = (await chrome.runtime.sendMessage({ type: "NEXUS_HEALTH_CHECK" })) as {
    ok: boolean;
    message: string;
  };
  const badge = $("conn-badge");
  badge.textContent = health.ok ? "Connected" : "Offline";
  badge.className = `badge ${health.ok ? "ok" : "err"}`;

  const tabId = await getActiveTabId();
  if (!tabId) return;
  try {
    const info = (await chrome.tabs.sendMessage(tabId, { type: "NEXUS_INSPECT_PAGE" })) as {
      supported: boolean;
      displayName?: string;
      title?: string;
      messageCount?: number;
      captureStatus?: string;
    };
    if (info?.supported) {
      $("plat-name").textContent = info.displayName ?? "Supported";
      $("conv-title").textContent = info.title ?? "Untitled";
      $("msg-count").textContent = `${info.messageCount ?? 0} msgs (${info.captureStatus ?? "ok"})`;
      ($("save-btn") as HTMLButtonElement).disabled = false;
      ($("recap-btn") as HTMLButtonElement).disabled = false;
    }
  } catch {
    $("plat-name").textContent = "Unsupported tab";
  }
}

async function triggerCapture(explicitRecapture: boolean): Promise<void> {
  const tabId = await getActiveTabId();
  if (!tabId) return;
  $("status-msg").textContent = "Capturing...";
  const res = (await chrome.tabs.sendMessage(tabId, {
    type: "NEXUS_MANUAL_CAPTURE",
    explicitRecapture,
  })) as CaptureResult;
  $("status-msg").textContent = res.ok
    ? `Queued for Obsidian (${res.status}, rev ${res.revision ?? 1}). Sync plugin to write Markdown.`
    : res.message;
  await refresh();
}

$("save-btn").addEventListener("click", () => void triggerCapture(false));
$("recap-btn").addEventListener("click", () => void triggerCapture(true));

$("retry-btn").addEventListener("click", async () => {
  $("status-msg").textContent = "Retrying offline queue...";
  const res = (await chrome.runtime.sendMessage({ type: "NEXUS_FLUSH_QUEUE" })) as {
    sent: number;
    remaining: number;
  };
  $("status-msg").textContent = `Sent ${res.sent}, remaining ${res.remaining}.`;
  await refresh();
});

$("save-settings-btn").addEventListener("click", async () => {
  const current = await loadSettings();
  current.backendUrl = ($("backend-url") as HTMLInputElement).value.trim();
  current.vaultId = ($("vault-id") as HTMLInputElement).value.trim();
  current.authToken = ($("auth-token") as HTMLInputElement).value.trim();
  await saveSettings(current);
  $("status-msg").textContent = "Settings saved.";
  await refresh();
});

$("global-pause").addEventListener("change", async (e) => {
  const current = await loadSettings();
  current.globalPaused = (e.target as HTMLInputElement).checked;
  await saveSettings(current);
});

document.querySelectorAll<HTMLInputElement>("input[data-plat]").forEach((cb) => {
  cb.addEventListener("change", async () => {
    const current = await loadSettings();
    current.platformAutoCapture[cb.dataset.plat as PlatformId] = cb.checked;
    await saveSettings(current);
  });
});

void refresh();
