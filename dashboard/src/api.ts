import type {
  AgentAction,
  AgentDescriptor,
  AgentRun,
  AskResponse,
  Consolidation,
  Contradiction,
  Conversation,
  CrossProjectMatch,
  HealthReport,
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

export function getStoredToken(): string {
  return localStorage.getItem(TOKEN_KEY) ?? "";
}

export function setStoredToken(token: string): void {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

export function getStoredApiUrl(): string {
  return localStorage.getItem(BASE_URL_KEY) ?? "";
}

export function setStoredApiUrl(url: string): void {
  const trimmed = url.trim().replace(/\/+$/, "");
  if (trimmed && !/^https?:\/\//i.test(trimmed)) {
    throw new Error("Backend URL must start with http:// or https://");
  }
  localStorage.setItem(BASE_URL_KEY, trimmed);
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
      message = data?.error?.message ?? data?.detail ?? message;
    } catch {
      // ignore non-json error body
    }
    throw new Error(message);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export const api = {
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

  listConversations: (vaultId: string) =>
    request<Conversation[]>(`/api/v1/chat/conversations?vault_id=${encodeURIComponent(vaultId)}`),
  createConversation: (vault_id: string, title: string) =>
    request<Conversation>("/api/v1/chat/conversations", {
      method: "POST",
      body: JSON.stringify({ vault_id, title }),
    }),
  listMessages: (convId: string) =>
    request<MessageItem[]>(`/api/v1/chat/conversations/${convId}/messages`),
  ask: (convId: string, question: string, mode: "hybrid" | "vector" | "keyword" = "hybrid") =>
    request<AskResponse>(`/api/v1/chat/conversations/${convId}/ask`, {
      method: "POST",
      body: JSON.stringify({ question, mode }),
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
};
