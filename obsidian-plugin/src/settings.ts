import { App, Notice, PluginSettingTab, Setting } from "obsidian";
import type NexusAiPlugin from "./main";

export class NexusSettingTab extends PluginSettingTab {
  plugin: NexusAiPlugin;

  constructor(app: App, plugin: NexusAiPlugin) {
    super(app, plugin);
    this.plugin = plugin;
  }

  display(): void {
    const { containerEl } = this;
    containerEl.empty();

    containerEl.createEl("h2", { text: "NEXUS AI — Integration Settings" });

    new Setting(containerEl)
      .setName("Backend URL")
      .setDesc("Local or remote NEXUS AI FastAPI server URL (default localhost-only).")
      .addText((text) =>
        text
          .setPlaceholder("http://127.0.0.1:8000")
          .setValue(this.plugin.settings.backendUrl)
          .onChange(async (value) => {
            this.plugin.settings.backendUrl = value.trim();
            await this.plugin.savePersistedState();
          })
      );

    new Setting(containerEl)
      .setName("Vault ID")
      .setDesc("UUID of this vault in NEXUS AI.")
      .addText((text) =>
        text
          .setPlaceholder("Enter vault UUID")
          .setValue(this.plugin.settings.vaultId)
          .onChange(async (value) => {
            this.plugin.settings.vaultId = value.trim();
            await this.plugin.savePersistedState();
          })
      );

    new Setting(containerEl)
      .setName("Authentication Token")
      .setDesc("JWT bearer token obtained from /api/v1/auth/login.")
      .addText((text) => {
        text.inputEl.type = "password";
        text
          .setPlaceholder("Bearer JWT token")
          .setValue(this.plugin.settings.authToken)
          .onChange(async (value) => {
            this.plugin.settings.authToken = value.trim();
            await this.plugin.savePersistedState();
          });
      });

    new Setting(containerEl)
      .setName("Auto-sync vault changes")
      .setDesc("Automatically synchronize note create, modify, rename, and delete events.")
      .addToggle((toggle) =>
        toggle.setValue(this.plugin.settings.autoSync).onChange(async (value) => {
          this.plugin.settings.autoSync = value;
          await this.plugin.savePersistedState();
        })
      );

    new Setting(containerEl)
      .setName("Excluded folders")
      .setDesc("Comma-separated relative folder paths excluded from sync.")
      .addText((text) =>
        text
          .setPlaceholder(".obsidian, .trash, .git")
          .setValue(this.plugin.settings.excludedFolders.join(", "))
          .onChange(async (value) => {
            this.plugin.settings.excludedFolders = value
              .split(",")
              .map((s) => s.trim())
              .filter(Boolean);
            await this.plugin.savePersistedState();
          })
      );

    new Setting(containerEl)
      .setName("Chat Archive folder")
      .setDesc("Vault folder where captured chatbot conversations are permanently saved as Markdown.")
      .addText((text) =>
        text
          .setPlaceholder("NEXUS AI/Chat Archive")
          .setValue(this.plugin.settings.chatArchiveFolder)
          .onChange(async (value) => {
            this.plugin.settings.chatArchiveFolder = value.trim() || "NEXUS AI/Chat Archive";
            await this.plugin.savePersistedState();
          })
      );

    new Setting(containerEl)
      .setName("Auto-pull pending chat archives")
      .setDesc("Periodically pull queued chatbot conversations from NEXUS backend into your vault.")
      .addToggle((toggle) =>
        toggle.setValue(this.plugin.settings.autoPullArchives).onChange(async (value) => {
          this.plugin.settings.autoPullArchives = value;
          await this.plugin.savePersistedState();
        })
      );

    new Setting(containerEl)
      .setName("Test connection")
      .setDesc("Verify reachability of the configured NEXUS AI backend.")
      .addButton((button) =>
        button.setButtonText("Check Health").onClick(async () => {
          try {
            const status = await this.plugin.api.getSyncStatus();
            new Notice(`Vault connected. ${status.indexed_notes ?? 0} notes indexed.`);
            await this.plugin.syncConnectedVault();
          } catch (error) {
            new Notice(error instanceof Error ? error.message : "Cannot access vault.");
          }
          await this.plugin.refreshSidebar();
        })
      );
  }
}
