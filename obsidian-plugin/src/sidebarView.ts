import { ItemView, WorkspaceLeaf } from "obsidian";
import type NexusAiPlugin from "./main";

export const NEXUS_SIDEBAR_VIEW_TYPE = "nexus-ai-sidebar";

export class NexusSidebarView extends ItemView {
  private plugin: NexusAiPlugin;

  constructor(leaf: WorkspaceLeaf, plugin: NexusAiPlugin) {
    super(leaf);
    this.plugin = plugin;
  }

  getViewType(): string {
    return NEXUS_SIDEBAR_VIEW_TYPE;
  }

  getDisplayText(): string {
    return "NEXUS AI";
  }

  getIcon(): string {
    return "brain-circuit";
  }

  async onOpen(): Promise<void> {
    await this.render();
  }

  async render(): Promise<void> {
    const container = this.contentEl;
    container.empty();
    container.addClass("nexus-sidebar");

    const header = container.createDiv({ cls: "nexus-header" });
    header.createEl("h4", { text: "NEXUS AI", cls: "nexus-title" });

    const healthy = await this.plugin.api.checkHealth();
    header.createSpan({
      text: healthy ? "Connected" : "Offline",
      cls: `nexus-badge ${healthy ? "nexus-badge-ok" : "nexus-badge-offline"}`,
    });

    const stats = container.createDiv({ cls: "nexus-stats" });
    let activeNotes = "—";
    let totalVersions = "—";
    if (healthy && this.plugin.settings.vaultId && this.plugin.settings.authToken) {
      try {
        const status = await this.plugin.api.getSyncStatus();
        activeNotes = String(status.active_notes);
        totalVersions = String(status.total_versions);
      } catch {
        activeNotes = "Err";
      }
    }

    const activeCard = stats.createDiv({ cls: "nexus-stat-card" });
    activeCard.createDiv({ text: "Indexed Notes", cls: "nexus-stat-label" });
    activeCard.createDiv({ text: activeNotes, cls: "nexus-stat-value" });

    const queueCard = stats.createDiv({ cls: "nexus-stat-card" });
    queueCard.createDiv({ text: "Pending Queue", cls: "nexus-stat-label" });
    queueCard.createDiv({ text: String(this.plugin.queue.size), cls: "nexus-stat-value" });

    const verCard = stats.createDiv({ cls: "nexus-stat-card" });
    verCard.createDiv({ text: "Note Versions", cls: "nexus-stat-label" });
    verCard.createDiv({ text: totalVersions, cls: "nexus-stat-value" });

    const modeCard = stats.createDiv({ cls: "nexus-stat-card" });
    modeCard.createDiv({ text: "Auto-Sync", cls: "nexus-stat-label" });
    modeCard.createDiv({
      text: this.plugin.settings.autoSync ? "On" : "Paused",
      cls: "nexus-stat-value",
    });

    const actions = container.createDiv({ cls: "nexus-actions" });
    const syncNoteBtn = actions.createEl("button", { text: "Sync Note" });
    syncNoteBtn.onclick = async () => {
      await this.plugin.syncActiveNote();
      await this.render();
    };

    const syncAllBtn = actions.createEl("button", { text: "Sync Vault" });
    syncAllBtn.onclick = async () => {
      await this.plugin.syncAllMarkdownFiles();
      await this.render();
    };

    const flushBtn = actions.createEl("button", { text: "Retry Queue" });
    flushBtn.onclick = async () => {
      await this.plugin.flushQueue();
      await this.render();
    };

    container.createEl("h5", { text: "Pending Suggestions & Approvals" });
    if (!healthy || !this.plugin.settings.vaultId || !this.plugin.settings.authToken) {
      container.createDiv({
        text: "Configure Backend URL, Vault ID, and Auth Token in settings to view suggestions.",
        cls: "nexus-muted",
      });
      return;
    }

    try {
      const suggestions = await this.plugin.api.getSuggestions();
      if (suggestions.length === 0) {
        container.createDiv({
          text: "No pending suggestions or approvals.",
          cls: "nexus-muted",
        });
        return;
      }
      for (const item of suggestions) {
        const card = container.createDiv({ cls: "nexus-suggestion-item" });
        card.createDiv({ text: item.title, cls: "nexus-suggestion-title" });
        card.createDiv({ text: item.description, cls: "nexus-suggestion-desc" });
      }
    } catch (err) {
      container.createDiv({
        text: `Failed to load suggestions: ${err instanceof Error ? err.message : String(err)}`,
        cls: "nexus-muted",
      });
    }
  }
}
