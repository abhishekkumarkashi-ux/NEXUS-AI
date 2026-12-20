import type {
  NexusPluginSettings,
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
        `NEXUS backend error (${response.status}): ${response.text || "Request failed"}`,
        response.status
      );
    }
    return JSON.parse(response.text) as T;
  }

  async checkHealth(): Promise<boolean> {
    try {
      const data = await this.requestJson<{ status: string }>("GET", "/health");
      return data.status === "ok";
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
}
