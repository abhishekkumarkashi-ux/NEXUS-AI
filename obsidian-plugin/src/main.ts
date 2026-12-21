import { Notice, Plugin, TAbstractFile, TFile, WorkspaceLeaf, requestUrl } from "obsidian";
import { NexusApiClient } from "./apiClient";
import {
  buildArchiveIndexMarkdown,
  extractArchiveIdFromFrontmatter,
  renderArchiveMarkdown,
  resolveSafeArchivePath,
} from "./chatArchive";
import { extractMarkdownMetadata, isPathExcluded, sha256Hex } from "./markdown";
import { NexusSettingTab } from "./settings";
import { NEXUS_SIDEBAR_VIEW_TYPE, NexusSidebarView } from "./sidebarView";
import { SyncQueue } from "./syncQueue";
import {
  DEFAULT_SETTINGS,
  type NexusPluginSettings,
  type PersistedPluginData,
  type SyncEventPayload,
} from "./types";

function makeEventId(): string {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export default class NexusAiPlugin extends Plugin {
  settings: NexusPluginSettings = { ...DEFAULT_SETTINGS };
  queue: SyncQueue = new SyncQueue();
  api!: NexusApiClient;
  private syncedHashes: Record<string, string> = {};
  private debounceTimers = new Map<string, ReturnType<typeof setTimeout>>();
  private flushing = false;

  async onload(): Promise<void> {
    await this.loadPersistedState();

    this.api = new NexusApiClient(
      () => this.settings,
      async (req) => {
        const res = await requestUrl({
          url: req.url,
          method: req.method,
          headers: req.headers,
          body: req.body,
          throw: false,
        });
        return { status: res.status, text: res.text };
      }
    );

    this.registerView(NEXUS_SIDEBAR_VIEW_TYPE, (leaf: WorkspaceLeaf) => {
      return new NexusSidebarView(leaf, this);
    });

    this.addRibbonIcon("brain-circuit", "Open NEXUS AI Sidebar", async () => {
      await this.activateSidebar();
    });

    this.addSettingTab(new NexusSettingTab(this.app, this));
    this.registerCommands();
    this.registerVaultListeners();

    // Flush any queued offline events & pull pending archives after Obsidian layout finishes loading
    this.app.workspace.onLayoutReady(async () => {
      if (this.queue.size > 0) {
        await this.flushQueue();
      }
      if (this.settings.autoPullArchives) {
        await this.pullPendingArchives(true);
      }
    });

    this.registerInterval(
      window.setInterval(() => {
        if (this.settings.autoPullArchives) {
          void this.pullPendingArchives(true);
        }
      }, 60_000)
    );
  }

  async onunload(): Promise<void> {
    for (const timer of this.debounceTimers.values()) {
      clearTimeout(timer);
    }
    this.debounceTimers.clear();
    await this.savePersistedState();
  }

  private registerCommands(): void {
    this.addCommand({
      id: "nexus-open-sidebar",
      name: "NEXUS AI: Open Sidebar",
      callback: async () => {
        await this.activateSidebar();
      },
    });

    this.addCommand({
      id: "nexus-sync-active-note",
      name: "NEXUS AI: Index Current Note",
      callback: async () => {
        await this.syncActiveNote();
      },
    });

    this.addCommand({
      id: "nexus-sync-vault",
      name: "NEXUS AI: Run Incremental Vault Sync",
      callback: async () => {
        await this.syncAllMarkdownFiles();
      },
    });

    this.addCommand({
      id: "nexus-retry-queue",
      name: "NEXUS AI: Retry Pending Sync Queue",
      callback: async () => {
        await this.flushQueue();
      },
    });

    this.addCommand({
      id: "nexus-ask-current-note",
      name: "NEXUS AI: Ask About Current Note",
      callback: async () => {
        const active = this.app.workspace.getActiveFile();
        if (!active) {
          new Notice("No active note open.");
          return;
        }
        await this.activateSidebar();
        const view = this.getSidebarView();
        if (view) await view.askAndShow(`Summarize key ideas and connections for "${active.basename}"`);
      },
    });

    this.addCommand({
      id: "nexus-ask-selected-text",
      name: "NEXUS AI: Ask About Selected Text",
      editorCallback: async (editor) => {
        const selection = editor.getSelection().trim();
        if (!selection) {
          new Notice("Select some text first.");
          return;
        }
        await this.activateSidebar();
        const view = this.getSidebarView();
        if (view) await view.askAndShow(`Explain and connect this concept in my vault: ${selection}`);
      },
    });

    this.addCommand({
      id: "nexus-find-related",
      name: "NEXUS AI: Find Related Notes",
      callback: async () => {
        const active = this.app.workspace.getActiveFile();
        if (!active) {
          new Notice("No active note open.");
          return;
        }
        try {
          const res = await this.api.search(active.basename, 5);
          const summary = res.hits.map((h) => h.relative_path).join(", ");
          new Notice(summary ? `Related: ${summary}` : "No related indexed notes found.");
        } catch (err) {
          new Notice(`Search failed: ${err instanceof Error ? err.message : String(err)}`);
        }
      },
    });

    this.addCommand({
      id: "nexus-run-maintenance",
      name: "NEXUS AI: Run Maintenance Agent",
      callback: async () => {
        try {
          const res = await this.api.runAgent("maintenance");
          new Notice(`Maintenance Agent completed (${res.status}).`);
          await this.refreshSidebar();
        } catch (err) {
          new Notice(`Agent failed: ${err instanceof Error ? err.message : String(err)}`);
        }
      },
    });

    this.addCommand({
      id: "nexus-pull-chat-archives",
      name: "NEXUS AI: Pull Pending Chat Archives",
      callback: async () => {
        await this.pullPendingArchives(false);
      },
    });
  }

  private async ensureFolderExists(folderPath: string): Promise<void> {
    const parts = folderPath.split("/").filter(Boolean);
    let current = "";
    for (const part of parts) {
      current = current ? `${current}/${part}` : part;
      if (!this.app.vault.getAbstractFileByPath(current)) {
        await this.app.vault.createFolder(current);
      }
    }
  }

  async pullPendingArchives(silent = false): Promise<number> {
    if (!this.settings.vaultId.trim() || !this.settings.authToken.trim()) return 0;
    let written = 0;
    try {
      const pending = await this.api.getPendingArchives(20);
      if (pending.length === 0) {
        if (!silent) new Notice("No pending chat archives to pull.");
        return 0;
      }

      const baseFolder = this.settings.chatArchiveFolder.replace(/^\/+|\/+$/g, "") || "NEXUS AI/Chat Archive";
      for (const item of pending) {
        try {
          const folder = `${baseFolder}/${item.platform_folder || item.platform}`;
          await this.ensureFolderExists(folder);

          // Load any colliding existing files' contents asynchronously for identity verification
          const candidateContents = new Map<string, string>();
          for (const f of this.app.vault.getMarkdownFiles()) {
            if (f.path.startsWith(`${folder}/`)) {
              candidateContents.set(f.path, await this.app.vault.cachedRead(f));
            }
          }

          const targetPath = resolveSafeArchivePath(
            baseFolder,
            item.platform_folder || item.platform,
            item.title,
            item.archive_id,
            (p) => (candidateContents.has(p) ? candidateContents.get(p)! : null)
          );

          const markdown = renderArchiveMarkdown(item);
          const existingFile = this.app.vault.getAbstractFileByPath(targetPath);
          if (existingFile instanceof TFile) {
            const existingContent = await this.app.vault.cachedRead(existingFile);
            if (extractArchiveIdFromFrontmatter(existingContent) !== item.archive_id) {
              throw new Error(`Refusing to overwrite unrelated note at ${targetPath}`);
            }
            await this.app.vault.modify(existingFile, markdown);
          } else {
            await this.app.vault.create(targetPath, markdown);
          }

          // Immediately sync into NEXUS Hybrid RAG index
          const hash = await sha256Hex(markdown);
          const meta = extractMarkdownMetadata(markdown);
          await this.api.sendSyncEvent({
            event_id: makeEventId(),
            event_type: existingFile ? "modify" : "create",
            relative_path: targetPath,
            title: item.title,
            content: markdown,
            content_hash: hash,
            frontmatter_json: meta.frontmatter,
            tags_json: meta.tags,
            file_mtime: Date.now(),
          });
          this.syncedHashes[targetPath] = hash;

          // Acknowledge ONLY after permanent vault write succeeds
          await this.api.ackArchiveDelivery({
            id: item.id,
            status: "written",
            vault_relative_path: targetPath,
          });
          written += 1;
        } catch (err) {
          await this.api
            .ackArchiveDelivery({
              id: item.id,
              status: "failed",
              error_message: err instanceof Error ? err.message : String(err),
            })
            .catch(() => undefined);
        }
      }

      if (written > 0) {
        await this.updateArchiveIndex(baseFolder);
        await this.savePersistedState();
        await this.refreshSidebar();
      }
      if (!silent) {
        new Notice(`Archived ${written}/${pending.length} conversation(s) into Obsidian.`);
      }
    } catch (err) {
      if (!silent) {
        new Notice(`Archive pull failed: ${err instanceof Error ? err.message : String(err)}`);
      }
    }
    return written;
  }

  private async updateArchiveIndex(baseFolder: string): Promise<void> {
    const entries: { title: string; platformFolder: string; path: string; updatedAt: string }[] = [];
    for (const f of this.app.vault.getMarkdownFiles()) {
      if (!f.path.startsWith(`${baseFolder}/`) || f.basename === "Archive Index") continue;
      const rel = f.path.slice(baseFolder.length + 1);
      const platformFolder = rel.includes("/") ? rel.split("/")[0] : "Archive";
      entries.push({
        title: f.basename,
        platformFolder,
        path: f.path,
        updatedAt: new Date(f.stat.mtime).toISOString(),
      });
    }
    const indexPath = `${baseFolder}/Archive Index.md`;
    const indexMd = buildArchiveIndexMarkdown(entries);
    const existing = this.app.vault.getAbstractFileByPath(indexPath);
    if (existing instanceof TFile) {
      await this.app.vault.modify(existing, indexMd);
    } else {
      await this.ensureFolderExists(baseFolder);
      await this.app.vault.create(indexPath, indexMd);
    }
  }

  private getSidebarView(): NexusSidebarView | null {
    const leaves = this.app.workspace.getLeavesOfType(NEXUS_SIDEBAR_VIEW_TYPE);
    if (leaves.length > 0 && leaves[0].view instanceof NexusSidebarView) {
      return leaves[0].view;
    }
    return null;
  }

  private registerVaultListeners(): void {
    this.registerEvent(
      this.app.vault.on("create", (file: TAbstractFile) => {
        if (!this.settings.autoSync || !(file instanceof TFile)) return;
        this.scheduleFileSync(file, "create");
      })
    );

    this.registerEvent(
      this.app.vault.on("modify", (file: TAbstractFile) => {
        if (!this.settings.autoSync || !(file instanceof TFile)) return;
        this.scheduleFileSync(file, "modify");
      })
    );

    this.registerEvent(
      this.app.vault.on("delete", (file: TAbstractFile) => {
        if (!this.settings.autoSync || !(file instanceof TFile)) return;
        if (!this.shouldSyncFile(file.path)) return;
        delete this.syncedHashes[file.path];
        this.queue.enqueue({
          event_id: makeEventId(),
          event_type: "delete",
          relative_path: file.path,
        });
        void this.saveAndFlush();
      })
    );

    this.registerEvent(
      this.app.vault.on("rename", (file: TAbstractFile, oldPath: string) => {
        if (!this.settings.autoSync || !(file instanceof TFile)) return;
        const wasSyncable = this.shouldSyncFile(oldPath);
        const isSyncable = this.shouldSyncFile(file.path);
        if (!wasSyncable && !isSyncable) return;
        if (!wasSyncable && isSyncable) {
          this.scheduleFileSync(file, "create");
          return;
        }
        if (this.syncedHashes[oldPath]) {
          this.syncedHashes[file.path] = this.syncedHashes[oldPath];
          delete this.syncedHashes[oldPath];
        }
        this.queue.enqueue({
          event_id: makeEventId(),
          event_type: "rename",
          old_relative_path: oldPath,
          relative_path: file.path,
          title: file.basename,
        });
        void this.saveAndFlush();
      })
    );
  }

  private shouldSyncFile(path: string): boolean {
    if (!path.toLowerCase().endsWith(".md")) return false;
    return !isPathExcluded(path, this.settings.excludedFolders);
  }

  private scheduleFileSync(file: TFile, eventType: "create" | "modify"): void {
    if (!this.shouldSyncFile(file.path)) return;
    const existing = this.debounceTimers.get(file.path);
    if (existing) clearTimeout(existing);
    const timer = setTimeout(async () => {
      this.debounceTimers.delete(file.path);
      await this.enqueueFileEvent(file, eventType);
      await this.saveAndFlush();
    }, this.settings.debounceMs);
    this.debounceTimers.set(file.path, timer);
  }

  private async enqueueFileEvent(
    file: TFile,
    eventType: "create" | "modify"
  ): Promise<boolean> {
    const content = await this.app.vault.cachedRead(file);
    const hash = await sha256Hex(content);
    if (this.syncedHashes[file.path] === hash) {
      return false;
    }
    const meta = extractMarkdownMetadata(content);
    const payload: SyncEventPayload = {
      event_id: makeEventId(),
      event_type: eventType,
      relative_path: file.path,
      title: file.basename,
      content,
      content_hash: hash,
      frontmatter_json: meta.frontmatter,
      tags_json: meta.tags,
      file_mtime: file.stat.mtime,
    };
    this.queue.enqueue(payload);
    return true;
  }

  async syncActiveNote(): Promise<void> {
    const active = this.app.workspace.getActiveFile();
    if (!active || !this.shouldSyncFile(active.path)) {
      new Notice("No active Markdown note eligible for NEXUS AI sync.");
      return;
    }
    await this.enqueueFileEvent(active, "modify");
    await this.saveAndFlush();
    new Notice(`Synced ${active.basename} to NEXUS AI queue.`);
  }

  async syncAllMarkdownFiles(): Promise<void> {
    const files = this.app.vault.getMarkdownFiles().filter((f) => this.shouldSyncFile(f.path));
    let queued = 0;
    for (const file of files) {
      const added = await this.enqueueFileEvent(file, "modify");
      if (added) queued += 1;
    }
    await this.saveAndFlush();
    new Notice(`NEXUS AI incremental sync: ${queued} changed note(s) queued.`);
  }

  private async saveAndFlush(): Promise<void> {
    await this.savePersistedState();
    await this.flushQueue();
  }

  async flushQueue(): Promise<void> {
    if (this.flushing || this.queue.size === 0) return;
    if (!this.settings.vaultId.trim() || !this.settings.authToken.trim()) return;

    this.flushing = true;
    try {
      while (this.queue.size > 0) {
        const batch = this.queue.peekBatch(50);
        const ids = new Set(batch.map((item) => item.event.event_id));
        try {
          const response = await this.api.sendSyncBatch(batch.map((item) => item.event));
          const succeeded = new Set<string>();
          batch.forEach((item, idx) => {
            const result = response.results[idx];
            if (result && result.status !== "error") {
              succeeded.add(item.event.event_id);
              if (item.event.content_hash && item.event.event_type !== "delete") {
                this.syncedHashes[item.event.relative_path] = item.event.content_hash;
              }
            }
          });
          this.queue.markSucceeded(succeeded);
          const failedIds = new Set(Array.from(ids).filter((id) => !succeeded.has(id)));
          if (failedIds.size > 0) {
            this.queue.markFailed(failedIds, "Server returned per-event sync error");
          }
          if (succeeded.size === 0) break;
        } catch (err) {
          this.queue.markFailed(ids, err instanceof Error ? err.message : String(err));
          break;
        }
      }
      await this.savePersistedState();
      await this.refreshSidebar();
    } finally {
      this.flushing = false;
    }
  }

  async activateSidebar(): Promise<void> {
    const existing = this.app.workspace.getLeavesOfType(NEXUS_SIDEBAR_VIEW_TYPE);
    if (existing.length > 0) {
      this.app.workspace.revealLeaf(existing[0]);
      await this.refreshSidebar();
      return;
    }
    const rightLeaf = this.app.workspace.getRightLeaf(false);
    if (rightLeaf) {
      await rightLeaf.setViewState({ type: NEXUS_SIDEBAR_VIEW_TYPE, active: true });
      this.app.workspace.revealLeaf(rightLeaf);
    }
  }

  async refreshSidebar(): Promise<void> {
    for (const leaf of this.app.workspace.getLeavesOfType(NEXUS_SIDEBAR_VIEW_TYPE)) {
      if (leaf.view instanceof NexusSidebarView) {
        await leaf.view.render();
      }
    }
  }

  async loadPersistedState(): Promise<void> {
    const data = (await this.loadData()) as PersistedPluginData | null;
    this.settings = { ...DEFAULT_SETTINGS, ...(data?.settings ?? {}) };
    this.queue = new SyncQueue(data?.pendingQueue ?? []);
    this.syncedHashes = { ...(data?.syncedHashes ?? {}) };
  }

  async savePersistedState(): Promise<void> {
    const data: PersistedPluginData = {
      settings: this.settings,
      pendingQueue: this.queue.getAll(),
      syncedHashes: this.syncedHashes,
    };
    await this.saveData(data);
  }
}
