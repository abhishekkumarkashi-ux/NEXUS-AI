import { useEffect, useState } from "react";
import { api } from "../api";
import { Badge, EmptyState, StatCard } from "../components/ui";
import type {
  Consolidation,
  Contradiction,
  CrossProjectMatch,
  HealthReport,
  KnowledgeGap,
  Recommendation,
} from "../types";

export function HealthPage({ vaultId }: { vaultId: string }) {
  const [report, setReport] = useState<HealthReport | null>(null);
  const [gaps, setGaps] = useState<KnowledgeGap[]>([]);
  const [contradictions, setContradictions] = useState<Contradiction[]>([]);
  const [consolidations, setConsolidations] = useState<Consolidation[]>([]);
  const [crossProject, setCrossProject] = useState<CrossProjectMatch[]>([]);
  const [recs, setRecs] = useState<Recommendation[]>([]);
  const [error, setError] = useState("");

  const load = async () => {
    try {
      setError("");
      const [h, g, c, cons, cp, rc] = await Promise.all([
        api.healthReport(vaultId),
        api.gaps(vaultId),
        api.contradictions(vaultId),
        api.consolidations(vaultId),
        api.crossProject(vaultId),
        api.recommendations(vaultId),
      ]);
      setReport(h);
      setGaps(g);
      setContradictions(c);
      setConsolidations(cons);
      setCrossProject(cp);
      setRecs(rc);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  useEffect(() => {
    void load();
  }, [vaultId]);

  const resolve = async (reviewId: string, resolution: "keep_a" | "keep_b" | "keep_both") => {
    try {
      setError("");
      await api.resolveContradiction(reviewId, resolution);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const dismissRec = async (recId: string) => {
    try {
      setError("");
      await api.dismissRecommendation(vaultId, recId);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-semibold">Knowledge Health</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Detect contradictions, gaps, overlapping notes, and cross-project reuse.
          </p>
        </div>
        <button className="nexus-btn-secondary" onClick={() => void load()}>
          Re-scan
        </button>
      </div>

      {error && <div className="rounded-lg bg-rose-500/10 p-3 text-sm text-rose-400">{error}</div>}

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatCard label="Health Score" value={report ? `${report.health_score}/100` : "—"} />
        <StatCard label="Contradictions" value={contradictions.length} />
        <StatCard label="Knowledge Gaps" value={gaps.length} />
        <StatCard label="Consolidations" value={consolidations.length} />
      </div>

      <div className="nexus-card space-y-3">
        <h2 className="text-base font-semibold">Contradictions ({contradictions.length})</h2>
        {contradictions.length === 0 ? (
          <EmptyState text="No contradictory memories detected." />
        ) : (
          contradictions.map((c) => (
            <div key={`${c.memory_a_id}-${c.memory_b_id}`} className="rounded-lg border border-rose-500/30 p-3 text-sm">
              <div className="font-medium">{c.memory_a_title} vs {c.memory_b_title}</div>
              <p className="mt-1 text-xs text-slate-400">{c.explanation}</p>
              <div className="mt-2 grid gap-2 md:grid-cols-2">
                <div className="rounded bg-slate-100 p-2 text-xs dark:bg-slate-800">{c.evidence_a}</div>
                <div className="rounded bg-slate-100 p-2 text-xs dark:bg-slate-800">{c.evidence_b}</div>
              </div>
              {c.review_id && (
                <div className="mt-2 flex gap-2">
                  <button className="nexus-btn text-xs" onClick={() => void resolve(c.review_id!, "keep_a")}>Keep First</button>
                  <button className="nexus-btn text-xs" onClick={() => void resolve(c.review_id!, "keep_b")}>Keep Second</button>
                  <button className="nexus-btn-secondary text-xs" onClick={() => void resolve(c.review_id!, "keep_both")}>Keep Both</button>
                </div>
              )}
            </div>
          ))
        )}
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="nexus-card space-y-3">
          <h2 className="text-base font-semibold">Knowledge Gaps ({gaps.length})</h2>
          {gaps.length === 0 ? (
            <EmptyState text="No knowledge gaps flagged." />
          ) : (
            gaps.map((g) => (
              <div key={g.gap_id} className="rounded-lg border border-slate-200 p-3 text-sm dark:border-slate-800">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium">{g.topic}</span>
                  <Badge tone="amber">{g.gap_type}</Badge>
                </div>
                <p className="mt-1 text-xs text-slate-500">{g.explanation}</p>
              </div>
            ))
          )}
        </div>

        <div className="nexus-card space-y-3">
          <h2 className="text-base font-semibold">Consolidation Proposals ({consolidations.length})</h2>
          {consolidations.length === 0 ? (
            <EmptyState text="No overlapping notes or memories detected." />
          ) : (
            consolidations.map((cons) => (
              <div key={cons.proposal_id} className="rounded-lg border border-slate-200 p-3 text-sm dark:border-slate-800">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium">{cons.titles.join(" + ")}</span>
                  <Badge tone="indigo">{(cons.similarity * 100).toFixed(0)}%</Badge>
                </div>
                <p className="mt-1 text-xs text-slate-500">{cons.explanation}</p>
              </div>
            ))
          )}
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="nexus-card space-y-3">
          <h2 className="text-base font-semibold">Cross-Project Reuse ({crossProject.length})</h2>
          {crossProject.length === 0 ? (
            <EmptyState text="Add two or more projects with overlapping goals to discover reuse." />
          ) : (
            crossProject.map((item, idx) => (
              <div key={idx} className="rounded-lg border border-slate-200 p-3 text-sm dark:border-slate-800">
                <div className="font-medium">{item.title}</div>
                <div className="text-xs text-indigo-400">{item.source_project_name} → {item.target_project_name}</div>
                <p className="mt-1 text-xs text-slate-500">{item.explanation}</p>
              </div>
            ))
          )}
        </div>

        <div className="nexus-card space-y-3">
          <h2 className="text-base font-semibold">Proactive Recommendations ({recs.length})</h2>
          {recs.length === 0 ? (
            <EmptyState text="All caught up!" />
          ) : (
            recs.map((rec) => (
              <div key={rec.rec_id} className="flex items-start justify-between gap-2 rounded-lg border border-slate-200 p-3 text-sm dark:border-slate-800">
                <div>
                  <div className="font-medium">{rec.title}</div>
                  <p className="mt-1 text-xs text-slate-500">{rec.explanation}</p>
                </div>
                <button className="nexus-btn-secondary text-xs" onClick={() => void dismissRec(rec.rec_id)}>
                  Dismiss
                </button>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
