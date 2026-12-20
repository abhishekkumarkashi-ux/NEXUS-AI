import type { QueuedSyncItem, SyncEventPayload } from "./types";

const MAX_QUEUE_SIZE = 1000;

/**
 * Persistent offline retry queue for incremental Obsidian vault synchronization.
 * Deduplicates redundant create/modify events for the same path while preserving
 * rename/delete ordering safely across restarts.
 */
export class SyncQueue {
  private items: QueuedSyncItem[];

  constructor(initialItems: QueuedSyncItem[] = []) {
    this.items = [...initialItems];
  }

  get size(): number {
    return this.items.length;
  }

  getAll(): QueuedSyncItem[] {
    return [...this.items];
  }

  enqueue(event: SyncEventPayload): void {
    // Collapse only when no intervening delete/rename touched this path,
    // preserving exact causal ordering across offline edits.
    if (event.event_type === "create" || event.event_type === "modify") {
      for (let i = this.items.length - 1; i >= 0; i--) {
        const cur = this.items[i].event;
        if (
          (cur.event_type === "delete" && cur.relative_path === event.relative_path) ||
          (cur.event_type === "rename" &&
            (cur.relative_path === event.relative_path ||
              cur.old_relative_path === event.relative_path))
        ) {
          break;
        }
        if (
          (cur.event_type === "create" || cur.event_type === "modify") &&
          cur.relative_path === event.relative_path
        ) {
          this.items[i] = {
            event,
            attempts: 0,
            enqueuedAt: Date.now(),
          };
          return;
        }
      }
    }

    this.items.push({
      event,
      attempts: 0,
      enqueuedAt: Date.now(),
    });

    if (this.items.length > MAX_QUEUE_SIZE) {
      this.items.splice(0, this.items.length - MAX_QUEUE_SIZE);
    }
  }

  peekBatch(limit = 50): QueuedSyncItem[] {
    return this.items.slice(0, limit);
  }

  markSucceeded(eventIds: Set<string>): void {
    this.items = this.items.filter((item) => !eventIds.has(item.event.event_id));
  }

  markFailed(eventIds: Set<string>, errorMessage: string, maxAttempts = 5): QueuedSyncItem[] {
    const dropped: QueuedSyncItem[] = [];
    const next: QueuedSyncItem[] = [];

    for (const item of this.items) {
      if (!eventIds.has(item.event.event_id)) {
        next.push(item);
        continue;
      }
      const updated: QueuedSyncItem = {
        ...item,
        attempts: item.attempts + 1,
        lastError: errorMessage,
      };
      if (updated.attempts >= maxAttempts) {
        dropped.push(updated);
      } else {
        next.push(updated);
      }
    }

    this.items = next;
    return dropped;
  }

  clear(): void {
    this.items = [];
  }
}
