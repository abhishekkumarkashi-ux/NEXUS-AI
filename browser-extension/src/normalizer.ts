import type {
  ArchiveMessage,
  NormalizedConversation,
  PlatformId,
  RawExtractedConversation,
  SpeakerRole,
} from "./types";

const ALLOWED_ROLES = new Set<SpeakerRole>(["user", "assistant", "system", "tool", "unknown"]);

export function sanitizeRole(raw: string | null | undefined): SpeakerRole {
  const val = (raw ?? "").trim().toLowerCase();
  if (val === "user" || val === "human") return "user";
  if (val === "assistant" || val === "model" || val === "bot") return "assistant";
  if (val === "system") return "system";
  if (val === "tool") return "tool";
  return ALLOWED_ROLES.has(val as SpeakerRole) ? (val as SpeakerRole) : "unknown";
}

export async function sha256Hex(input: string): Promise<string> {
  const bytes = new TextEncoder().encode(input);
  const digest = await globalThis.crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

export function canonicalizeUrl(rawUrl: string | null): string | null {
  if (!rawUrl) return null;
  try {
    const u = new URL(rawUrl);
    if (u.protocol !== "http:" && u.protocol !== "https:") return null;
    const path = u.pathname.replace(/\/+$/, "");
    return `${u.protocol}//${u.hostname.toLowerCase()}${path}`;
  } catch {
    return null;
  }
}

export async function deriveStableArchiveId(
  platform: PlatformId,
  sourceConversationId: string | null,
  sourceUrl: string | null,
  messages: ArchiveMessage[]
): Promise<string> {
  if (sourceConversationId && sourceConversationId.trim()) {
    const h = await sha256Hex(`${platform}:id:${sourceConversationId.trim()}`);
    return `${platform}-${h.slice(0, 24)}`;
  }
  const canonUrl = canonicalizeUrl(sourceUrl);
  if (canonUrl && !/^\/(?:u\/\d+\/)?(?:app|new|chat|chats|conversations)?$/.test(new URL(canonUrl).pathname)) {
    const h = await sha256Hex(`${platform}:url:${canonUrl}`);
    return `${platform}-${h.slice(0, 24)}`;
  }
  const seed = messages
    .slice(0, 1)
    .map((m) => `${m.role}:${m.blocks.map((b) => b.text.slice(0, 240)).join(" ")}`)
    .join("|");
  const h = await sha256Hex(`${platform}:fp:${seed}`);
  return `${platform}-${h.slice(0, 24)}`;
}

export async function computeContentFingerprint(messages: ArchiveMessage[]): Promise<string> {
  const canonical = messages.map((m) => ({
    role: m.role,
    seq: m.sequence,
    blocks: m.blocks.map((b) => ({
      type: b.type,
      text: b.text,
      language: b.language,
      label: b.label ?? "",
      ref: b.reference_url ?? "",
    })),
  }));
  return sha256Hex(JSON.stringify(canonical));
}

export async function normalizeConversation(
  raw: RawExtractedConversation,
  vaultId: string,
  explicitRecapture = false
): Promise<NormalizedConversation> {
  const nowIso = new Date().toISOString();
  const messages: ArchiveMessage[] = raw.messages
    .filter((m) => m.blocks.length > 0)
    .map((m, idx) => ({
      message_id: m.messageId || `msg-${idx}`,
      role: sanitizeRole(m.role),
      sequence: idx,
      blocks: m.blocks,
      timestamp: m.timestamp ?? null,
    }));

  const archiveId = await deriveStableArchiveId(
    raw.platform,
    raw.sourceConversationId,
    raw.sourceUrl,
    messages
  );
  const fingerprint = await computeContentFingerprint(messages);

  return {
    vault_id: vaultId,
    archive_id: archiveId,
    platform: raw.platform,
    title: (raw.title || `Untitled ${raw.platform} Conversation`).trim().slice(0, 500),
    source_url: canonicalizeUrl(raw.sourceUrl),
    source_conversation_id: raw.sourceConversationId,
    captured_at: nowIso,
    updated_at: nowIso,
    capture_status: raw.captureStatus,
    messages,
    attachments: raw.attachments,
    schema_version: "1.0",
    explicit_recapture: explicitRecapture,
    content_fingerprint: fingerprint,
  };
}
