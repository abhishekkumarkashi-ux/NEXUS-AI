import type {
  AgentAction,
  AgentDescriptor,
  AgentRun,
  ArchiveContentHit,
  AskResponse,
  ChatArchiveStatus,
  Consolidation,
  Contradiction,
  Conversation,
  CrossProjectMatch,
  HealthReport,
  ImportExportResult,
  KnowledgeGap,
  MemoryDetail,
  MemoryItem,
  MessageItem,
  ProjectItem,
  Recommendation,
  RelationshipItem,
  SubgraphResponse,
  SystemStatus,
  TaskItem,
  User,
  Vault,
} from "./types";

const TOKEN_KEY = "nexus_token";
const BASE_URL_KEY = "nexus_api_url";

let unauthorizedHandler: (() => void) | null = null;

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

export function getStoredToken(): string {
  return localStorage.getItem(TOKEN_KEY) ?? "";
}

export function setStoredToken(token: string): void {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

export function getStoredApiUrl(): string {
  const saved = localStorage.getItem(BASE_URL_KEY);
  if (saved !== null) return saved;
  const envUrl = (import.meta as { env?: Record<string, string | undefined> }).env
    ?.VITE_API_BASE_URL;
  return envUrl ? envUrl.trim().replace(/\/+$/, "") : "";
}

export function setStoredApiUrl(url: string): void {
  const trimmed = url.trim().replace(/\/+$/, "");
  if (trimmed && !/^https?:\/\//i.test(trimmed)) {
    throw new Error("Backend URL must start with http:// or https://");
  }
  localStorage.setItem(BASE_URL_KEY, trimmed);
}

function formatErrorDetail(data: unknown, fallback: string): string {
  if (!data || typeof data !== "object") return fallback;
  const record = data as { error?: { message?: unknown }; detail?: unknown };
  if (typeof record.error?.message === "string" && record.error.message) {
    return record.error.message;
  }
  if (typeof record.detail === "string" && record.detail) {
    return record.detail;
  }
  if (Array.isArray(record.detail) && record.detail.length > 0) {
    const parts = record.detail
      .map((item) => {
        if (typeof item === "string") return item;
        if (item && typeof item === "object") {
          const entry = item as { loc?: unknown[]; msg?: unknown };
          const field = Array.isArray(entry.loc) ? entry.loc.slice(-1)[0] : "";
          const msg = typeof entry.msg === "string" ? entry.msg : JSON.stringify(item);
          return field ? `${String(field)}: ${msg}` : msg;
        }
        return String(item);
      })
      .filter(Boolean);
    if (parts.length > 0) return parts.join("; ");
  }
  return fallback;
}

export interface HealthCheckResult {
  ok: boolean;
  isNexus: boolean;
  app?: string;
  version?: string;
  env?: string;
  message: string;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const base = getStoredApiUrl();
  const token = getStoredToken();
  const headers: Record<string, string> = {
    ...(init.body ? { "Content-Type": "application/json" } : {}),
    ...(init.headers as Record<string, string> | undefined),
  };
  if (token) headers.Authorization = `Bearer ${token}`;

  const res = await fetch(`${base}${path}`, { ...init, headers });
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      message = formatErrorDetail(data, message);
    } catch {
      // ignore non-json error body
    }
    if (res.status === 401 && !path.startsWith("/api/v1/auth/login") && !path.startsWith("/api/v1/auth/register")) {
      setStoredToken("");
      unauthorizedHandler?.();
    }
    if (res.status === 404 && path.startsWith("/api/v1/auth/")) {
      message =
        "Auth endpoint returned 404 Not Found. Check that the backend proxy or URL points to NEXUS AI (not another service on port 8000).";
    }
    throw new Error(message);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export const api = {
  checkHealth: async (baseUrlOverride?: string): Promise<HealthCheckResult> => {
    const base =
      baseUrlOverride !== undefined
        ? baseUrlOverride.trim().replace(/\/+$/, "")
        : getStoredApiUrl();
    try {
      const res = await fetch(`${base}/health`);
      if (!res.ok) {
        return {
          ok: false,
          isNexus: false,
          message: `Health check returned HTTP ${res.status}. Make sure NEXUS AI is running at ${base || "the Vite proxy target"}.`,
        };
      }
      const data = (await res.json()) as {
        status?: string;
        app?: string;
        version?: string;
        env?: string;
      };
      const isNexus = data.status === "ok" && data.app === "NEXUS AI";
      if (!isNexus) {
        return {
          ok: false,
          isNexus: false,
          app: data.app,
          message: `Connected server is not NEXUS AI (reported app: ${data.app ?? "unknown"}). Check VITE_API_PROXY_TARGET or Backend URL.`,
        };
      }
      return {
        ok: true,
        isNexus: true,
        app: data.app,
        version: data.version,
        env: data.env,
        message: `Connected to NEXUS AI v${data.version ?? "?"} (${data.env ?? "unknown"})`,
      };
    } catch (err) {
      return {
        ok: false,
        isNexus: false,
        message: `Cannot reach backend: ${err instanceof Error ? err.message : String(err)}`,
      };
    }
  },
  register: (email: string, username: string, password: string) =>
    request<User>("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify({ email, username, password }),
    }),
  login: (email: string, password: string) =>
    request<{ access_token: string; user: User }>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  me: () => request<User>("/api/v1/auth/me"),
  systemStatus: () => request<SystemStatus>("/api/v1/system/status"),

  listVaults: () => request<Vault[]>("/api/v1/vaults"),
  createVault: (name: string, description = "") =>
    request<Vault>("/api/v1/vaults", {
      method: "POST",
      body: JSON.stringify({ name, description }),
    }),
  ingestText: (vault_id: string, relative_path: string, title: string, content: string) =>
    request<{ note_id: string; status: string }>("/api/v1/notes/ingest/text", {
      method: "POST",
      body: JSON.stringify({ vault_id, relative_path, title, content, source_type: "paste" }),
    }),

  chatSummary: (vaultId: string) =>
    request<{ summary: string }>(`/api/v1/chat-archive/summary?vault_id=${encodeURIComponent(vaultId)}`),
  listConversations: (vaultId: string) =>
    request<Conversation[]>(`/api/v1/chat/conversations?vault_id=${encodeURIComponent(vaultId)}`),
  createConversation: (vault_id: string, title: string) =>
    request<Conversation>("/api/v1/chat/conversations", {
      method: "POST",
      body: JSON.stringify({ vault_id, title }),
    }),
  listMessages: (convId: string) =>
    request<MessageItem[]>(`/api/v1/chat/conversations/${convId}/messages`),
  ask: (convId: string, question: string, mode: "hybrid" | "vector" | "keyword" = "hybrid", use_history = true) =>
    request<AskResponse>(`/api/v1/chat/conversations/${convId}/ask`, {
      method: "POST",
      body: JSON.stringify({ question, mode, use_history }),
    }),

  listMemories: (params: { vaultId: string; category?: string; query?: string }) => {
    const q = new URLSearchParams({ vault_id: params.vaultId });
    if (params.category && params.category !== "all") q.set("category", params.category);
    if (params.query?.trim()) q.set("query", params.query.trim());
    return request<MemoryItem[]>(`/api/v1/memories?${q.toString()}`);
  },
  getMemory: (id: string) => request<MemoryDetail>(`/api/v1/memories/${id}`),
  reinforceMemory: (id: string) =>
    request<MemoryItem>(`/api/v1/memories/${id}/reinforce`, { method: "POST" }),
  updateMemory: (id: string, body: Partial<{ is_pinned: boolean; status: string }>) =>
    request<MemoryItem>(`/api/v1/memories/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ ...body, create_new_version: false }),
    }),
  sweepMemories: (vaultId: string) =>
    request<{ memories_evaluated: number; review_due_flagged: number; protected_pinned: number }>(
      `/api/v1/memories/sweep/${vaultId}`,
      { method: "POST" }
    ),

  getSubgraph: (vaultId: string, entityId?: string) => {
    const q = new URLSearchParams({ vault_id: vaultId, depth: "2", limit: "80" });
    if (entityId) q.set("entity_id", entityId);
    return request<SubgraphResponse>(`/api/v1/graph/subgraph?${q.toString()}`);
  },
  extractGraphVault: (vaultId: string) =>
    request<{ notes_processed: number; entities_created: number; relationships_created: number }>(
      `/api/v1/graph/extract-vault/${vaultId}`,
      { method: "POST" }
    ),
  updateRelationship: (id: string, status: "verified" | "rejected") =>
    request<RelationshipItem>(`/api/v1/graph/relationships/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),

  listAgents: () => request<AgentDescriptor[]>("/api/v1/agents"),
  listAgentRuns: (vaultId: string) =>
    request<AgentRun[]>(`/api/v1/agents/runs?vault_id=${encodeURIComponent(vaultId)}`),
  runAgent: (vault_id: string, agent_name: string, input_json: Record<string, unknown> = {}) =>
    request<AgentRun>("/api/v1/agents/run", {
      method: "POST",
      body: JSON.stringify({ vault_id, agent_name, input_json }),
    }),
  cancelRun: (runId: string) =>
    request<AgentRun>(`/api/v1/agents/runs/${runId}/cancel`, { method: "POST" }),
  pendingApprovals: (vaultId: string) =>
    request<AgentAction[]>(`/api/v1/agents/approvals/pending?vault_id=${encodeURIComponent(vaultId)}`),
  decideApproval: (actionId: string, decision: "approved" | "rejected") =>
    request<AgentAction>(`/api/v1/agents/approvals/${actionId}`, {
      method: "POST",
      body: JSON.stringify({ decision }),
    }),

  healthReport: (vaultId: string) =>
    request<HealthReport>(`/api/v1/intelligence/health-report?vault_id=${encodeURIComponent(vaultId)}`),
  gaps: (vaultId: string) =>
    request<KnowledgeGap[]>(`/api/v1/intelligence/gaps?vault_id=${encodeURIComponent(vaultId)}`),
  contradictions: (vaultId: string) =>
    request<Contradiction[]>(`/api/v1/intelligence/contradictions?vault_id=${encodeURIComponent(vaultId)}`),
  resolveContradiction: (reviewId: string, resolution: "keep_a" | "keep_b" | "keep_both" | "dismiss") =>
    request(`/api/v1/intelligence/contradictions/${reviewId}/resolve`, {
      method: "POST",
      body: JSON.stringify({ resolution }),
    }),
  consolidations: (vaultId: string) =>
    request<Consolidation[]>(`/api/v1/intelligence/consolidations?vault_id=${encodeURIComponent(vaultId)}`),
  crossProject: (vaultId: string) =>
    request<CrossProjectMatch[]>(`/api/v1/intelligence/cross-project?vault_id=${encodeURIComponent(vaultId)}`),
  recommendations: (vaultId: string) =>
    request<Recommendation[]>(`/api/v1/intelligence/recommendations?vault_id=${encodeURIComponent(vaultId)}`),
  dismissRecommendation: (vaultId: string, rec_id: string) =>
    request(`/api/v1/intelligence/recommendations/dismiss?vault_id=${encodeURIComponent(vaultId)}`, {
      method: "POST",
      body: JSON.stringify({ rec_id }),
    }),

  listProjects: (vaultId: string) =>
    request<ProjectItem[]>(`/api/v1/projects?vault_id=${encodeURIComponent(vaultId)}`),
  createProject: (body: { vault_id: string; name: string; description: string; objectives_json: string[] }) =>
    request<ProjectItem>("/api/v1/projects", { method: "POST", body: JSON.stringify(body) }),
  listTasks: (vaultId: string) =>
    request<TaskItem[]>(`/api/v1/tasks?vault_id=${encodeURIComponent(vaultId)}`),
  createTask: (body: { vault_id: string; project_id?: string; title: string; priority: string }) =>
    request<TaskItem>("/api/v1/tasks", { method: "POST", body: JSON.stringify(body) }),
  updateTaskStatus: (id: string, status: string) =>
    request<TaskItem>(`/api/v1/tasks/${id}`, { method: "PATCH", body: JSON.stringify({ status }) }),

  chatArchiveStatus: (params: {
    vaultId: string;
    platform?: string;
    query?: string;
    sortBy?: "updated_at" | "captured_at";
  }) => {
    const q = new URLSearchParams({ vault_id: params.vaultId });
    if (params.platform && params.platform !== "all") q.set("platform", params.platform);
    if (params.query?.trim()) q.set("query", params.query.trim());
    if (params.sortBy) q.set("sort_by", params.sortBy);
    return request<ChatArchiveStatus>(`/api/v1/chat-archive/status?${q.toString()}`);
  },
  retryChatArchive: (itemId: string) =>
    request(`/api/v1/chat-archive/retry/${encodeURIComponent(itemId)}`, { method: "POST" }),
  deleteChatArchive: (itemId: string) =>
    request(`/api/v1/chat-archive/${encodeURIComponent(itemId)}`, { method: "DELETE" }),
  searchArchiveContent: (vaultId: string, query: string) =>
    request<{ hits: ArchiveContentHit[] }>("/api/v1/search", {
      method: "POST",
      body: JSON.stringify({
        vault_id: vaultId,
        query,
        mode: "hybrid",
        top_k: 10,
        filters: { tags: ["nexus/chat-archive"] },
      }),
    }),
  importChatExport: async (
    vaultId: string,
    file: File,
    platformHint: string,
    commit: boolean
  ): Promise<ImportExportResult> => {
    const base = getStoredApiUrl();
    const token = getStoredToken();
    const form = new FormData();
    form.append("vault_id", vaultId);
    form.append("platform_hint", platformHint);
    form.append("commit", String(commit));
    form.append("file", file);
    const res = await fetch(`${base}/api/v1/chat-archive/import`, {
      method: "POST",
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: form,
    });
    if (!res.ok) {
      let msg = `Import failed (${res.status})`;
      try {
        const data = await res.json();
        msg = formatErrorDetail(data, msg);
      } catch {
        // ignore non-json body
      }
      throw new Error(msg);
    }
    return res.json() as Promise<ImportExportResult>;
  },
};
