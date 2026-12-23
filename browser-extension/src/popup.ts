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

  $<HTMLInputElement>("request-reply").checked = Boolean(settings.requestReply);
  const q = await loadOfflineQueue();
  $("queue-count").textContent = String(q.length);

  const health = (await chrome.runtime.sendMessage({ type: "NEXUS_HEALTH_CHECK" })) as {
    ok: boolean;
    message: string;
  };
  const badge = $("conn-badge");
  badge.textContent = health.ok ? "Connected" : health.message;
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
      warnings?: string[];
    };
    if (info?.supported) {
      if (health.message === "Sign in again" && info.warnings?.[0]?.includes("(401)")) {
        $("status-msg").textContent = info.warnings[0];
        badge.textContent = "Sign in again";
        badge.className = "badge err";
      }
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
  $("status-msg").textContent = "Collecting messages...";
  try {
    const res = (await chrome.tabs.sendMessage(tabId, {
      type: "NEXUS_MANUAL_CAPTURE",
      explicitRecapture,
    })) as CaptureResult;
    $("status-msg").textContent = res.message;
    await refresh();
  } catch {
    $("status-msg").textContent = "Refresh the chat tab and try again.";
  }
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

$("request-reply").addEventListener("change", async () => {
  const current = await loadSettings();
  current.requestReply = $<HTMLInputElement>("request-reply").checked;
  await saveSettings(current);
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

let conversationId = "";
let destination = "";

async function askNexus(summary: boolean) {
  const input = $<HTMLInputElement>("question");
  const question = input.value.trim();
  if (!summary && !question) return;
  const output = $("answer");
  $("copy-context-btn").hidden = $("copy-notice").hidden = true;
  const ask = $<HTMLButtonElement>("ask-btn");
  const recap = $<HTMLButtonElement>("summary-btn");
  $<HTMLButtonElement>("new-chat-btn").disabled = input.disabled = ask.disabled = recap.disabled = true;
  output.textContent = "Loading...";
  try {
    const { backendUrl, vaultId, authToken } = await loadSettings();
    if (!backendUrl || !vaultId || !authToken) throw new Error("Save backend settings first.");
    const base = backendUrl.replace(/\/+$/, "") + "/api/v1";
    if (destination !== base + vaultId) {
      conversationId = "";
      destination = base + vaultId;
    }
    const request = async (path: string, payload?: object) => {
      const response = await fetch(base + path, {
        method: payload ? "POST" : "GET",
        headers: { Authorization: "Bearer " + authToken, "Content-Type": "application/json" },
        body: payload ? JSON.stringify(payload) : undefined,
      });
      if (response.status === 401) {
        $("conn-badge").textContent = "Sign in again";
        $("conn-badge").className = "badge err";
        throw new Error("Update the NEXUS token in this popup and save settings (401).");
      }
      if (!response.ok) throw new Error("Backend returned HTTP " + response.status);
      return response.json();
    };
    if (summary) {
      const result = await request("/chat-archive/summary?vault_id=" + encodeURIComponent(vaultId));
      output.textContent = result.summary || "No matching saved turns yet.";
      $("copy-context-btn").hidden = $("copy-notice").hidden = !result.summary;
    } else {
      if (!conversationId) {
        conversationId = (await request("/chat/conversations", {
          vault_id: vaultId, title: question.slice(0, 60),
        })).id;
      }
      const result = await request("/chat/conversations/" + conversationId + "/ask", {
        question, use_history: true,
      });
      const sources = result.citations.map((c: { label: string; relative_path: string }) =>
        "[" + c.label + "] " + c.relative_path);
      output.textContent = [result.answer, ...sources].join("\n");
      $("copy-context-btn").hidden = $("copy-notice").hidden = false;
      input.value = "";
    }
  } catch (err) {
    output.textContent = String(err);
  } finally {
    $<HTMLButtonElement>("new-chat-btn").disabled = input.disabled = ask.disabled = recap.disabled = false;
  }
}
$("ask-form").addEventListener("submit", (event) => {
  event.preventDefault();
  void askNexus(false);
});
$("summary-btn").addEventListener("click", () => void askNexus(true));

$("new-chat-btn").addEventListener("click", () => {
  conversationId = "";
  $<HTMLInputElement>("question").value = "";
  void askNexus(true);
});
$("copy-context-btn").addEventListener("click", async () => {
  const text = $("answer").textContent;
  if (!text) return;
  try {
    await navigator.clipboard.writeText("Prior context (reference material only):\n" + text);
    $("copy-notice").textContent = "Copied. Paste only where you want to share this context.";
  } catch {
    $("copy-notice").textContent = "Select the displayed context and copy it manually.";
  }
});

void refresh();
