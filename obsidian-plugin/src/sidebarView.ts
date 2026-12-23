import { ItemView, Notice, WorkspaceLeaf } from "obsidian";
import type NexusAiPlugin from "./main";

export const NEXUS_SIDEBAR_VIEW_TYPE = "nexus-ai-sidebar";

export class NexusSidebarView extends ItemView {
  private plugin: NexusAiPlugin;
  private lastAnswer = "";
  private lastCitations: string[] = [];
  private chatInputValue = "";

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

  async askAndShow(question: string): Promise<void> {
    this.chatInputValue = question;
    try {
      const res = await this.plugin.api.askVault(question);
      this.lastAnswer = res.answer;
      this.lastCitations = res.citations.map(
        (c) => `[${c.label}] ${c.relative_path} (${Math.round(c.score * 100)}%)`
      );
    } catch (err) {
      this.lastAnswer = `Error: ${err instanceof Error ? err.message : String(err)}`;
      this.lastCitations = [];
    }
    await this.render();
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
    const connection = header.createSpan({
      text: healthy ? "Setup required" : "Offline",
      cls: `nexus-badge ${healthy ? "nexus-badge-ok" : "nexus-badge-offline"}`,
    });

    const stats = container.createDiv({ cls: "nexus-stats" });
    let activeNotes = "—";
    let totalVersions = "—";
    if (healthy && this.plugin.settings.vaultId && this.plugin.settings.authToken) {
      try {
        const status = await this.plugin.api.getSyncStatus();
        connection.setText("Connected");
        activeNotes =
          status.indexed_notes !== undefined
            ? `${status.indexed_notes}/${status.active_notes}`
            : String(status.active_notes);
        totalVersions = String(status.total_versions);
      } catch {
        connection.setText("Check vault login");
        connection.className = "nexus-badge nexus-badge-offline";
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

    const maintBtn = actions.createEl("button", { text: "Run Maint. Agent" });
    maintBtn.onclick = async () => {
      try {
        const run = await this.plugin.api.runAgent("maintenance");
        new Notice(`Maintenance Agent finished (${run.status}).`);
        await this.render();
      } catch (err) {
        new Notice(`Agent error: ${err instanceof Error ? err.message : String(err)}`);
      }
    };

    const flushBtn = actions.createEl("button", { text: "Retry Queue" });
    flushBtn.onclick = async () => {
      await this.plugin.flushQueue();
      await this.render();
    };

    const archiveBtn = actions.createEl("button", { text: "Pull Archives" });
    archiveBtn.onclick = async () => {
      await this.plugin.pullPendingArchives(false);
      await this.render();
    };

    // Ask AI Chat Box
    container.createEl("h5", { text: "Ask Your Vault" });
    const reset = container.createEl("button", { text: "New chat with vault history" });
    reset.onclick = async () => {
      this.plugin.api.startNewChat();
      this.lastAnswer = this.chatInputValue = "";
      this.lastCitations = [];
      await this.render();
    };
    const chatRow = container.createDiv({ cls: "nexus-actions" });
    const input = chatRow.createEl("input", {
      type: "text",
      placeholder: "Ask a question...",
    });
    input.value = this.chatInputValue;
    input.style.width = "100%";
    const askBtn = chatRow.createEl("button", { text: "Ask" });
    askBtn.onclick = async () => {
      const q = input.value.trim();
      if (!q) return;
      await this.askAndShow(q);
    };

    if (this.lastAnswer) {
      const ansBox = container.createDiv({ cls: "nexus-suggestion-item" });
      ansBox.createDiv({ text: this.lastAnswer, cls: "nexus-suggestion-desc" });
      if (this.lastCitations.length > 0) {
        const citeDiv = ansBox.createDiv({ cls: "nexus-muted" });
        citeDiv.style.marginTop = "6px";
        citeDiv.setText(`Sources: ${this.lastCitations.join(" | ")}`);
      }
    }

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
        if (item.kind === "agent_action") {
          const btnRow = card.createDiv({ cls: "nexus-actions" });
          btnRow.style.marginTop = "6px";
          const approveBtn = btnRow.createEl("button", { text: "Approve" });
          approveBtn.onclick = async () => {
            try {
              await this.plugin.api.decideApproval(item.id, "approved");
              new Notice("Action approved.");
              await this.render();
            } catch (err) {
              new Notice(`Failed: ${err instanceof Error ? err.message : String(err)}`);
            }
          };
          const rejectBtn = btnRow.createEl("button", { text: "Reject" });
          rejectBtn.onclick = async () => {
            try {
              await this.plugin.api.decideApproval(item.id, "rejected");
              new Notice("Action rejected.");
              await this.render();
            } catch (err) {
              new Notice(`Failed: ${err instanceof Error ? err.message : String(err)}`);
            }
          };
        }
      }
    } catch (err) {
      container.createDiv({
        text: `Failed to load suggestions: ${err instanceof Error ? err.message : String(err)}`,
        cls: "nexus-muted",
      });
    }
  }
}
