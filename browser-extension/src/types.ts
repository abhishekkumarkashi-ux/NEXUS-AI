export type PlatformId = "chatgpt" | "gemini" | "claude" | "copilot";
export type SpeakerRole = "user" | "assistant" | "system" | "tool" | "unknown";
export type CaptureStatus = "complete" | "streaming" | "incomplete" | "partial";
export type ContentBlockType = "text" | "code" | "image_ref" | "file_ref" | "unsupported";

export interface ContentBlock {
  type: ContentBlockType;
  text: string;
  language: string;
  reference_url?: string | null;
  label?: string | null;
  mime_type?: string | null;
}

export interface ArchiveMessage {
  message_id: string;
  role: SpeakerRole;
  sequence: number;
  blocks: ContentBlock[];
  timestamp?: string | null;
  metadata?: Record<string, unknown>;
}

export interface ArchiveAttachmentRef {
  attachment_id: string;
  kind: "image" | "file" | "other";
  filename: string;
  mime_type?: string | null;
  reference_url?: string | null;
  archived: boolean;
  reason?: string | null;
}

export interface NormalizedConversation {
  vault_id: string;
  archive_id: string;
  platform: PlatformId;
  title: string;
  source_url: string | null;
  source_conversation_id: string | null;
  captured_at: string;
  updated_at: string;
  capture_status: CaptureStatus;
  messages: ArchiveMessage[];
  attachments: ArchiveAttachmentRef[];
  schema_version: "1.0";
  explicit_recapture?: boolean;
  content_fingerprint: string;
}

export interface RawExtractedMessage {
  role: SpeakerRole;
  blocks: ContentBlock[];
  messageId?: string;
  timestamp?: string | null;
}

export interface RawExtractedConversation {
  platform: PlatformId;
  title: string;
  sourceUrl: string;
  sourceConversationId: string | null;
  messages: RawExtractedMessage[];
  attachments: ArchiveAttachmentRef[];
  captureStatus: CaptureStatus;
  warnings: string[];
}

export interface ExtensionSettings {
  backendUrl: string;
  vaultId: string;
  authToken: string;
  globalPaused: boolean;
  requestReply?: boolean;
  platformAutoCapture: Record<PlatformId, boolean>;
  debounceMs: number;
}

export const DEFAULT_EXTENSION_SETTINGS: ExtensionSettings = {
  backendUrl: "http://127.0.0.1:8000",
  vaultId: "",
  authToken: "",
  globalPaused: false,
  platformAutoCapture: {
    chatgpt: false,
    gemini: false,
    claude: false,
    copilot: false,
  },
  debounceMs: 2500,
};

export interface PendingQueueEntry {
  conversation: NormalizedConversation;
  attempts: number;
  lastError?: string;
  queuedAt: number;
}

export interface CaptureResult {
  ok: boolean;
  status: "queued" | "updated" | "unchanged" | "offline_queued" | "paused" | "unsupported" | "error";
  archiveId?: string;
  deliveryStatus?: string;
  revision?: number;
  message: string;
}
