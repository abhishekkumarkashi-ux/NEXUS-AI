import {
  DEFAULT_EXTENSION_SETTINGS,
  type ExtensionSettings,
  type PendingQueueEntry,
} from "./types";

const SETTINGS_KEY = "nexus_archive_settings";
const QUEUE_KEY = "nexus_archive_pending_queue";
const MAX_OFFLINE_QUEUE = 100;

export async function loadSettings(): Promise<ExtensionSettings> {
  const stored = await chrome.storage.local.get(SETTINGS_KEY);
  const raw = (stored[SETTINGS_KEY] ?? {}) as Partial<ExtensionSettings>;
  return {
    ...DEFAULT_EXTENSION_SETTINGS,
    ...raw,
    platformAutoCapture: {
      ...DEFAULT_EXTENSION_SETTINGS.platformAutoCapture,
      ...(raw.platformAutoCapture ?? {}),
    },
  };
}

export async function saveSettings(settings: ExtensionSettings): Promise<void> {
  await chrome.storage.local.set({ [SETTINGS_KEY]: settings });
}

export async function loadOfflineQueue(): Promise<PendingQueueEntry[]> {
  const stored = await chrome.storage.local.get(QUEUE_KEY);
  const raw = stored[QUEUE_KEY];
  return Array.isArray(raw) ? (raw as PendingQueueEntry[]) : [];
}

export async function saveOfflineQueue(entries: PendingQueueEntry[]): Promise<void> {
  await chrome.storage.local.set({ [QUEUE_KEY]: entries.slice(-MAX_OFFLINE_QUEUE) });
}

export async function enqueueOffline(entry: PendingQueueEntry): Promise<void> {
  const queue = await loadOfflineQueue();
  const idx = queue.findIndex(
    (item) => item.conversation.vault_id === entry.conversation.vault_id &&
      item.conversation.archive_id === entry.conversation.archive_id
  );
  if (idx >= 0) queue[idx] = entry;
  else queue.push(entry);
  await saveOfflineQueue(queue);
}
