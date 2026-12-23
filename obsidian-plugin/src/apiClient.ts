import type {
  NexusPluginSettings,
  PendingArchiveItem,
  SidebarSuggestionItem,
  SyncBatchResponse,
  SyncEventPayload,
  SyncEventResponse,
  SyncStatusResponse,
} from "./types";

export interface HttpResponseLike {
  status: number;
  text: string;
}

export type HttpTransport = (request: {
  url: string;
  method: string;
  headers: Record<string, string>;
  body?: string;
}) => Promise<HttpResponseLike>;

export class NexusApiError extends Error {
  constructor(
    message: string,
    public readonly statusCode: number
  ) {
    super(message);
    this.name = "NexusApiError";
  }
}

export class NexusApiClient {
  private activeConvByVault = new Map<string, string>();

  constructor(
    private getSettings: () => NexusPluginSettings,
    private transport: HttpTransport
  ) {}

  private buildUrl(path: string): string {
    const base = this.getSettings().backendUrl.replace(/\/+$/, "");
    return `${base}${path}`;
  }

  private buildHeaders(includeJson = true): Record<string, string> {
    const headers: Record<string, string> = {};
    const token = this.getSettings().authToken.trim();
    if (includeJson) headers["Content-Type"] = "application/json";
    if (token) headers.Authorization = `Bearer ${token}`;
    return headers;
  }

  private async requestJson<T>(method: string, path: string, body?: unknown): Promise<T> {
    const response = await this.transport({
      url: this.buildUrl(path),
      method,
      headers: this.buildHeaders(body !== undefined),
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });

    if (response.status < 200 || response.status >= 300) {
      throw new NexusApiError(
        response.status === 401 ? "Sign in again. Update the NEXUS token in Obsidian settings." :
        response.status === 404 ? "NEXUS resource unavailable. Verify the server and vault ID." :
        `NEXUS backend error (${response.status})`,
        response.status
      );
    }
    return JSON.parse(response.text) as T;
  }

  async checkHealth(): Promise<boolean> {
    try {
      const data = await this.requestJson<{ status: string; app?: string }>("GET", "/health");
      return data.status === "ok" && data.app === "NEXUS AI";
    } catch {
      return false;
    }
  }

  async sendSyncEvent(event: SyncEventPayload): Promise<SyncEventResponse> {
    const vaultId = this.getSettings().vaultId.trim();
    if (!vaultId) {
      throw new NexusApiError("Vault ID is not configured in NEXUS AI settings", 400);
    }
    return this.requestJson<SyncEventResponse>(
      "POST",
      `/api/v1/vaults/${encodeURIComponent(vaultId)}/sync/event`,
      event
    );
  }

  async sendSyncBatch(events: SyncEventPayload[]): Promise<SyncBatchResponse> {
    const vaultId = this.getSettings().vaultId.trim();
    if (!vaultId) {
      throw new NexusApiError("Vault ID is not configured in NEXUS AI settings", 400);
    }
    return this.requestJson<SyncBatchResponse>(
      "POST",
      `/api/v1/vaults/${encodeURIComponent(vaultId)}/sync/batch`,
      { events }
    );
  }

  async getSyncStatus(): Promise<SyncStatusResponse> {
    const vaultId = this.getSettings().vaultId.trim();
    if (!vaultId) {
      throw new NexusApiError("Vault ID is not configured in NEXUS AI settings", 400);
    }
    return this.requestJson<SyncStatusResponse>(
      "GET",
      `/api/v1/vaults/${encodeURIComponent(vaultId)}/sync/status`
    );
  }

  async getSuggestions(): Promise<SidebarSuggestionItem[]> {
    const vaultId = this.getSettings().vaultId.trim();
    if (!vaultId) return [];
    return this.requestJson<SidebarSuggestionItem[]>(
      "GET",
      `/api/v1/vaults/${encodeURIComponent(vaultId)}/suggestions`
    );
  }

  async search(query: string, topK = 5): Promise<{
    hits: { note_id: string; relative_path: string; title: string; rerank_score: number; content: string }[];
  }> {
    const vaultId = this.getSettings().vaultId.trim();
    if (!vaultId) {
      throw new NexusApiError("Vault ID is not configured in NEXUS AI settings", 400);
    }
    return this.requestJson("POST", "/api/v1/search", {
      vault_id: vaultId,
      query,
      mode: "hybrid",
      top_k: topK,
    });
  }

  startNewChat(): void {
    this.activeConvByVault.clear();
  }

  async askVault(question: string): Promise<{
    answer: string;
    answer_mode?: string;
    sufficient_evidence: boolean;
    citations: { label: string; relative_path: string; score: number }[];
  }> {
    const vaultId = this.getSettings().vaultId.trim();
    if (!vaultId) {
      throw new NexusApiError("Vault ID is not configured in NEXUS AI settings", 400);
    }
    let convId = this.activeConvByVault.get(vaultId);
    if (!convId) {
      const conv = await this.requestJson<{ id: string }>("POST", "/api/v1/chat/conversations", {
        vault_id: vaultId,
        title: question.slice(0, 60),
      });
      convId = conv.id;
      this.activeConvByVault.set(vaultId, convId);
    }
    return this.requestJson("POST", `/api/v1/chat/conversations/${convId}/ask`, {
      question,
      use_history: true,
      mode: "hybrid",
      top_k: 5,
    });
  }

  async runAgent(agentName: string, inputJson: Record<string, unknown> = {}): Promise<{
    id: string;
    status: string;
  }> {
    const vaultId = this.getSettings().vaultId.trim();
    if (!vaultId) {
      throw new NexusApiError("Vault ID is not configured in NEXUS AI settings", 400);
    }
    return this.requestJson("POST", "/api/v1/agents/run", {
      vault_id: vaultId,
      agent_name: agentName,
      input_json: inputJson,
    });
  }

  async decideApproval(actionId: string, decision: "approved" | "rejected"): Promise<{
    id: string;
    approval_status: string;
  }> {
    return this.requestJson("POST", `/api/v1/agents/approvals/${encodeURIComponent(actionId)}`, {
      decision,
    });
  }

  async getPendingArchives(limit = 20): Promise<PendingArchiveItem[]> {
    const vaultId = this.getSettings().vaultId.trim();
    if (!vaultId) {
      throw new NexusApiError("Vault ID is not configured in NEXUS AI settings", 400);
    }
    return this.requestJson<PendingArchiveItem[]>(
      "GET",
      `/api/v1/chat-archive/pending?vault_id=${encodeURIComponent(vaultId)}&limit=${limit}`
    );
  }

  async ackArchiveDelivery(payload: {
    revision: number;
    id: string;
    status: "written" | "failed";
    vault_relative_path?: string;
    error_message?: string;
  }): Promise<{ id: string; delivery_status: string }> {
    return this.requestJson("POST", "/api/v1/chat-archive/ack", payload);
  }
}
