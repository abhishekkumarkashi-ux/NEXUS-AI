export type SyncEventType = "create" | "modify" | "rename" | "delete";

export interface SyncEventPayload {
  event_id: string;
  event_type: SyncEventType;
  relative_path: string;
  old_relative_path?: string;
  title?: string;
  content?: string;
  content_hash?: string;
  frontmatter_json?: Record<string, unknown>;
  tags_json?: string[];
  file_mtime?: number;
}

export interface SyncEventResponse {
  status:
    | "created"
    | "updated"
    | "unchanged"
    | "renamed"
    | "deleted"
    | "duplicate_skipped"
    | "not_found"
    | "error";
  note_id?: string | null;
  relative_path: string;
  content_hash?: string | null;
  version_number?: number | null;
  message: string;
}

export interface SyncBatchResponse {
  processed: number;
  skipped: number;
  errors: number;
  results: SyncEventResponse[];
}

export interface SyncStatusResponse {
  vault_id: string;
  sync_status: string;
  last_synced_at: string | null;
  active_notes: number;
  indexed_notes?: number;
  deleted_notes: number;
  error_notes: number;
  total_versions: number;
}

export interface SidebarSuggestionItem {
  id: string;
  kind: "memory_review" | "agent_action";
  title: string;
  description: string;
  status: string;
  target_path?: string | null;
  created_at: string;
}

export interface NexusPluginSettings {
  backendUrl: string;
  vaultId: string;
  authToken: string;
  autoSync: boolean;
  debounceMs: number;
  excludedFolders: string[];
  chatArchiveFolder: string;
  autoPullArchives: boolean;
}

export const DEFAULT_SETTINGS: NexusPluginSettings = {
  backendUrl: "http://127.0.0.1:8000",
  vaultId: "",
  authToken: "",
  autoSync: true,
  debounceMs: 1200,
  excludedFolders: [".obsidian", ".trash", ".git"],
  chatArchiveFolder: "NEXUS AI/Chat Archive",
  autoPullArchives: true,
};

export interface PendingArchiveBlock {
  type: "text" | "code" | "image_ref" | "file_ref" | "unsupported";
  text: string;
  language: string;
  reference_url?: string | null;
  label?: string | null;
}

export interface PendingArchiveMessage {
  message_id: string;
  role: string;
  sequence: number;
  timestamp?: string | null;
  blocks: PendingArchiveBlock[];
}

export interface PendingArchiveAttachment {
  attachment_id: string;
  kind: string;
  filename: string;
  reference_url?: string | null;
  archived: boolean;
  reason?: string | null;
}

export interface PendingArchiveItem {
  id: string;
  vault_id: string;
  archive_id: string;
  platform: string;
  platform_folder: string;
  title: string;
  source_url: string | null;
  source_conversation_id: string | null;
  revision: number;
  capture_status: string;
  message_count: number;
  attempts: number;
  captured_at: string;
  updated_at: string;
  payload: {
    platform_display_name?: string;
    summary?: string[];
    messages: PendingArchiveMessage[];
    attachments?: PendingArchiveAttachment[];
  };
}

export interface QueuedSyncItem {
  event: SyncEventPayload;
  attempts: number;
  enqueuedAt: number;
  lastError?: string;
}

export interface PersistedPluginData {
  settings?: Partial<NexusPluginSettings>;
  pendingQueue?: QueuedSyncItem[];
  syncedHashes?: Record<string, string>;
}
