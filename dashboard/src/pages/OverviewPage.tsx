import { useEffect, useState } from "react";
import { api } from "../api";
import { Badge, EmptyState, StatCard } from "../components/ui";
import type { AgentRun, HealthReport, Recommendation } from "../types";

export function OverviewPage({ vaultId }: { vaultId: string }) {
  const [report, setReport] = useState<HealthReport | null>(null);
  const [runs, setRuns] = useState<AgentRun[]>([]);
  const [recs, setRecs] = useState<Recommendation[]>([]);
  const [error, setError] = useState("");
  const [noteTitle, setNoteTitle] = useState("");
  const [noteContent, setNoteContent] = useState("");
  const [statusMsg, setStatusMsg] = useState("");

  const load = async () => {
    try {
      setError("");
      const [h, r, rc] = await Promise.all([
        api.healthReport(vaultId),
        api.listAgentRuns(vaultId),
        api.recommendations(vaultId),
      ]);
      setReport(h);
      setRuns(r.slice(0, 6));
      setRecs(rc.slice(0, 5));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  useEffect(() => {
    void load();
  }, [vaultId]);

  const handleQuickIngest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!noteTitle.trim() || !noteContent.trim()) return;
    try {
      const slug = noteTitle.trim().replace(/[\\/:*?"<>|]+/g, "-");
      const res = await api.ingestText(vaultId, `Notes/${slug}.md`, noteTitle.trim(), noteContent);
      setStatusMsg(`Indexed note (${res.status}).`);
      setNoteTitle("");
      setNoteContent("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-semibold">Overview</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Live status of your Adaptive Personal Knowledge OS.
          </p>
        </div>
        <button className="nexus-btn-secondary" onClick={() => void load()}>
          Refresh
        </button>
      </div>

      {error && <div className="rounded-lg bg-rose-500/10 p-3 text-sm text-rose-400">{error}</div>}
      {statusMsg && <div className="rounded-lg bg-emerald-500/10 p-3 text-sm text-emerald-400">{statusMsg}</div>}

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatCard label="Health Score" value={report ? `${report.health_score}/100` : "—"} sub="Vault knowledge integrity" />
        <StatCard label="Active Notes" value={report?.active_notes ?? "—"} sub="Source of truth" />
        <StatCard label="Memories" value={report?.total_memories ?? "—"} sub="Active & reviewable" />
        <StatCard label="Open Gaps" value={report?.gaps_count ?? "—"} sub={`${report?.contradictions_count ?? 0} conflict(s)`} />
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="nexus-card space-y-3">
          <h2 className="text-base font-semibold">Quick Note Ingest</h2>
          <form onSubmit={handleQuickIngest} className="space-y-3">
            <input
              className="nexus-input"
              placeholder="Note title (e.g. Hybrid RAG Notes)"
              value={noteTitle}
              onChange={(e) => setNoteTitle(e.target.value)}
            />
            <textarea
              className="nexus-input min-h-[110px]"
              placeholder="Paste Markdown content to store, chunk, and embed..."
              value={noteContent}
              onChange={(e) => setNoteContent(e.target.value)}
            />
            <button type="submit" className="nexus-btn">
              Ingest & Index Note
            </button>
          </form>
        </div>

        <div className="nexus-card space-y-3">
          <h2 className="text-base font-semibold">Pending Suggestions</h2>
          {recs.length === 0 ? (
            <EmptyState text="No proactive suggestions right now." />
          ) : (
            <div className="space-y-2">
              {recs.map((rec) => (
                <div key={rec.rec_id} className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-medium">{rec.title}</span>
                    <Badge tone={rec.priority === "high" ? "red" : rec.priority === "medium" ? "amber" : "slate"}>
                      {rec.priority}
                    </Badge>
                  </div>
                  <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{rec.explanation}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="nexus-card space-y-3">
        <h2 className="text-base font-semibold">Recent Agent Activity</h2>
        {runs.length === 0 ? (
          <EmptyState text="No agent runs executed yet. Launch one from the Agent Center." />
        ) : (
          <div className="divide-y divide-slate-200 dark:divide-slate-800">
            {runs.map((run) => (
              <div key={run.id} className="flex items-center justify-between py-2.5 text-sm">
                <div>
                  <span className="font-medium">{run.agent_name}</span>
                  <span className="ml-2 text-xs text-slate-500">{new Date(run.created_at).toLocaleString()}</span>
                </div>
                <Badge tone={run.status === "completed" ? "green" : run.status === "failed" ? "red" : "amber"}>
                  {run.status}
                </Badge>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
