import type { CaptureResult, ExtensionSettings, NormalizedConversation } from "./types";

function cleanBaseUrl(url: string): string {
  return url.trim().replace(/\/+$/, "");
}

export async function sendCaptureToBackend(
  settings: ExtensionSettings,
  conversation: NormalizedConversation
): Promise<CaptureResult> {
  if (!conversation.messages.length) {
    return { ok: false, status: "error", message: "No messages to capture." };
  }
  if (!settings.backendUrl.trim() || !settings.vaultId.trim() || !settings.authToken.trim()) {
    return {
      ok: false,
      status: "error",
      message: "Configure Backend URL, Vault ID, and Auth Token in the extension popup first.",
    };
  }

  const base = cleanBaseUrl(settings.backendUrl);
  if (!/^https?:\/\//i.test(base)) {
    return {
      ok: false,
      status: "error",
      message: "Backend URL must start with http:// or https://",
    };
  }

  const payload = {
    vault_id: conversation.vault_id,
    archive_id: conversation.archive_id,
    platform: conversation.platform,
    title: conversation.title,
    source_url: conversation.source_url,
    source_conversation_id: conversation.source_conversation_id,
    captured_at: conversation.captured_at,
    updated_at: conversation.updated_at,
    capture_status: conversation.capture_status,
    messages: conversation.messages,
    attachments: conversation.attachments,
    schema_version: conversation.schema_version,
    explicit_recapture: Boolean(conversation.explicit_recapture),
    request_reply: Boolean(settings.requestReply),
  };

  try {
    const res = await fetch(`${base}/api/v1/chat-archive/capture`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${settings.authToken.trim()}`,
      },
      body: JSON.stringify(payload),
    });
    if (res.status === 401) {
      return {
        ok: false, status: "error",
        message: conversation.messages.length + " messages extracted. Upload rejected (401). Refresh the NEXUS auth token and retry.",
      };
    }
    if (!res.ok) {
      return {
        ok: false,
        status: "error",
        message: `Backend error (${res.status}). Check settings and capture status.`,
      };
    }
    const data = (await res.json()) as {
      archive_id: string;
      status: "queued" | "updated" | "unchanged";
      delivery_status: string;
      revision: number;
      message_count: number;
      message: string;
    };
    if (!data.message_count || data.message_count !== conversation.messages.length) {
      return { ok: false, status: "error", message: "Backend did not confirm the message count." };
    }
    return {
      ok: true,
      status: data.status,
      archiveId: data.archive_id,
      deliveryStatus: data.delivery_status,
      revision: data.revision,
      message: data.message_count + " messages confirmed. " + data.message,
    };
  } catch (err) {
    return {
      ok: false,
      status: "offline_queued",
      archiveId: conversation.archive_id,
      message: `Backend unreachable (queued offline for retry): ${err instanceof Error ? err.message : String(err)}`,
    };
  }
}

export async function checkBackendHealth({ backendUrl, authToken, vaultId }: ExtensionSettings): Promise<{ ok: boolean; message: string }> {
  const base = cleanBaseUrl(backendUrl);
  if (!/^https?:\/\//i.test(base)) return { ok: false, message: "Invalid backend URL" };
  try {
    const res = await fetch(`${base}/health`);
    if (!res.ok) return { ok: false, message: `HTTP ${res.status}` };
    const data = (await res.json()) as { status?: string; app?: string; version?: string };
    if (data.status === "ok" && data.app === "NEXUS AI") {
      if (!authToken.trim() || !vaultId.trim()) return { ok: false, message: "Setup needed" };
      const status = await fetch(`${base}/api/v1/vaults/${encodeURIComponent(vaultId)}/sync/status`, {
        headers: { Authorization: `Bearer ${authToken.trim()}` },
        redirect: "error",
        cache: "no-store",
      });
      if (status.status === 401) return { ok: false, message: "Sign in again" };
      if (!status.ok) return { ok: false, message: `Vault HTTP ${status.status}` };
      return { ok: true, message: `Connected (NEXUS AI v${data.version ?? "?"})` };
    }
    return { ok: false, message: `Wrong server (${data.app ?? "unknown"})` };
  } catch {
    return { ok: false, message: "Offline" };
  }
}
