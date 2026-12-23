import { useEffect, useState } from "react";
import { api } from "../api";
import { Badge, EmptyState, StatCard } from "../components/ui";
import type { ArchiveContentHit, ChatArchiveStatus, ImportExportResult } from "../types";

const PLATFORMS = [
  { id: "all", label: "All Platforms" },
  { id: "chatgpt", label: "ChatGPT" },
  { id: "gemini", label: "Gemini" },
  { id: "claude", label: "Claude" },
  { id: "copilot", label: "Microsoft Copilot" },
];

export function ChatArchivePage({ vaultId }: { vaultId: string }) {
  const [status, setStatus] = useState<ChatArchiveStatus | null>(null);
  const [platform, setPlatform] = useState("all");
  const [query, setQuery] = useState("");
  const [sortBy, setSortBy] = useState<"updated_at" | "captured_at">("updated_at");
  const [contentQuery, setContentQuery] = useState("");
  const [contentHits, setContentHits] = useState<ArchiveContentHit[]>([]);
  const [importFile, setImportFile] = useState<File | null>(null);
  const [importPlatform, setImportPlatform] = useState("chatgpt");
  const [importResult, setImportResult] = useState<ImportExportResult | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const load = async () => {
    try {
      setError("");
      const data = await api.chatArchiveStatus({ vaultId, platform, query, sortBy });
      setStatus(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  useEffect(() => {
    setContentHits([]);
    setImportResult(null);
    void load();
  }, [vaultId, platform, sortBy]);

  const handleContentSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!contentQuery.trim()) return;
    try {
      setError("");
      const res = await api.searchArchiveContent(vaultId, contentQuery.trim());
      setContentHits(res.hits);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleRetry = async (id: string) => {
    try {
      setError("");
      await api.retryChatArchive(id);
      setNotice("Item re-queued for Obsidian plugin delivery.");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleDelete = async (id: string, title: string) => {
    if (!window.confirm(`Remove "${title}" from archive history and the delivery queue? Saved replies, synced notes and Obsidian files remain.`)) {
      return;
    }
    try {
      setError("");
      await api.deleteChatArchive(id);
      setNotice("Removed from archive queue.");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const runImport = async (commit: boolean) => {
    if (!importFile) return;
    try {
      setError("");
      const res = await api.importChatExport(vaultId, importFile, importPlatform, commit);
      setImportResult(res);
      if (commit) {
        setNotice(`Queued ${res.queued} new, ${res.updated} updated (${res.unchanged} unchanged). Pull in Obsidian to write Markdown.`);
        await load();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Chat Archive</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Conversations captured from ChatGPT, Gemini, Claude, and Microsoft Copilot, permanently stored as Obsidian Markdown.
          </p>
        </div>
        <button className="nexus-btn-secondary" onClick={() => void load()}>
          Refresh
        </button>
      </div>

      {error && <div className="rounded-lg bg-rose-500/10 p-3 text-sm text-rose-400">{error}</div>}
      {notice && <div className="rounded-lg bg-emerald-500/10 p-3 text-sm text-emerald-400">{notice}</div>}

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatCard label="Archived in Vault" value={status?.acknowledged ?? "—"} sub="Confirmed Markdown writes" />
        <StatCard label="Pending / Delivered" value={(status?.pending ?? 0) + (status?.delivered ?? 0)} sub="Waiting for plugin ack" />
        <StatCard label="Failed Deliveries" value={status?.failed ?? "—"} sub="Retry available" />
        <StatCard label="Incomplete Captures" value={status?.incomplete_captures ?? "—"} sub="Streaming or partial" />
      </div>

      <div className="nexus-card space-y-3">
        <h2 className="text-base font-semibold">Search Archived Message Content (Hybrid RAG)</h2>
        <form onSubmit={handleContentSearch} className="flex flex-wrap gap-2">
          <input
            className="nexus-input flex-1"
            placeholder="e.g. Python CSV merging"
            value={contentQuery}
            onChange={(e) => setContentQuery(e.target.value)}
          />
          <button type="submit" className="nexus-btn">Search Content</button>
        </form>
        {contentHits.length > 0 && (
          <div className="space-y-2 pt-2">
            {contentHits.map((hit) => (
              <div key={hit.chunk_id} className="rounded-lg border border-slate-200 p-3 text-xs dark:border-slate-800">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium">{hit.relative_path}</span>
                  <Badge tone="indigo">{(hit.rerank_score * 100).toFixed(0)}%</Badge>
                </div>
                <p className="mt-1 whitespace-pre-wrap text-slate-500 dark:text-slate-400">
                  {hit.content.slice(0, 260)}
                </p>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="nexus-card space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          {PLATFORMS.map((p) => (
            <button
              key={p.id}
              onClick={() => setPlatform(p.id)}
              className={`rounded-full px-3 py-1 text-xs font-medium transition ${
                platform === p.id
                  ? "bg-indigo-600 text-white"
                  : "bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-300"
              }`}
            >
              {p.label}
            </button>
          ))}
          <select
            className="nexus-input ml-auto w-auto py-1 text-xs"
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as "updated_at" | "captured_at")}
          >
            <option value="updated_at">Sort: Updated</option>
            <option value="captured_at">Sort: Captured</option>
          </select>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void load();
            }}
            className="flex gap-2"
          >
            <input
              className="nexus-input w-48 py-1 text-xs"
              placeholder="Filter by title..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            <button type="submit" className="nexus-btn-secondary text-xs">Filter</button>
          </form>
        </div>

        {!status || status.items.length === 0 ? (
          <EmptyState text="No archived conversations yet. Capture one using the browser extension or import an official JSON export below." />
        ) : (
          <div className="space-y-2">
            {status.items.map((item) => (
              <div
                key={item.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 p-3 text-sm dark:border-slate-800"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">{item.title}</span>
                    <Badge tone="indigo">{item.platform}</Badge>
                    <Badge
                      tone={
                        item.delivery_status === "acknowledged"
                          ? "green"
                          : item.delivery_status === "failed"
                            ? "red"
                            : "amber"
                      }
                    >
                      {item.delivery_status}
                    </Badge>
                    {item.capture_status !== "complete" && (
                      <Badge tone="amber">{item.capture_status}</Badge>
                    )}
                  </div>
                  <div className="mt-1 text-xs text-slate-500">
                    {item.message_count} messages · rev {item.revision} · Updated{" "}
                    {new Date(item.source_updated_at).toLocaleString()}
                    {item.vault_relative_path && (
                      <span className="ml-2 font-mono">{item.vault_relative_path}</span>
                    )}
                  </div>
                  {item.last_error && (
                    <div className="mt-1 text-xs text-rose-400">Error: {item.last_error}</div>
                  )}
                </div>
                <div className="flex flex-wrap gap-2">
                  {item.source_url && (
                    <a
                      href={item.source_url}
                      target="_blank"
                      rel="noreferrer"
                      className="nexus-btn-secondary text-xs"
                    >
                      Open Source
                    </a>
                  )}
                  {item.delivery_status === "failed" && (
                    <button className="nexus-btn text-xs" onClick={() => void handleRetry(item.id)}>
                      Retry
                    </button>
                  )}
                  <button
                    className="nexus-btn-secondary text-xs text-rose-400"
                    onClick={() => void handleDelete(item.id, item.title)}
                  >
                    Delete
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="nexus-card space-y-3">
        <h2 className="text-base font-semibold">Import Official Conversation Export (Fallback)</h2>
        <p className="text-xs text-slate-500">
          Supports ChatGPT <code>conversations.json</code>, Claude JSON exports, and normalized generic JSON exports (max 20 MB). Preview before queueing.
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="file"
            accept=".json,application/json"
            onChange={(e) => setImportFile(e.target.files?.[0] ?? null)}
            className="text-xs"
          />
          <select
            className="nexus-input w-auto py-1 text-xs"
            value={importPlatform}
            onChange={(e) => setImportPlatform(e.target.value)}
          >
            <option value="chatgpt">Hint: ChatGPT</option>
            <option value="claude">Hint: Claude</option>
            <option value="gemini">Hint: Gemini</option>
            <option value="copilot">Hint: Copilot</option>
          </select>
          <button
            className="nexus-btn-secondary text-xs"
            disabled={!importFile}
            onClick={() => void runImport(false)}
          >
            Preview
          </button>
          <button
            className="nexus-btn text-xs"
            disabled={!importFile}
            onClick={() => void runImport(true)}
          >
            Queue for Obsidian
          </button>
        </div>
        {importResult && (
          <div className="rounded-lg border border-slate-200 p-3 text-xs dark:border-slate-800">
            <div>
              Parsed: <strong>{importResult.total_parsed}</strong> conversation(s)
              {importResult.committed && (
                <span>
                  {" "}
                  · Queued: {importResult.queued} · Updated: {importResult.updated} · Unchanged:{" "}
                  {importResult.unchanged}
                </span>
              )}
            </div>
            <div className="mt-2 max-h-40 space-y-1 overflow-auto">
              {importResult.items.map((it) => (
                <div key={it.archive_id} className="flex justify-between gap-2">
                  <span className="truncate">
                    [{it.platform}] {it.title} ({it.message_count} msgs)
                  </span>
                  <span className="text-slate-500">
                    {it.already_archived ? "Already archived" : "New"}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
