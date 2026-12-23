export interface User {
  id: string;
  email: string;
  username: string;
  is_active: boolean;
}

export interface Vault {
  id: string;
  name: string;
  path: string | null;
  description: string | null;
  sync_status: string;
  last_synced_at: string | null;
}

export interface SystemStatus {
  app_name: string;
  version: string;
  environment: string;
  privacy_mode: string;
  answer_engine: string;
  answer_mode: string;
  retrieval_fusion: string;
  embedding_provider: string;
  embedding_model: string;
  embedding_dimension: number;
  qdrant_mode: string;
  chunk_size_tokens: number;
  chunk_overlap_tokens: number;
  memory_review_days: number;
  host: string;
  port: number;
}

export interface Conversation {
  id: string;
  vault_id: string;
  title: string;
  context_note_id: string | null;
  created_at: string;
}

export interface CitationItem {
  label: string;
  note_id: string;
  chunk_id: string;
  relative_path: string;
  title: string;
  heading_hierarchy: string;
  excerpt: string;
  score: number;
}

export interface MessageItem {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  citations_json: CitationItem[];
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface EvidenceItem {
  text: string;
  kind: "prose" | "list" | "code";
  language: string;
  label: string;
  note_id: string;
  chunk_id: string;
  relative_path: string;
  title: string;
  heading_hierarchy: string;
  score: number;
}

export interface RetrievalMeta {
  vector_search: boolean;
  keyword_search: boolean;
  fusion: string;
  mode: "hybrid" | "vector" | "keyword";
}

export interface AskResponse {
  conversation_id: string;
  message_id: string;
  answer: string;
  answer_mode: "extractive" | "local_ai";
  generated: boolean;
  history_summary: string;
  answer_engine: string;
  sufficient_evidence: boolean;
  citations: CitationItem[];
  evidence: EvidenceItem[];
  retrieval: RetrievalMeta;
  retrieved_facts_note: string;
  suggestions: string[];
  rewritten_query: string;
}

export interface MemoryItem {
  id: string;
  vault_id: string;
  project_id: string | null;
  category: "semantic" | "episodic" | "procedural" | "project";
  title: string;
  content: string;
  summary: string | null;
  status: string;
  importance: number;
  confidence: number;
  recency_score: number;
  access_count: number;
  source_reliability: number;
  composite_score: number;
  is_pinned: boolean;
  version: number;
  tags_json: string[];
  metadata_json: {
    score_breakdown?: {
      factors: Record<string, number>;
      weights: Record<string, number>;
      composite_score: number;
    };
  };
  updated_at: string;
}

export interface MemoryDetail extends MemoryItem {
  sources: { id: string; note_id: string | null; excerpt: string; reliability: number }[];
  reviews: { id: string; review_type: string; status: string; reason: string }[];
}

export interface EntityItem {
  id: string;
  name: string;
  normalized_name: string;
  entity_type: string;
  description: string | null;
  mention_count: number;
}

export interface RelationshipItem {
  id: string;
  source_entity_id: string;
  target_entity_id: string;
  relation_type: string;
  confidence: number;
  status: "verified" | "suggested" | "rejected";
  evidence_excerpt: string;
  source_note_id: string | null;
}

export interface SubgraphResponse {
  vault_id: string;
  node_count: number;
  edge_count: number;
  nodes: EntityItem[];
  edges: RelationshipItem[];
}

export interface AgentDescriptor {
  name: string;
  title: string;
  description: string;
  permissions: string[];
  can_propose_actions: boolean;
}

export interface AgentAction {
  id: string;
  agent_run_id: string;
  action_type: string;
  target_path: string | null;
  description: string;
  requires_approval: boolean;
  approval_status: string;
  executed_at: string | null;
}

export interface AgentRun {
  id: string;
  agent_name: string;
  task_type: string;
  status: string;
  output_json: Record<string, unknown>;
  error_message: string | null;
  created_at: string;
  actions?: AgentAction[];
}

export interface HealthReport {
  vault_id: string;
  health_score: number;
  active_notes: number;
  total_memories: number;
  gaps_count: number;
  contradictions_count: number;
  consolidations_count: number;
  outdated_notes_count: number;
  cross_project_count: number;
  recommendations_count: number;
}

export interface KnowledgeGap {
  gap_id: string;
  gap_type: string;
  topic: string;
  explanation: string;
  evidence: string[];
  suggested_action: string;
}

export interface Contradiction {
  review_id: string | null;
  memory_a_id: string;
  memory_a_title: string;
  evidence_a: string;
  memory_b_id: string;
  memory_b_title: string;
  evidence_b: string;
  reason: string;
  explanation: string;
  newer_memory_id: string;
}

export interface Consolidation {
  proposal_id: string;
  target_type: string;
  titles: string[];
  similarity: number;
  explanation: string;
  proposed_action: string;
}

export interface CrossProjectMatch {
  source_project_name: string;
  target_project_name: string;
  reusable_type: string;
  title: string;
  evidence: string;
  explanation: string;
  similarity: number;
}

export interface Recommendation {
  rec_id: string;
  rec_type: string;
  priority: string;
  title: string;
  explanation: string;
  evidence: string[];
}

export interface ProjectItem {
  id: string;
  vault_id: string;
  name: string;
  description: string | null;
  status: string;
  objectives_json: string[];
  blockers_json: string[];
  decisions_json: { title?: string; detail?: string }[];
}

export interface TaskItem {
  id: string;
  vault_id: string;
  project_id: string | null;
  title: string;
  status: string;
  priority: string;
}

export interface ChatArchiveItem {
  id: string;
  vault_id: string;
  archive_id: string;
  platform: "chatgpt" | "gemini" | "claude" | "copilot";
  title: string;
  source_url: string | null;
  source_conversation_id: string | null;
  content_fingerprint: string;
  revision: number;
  capture_status: "complete" | "streaming" | "incomplete" | "partial";
  delivery_status: "pending" | "delivered" | "acknowledged" | "failed" | "deleted";
  message_count: number;
  attachment_count: number;
  vault_relative_path: string | null;
  captured_at: string;
  source_updated_at: string;
  acknowledged_at: string | null;
  attempts: number;
  max_attempts: number;
  last_error: string | null;
}

export interface ChatArchiveStatus {
  vault_id: string;
  total: number;
  pending: number;
  delivered: number;
  acknowledged: number;
  failed: number;
  incomplete_captures: number;
  by_platform: Record<string, number>;
  items: ChatArchiveItem[];
}

export interface ImportPreviewItem {
  archive_id: string;
  platform: string;
  title: string;
  message_count: number;
  source_conversation_id: string | null;
  capture_status: string;
  already_archived: boolean;
}

export interface ImportExportResult {
  committed: boolean;
  total_parsed: number;
  queued: number;
  updated: number;
  unchanged: number;
  errors: string[];
  items: ImportPreviewItem[];
}

export interface ArchiveContentHit {
  chunk_id: string;
  note_id: string;
  relative_path: string;
  title: string;
  content: string;
  rerank_score: number;
}
