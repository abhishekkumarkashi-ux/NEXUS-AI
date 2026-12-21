import { useEffect, useState } from "react";
import { api } from "../api";
import { Badge, EmptyState } from "../components/ui";
import type { MemoryDetail, MemoryItem } from "../types";

const CATEGORIES = ["all", "semantic", "episodic", "procedural", "project"];

export function MemoryPage({ vaultId }: { vaultId: string }) {
  const [category, setCategory] = useState("all");
  const [query, setQuery] = useState("");
  const [memories, setMemories] = useState<MemoryItem[]>([]);
  const [selected, setSelected] = useState<MemoryDetail | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const load = async () => {
    try {
      setError("");
      const list = await api.listMemories({ vaultId, category, query });
      setMemories(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  useEffect(() => {
    setSelected(null);
    void load();
  }, [vaultId]);

  useEffect(() => {
    void load();
  }, [category]);

  const inspect = async (id: string) => {
    try {
      setError("");
      setSelected(await api.getMemory(id));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const reinforce = async (id: string) => {
    try {
      setError("");
      await api.reinforceMemory(id);
      await load();
      if (selected?.id === id) await inspect(id);
      setNotice("Memory reinforced.");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const togglePin = async (mem: MemoryItem) => {
    try {
      setError("");
      await api.updateMemory(mem.id, { is_pinned: !mem.is_pinned });
      await load();
      if (selected?.id === mem.id) await inspect(mem.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const runSweep = async () => {
    try {
      setError("");
      const res = await api.sweepMemories(vaultId);
      setNotice(
        `Sweep evaluated ${res.memories_evaluated} memory item(s): ${res.review_due_flagged} flagged for review, ${res.protected_pinned} pinned protected.`
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Memory Explorer</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Inspect typed persistent memories, interpretable scores, and source provenance.
          </p>
        </div>
        <button className="nexus-btn-secondary" onClick={() => void runSweep()}>
          Run Decay & Review Sweep
        </button>
      </div>

      {error && <div className="rounded-lg bg-rose-500/10 p-2.5 text-sm text-rose-400">{error}</div>}
      {notice && <div className="rounded-lg bg-emerald-500/10 p-2.5 text-sm text-emerald-400">{notice}</div>}

      <div className="flex flex-wrap items-center gap-2">
        {CATEGORIES.map((cat) => (
          <button
            key={cat}
            onClick={() => setCategory(cat)}
            className={`rounded-full px-3 py-1 text-xs font-medium capitalize transition ${
              category === cat
                ? "bg-indigo-600 text-white"
                : "bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-300"
            }`}
          >
            {cat}
          </button>
        ))}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void load();
          }}
          className="ml-auto flex gap-2"
        >
          <input
            className="nexus-input w-56 py-1"
            placeholder="Search memories..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <button className="nexus-btn-secondary" type="submit">
            Search
          </button>
        </form>
      </div>

      <div className="grid gap-4 lg:grid-cols-[1fr_360px]">
        <div className="space-y-2">
          {memories.length === 0 ? (
            <EmptyState text="No memories match this filter. Extract memories from notes via the Agent Center or API." />
          ) : (
            memories.map((mem) => (
              <div
                key={mem.id}
                onClick={() => void inspect(mem.id)}
                className={`nexus-card cursor-pointer transition ${
                  selected?.id === mem.id ? "ring-2 ring-indigo-500" : "hover:border-indigo-400"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="font-medium">{mem.title}</div>
                    <p className="mt-1 line-clamp-2 text-xs text-slate-500 dark:text-slate-400">
                      {mem.content}
                    </p>
                  </div>
                  <div className="flex shrink-0 flex-col items-end gap-1">
                    <Badge tone="indigo">{mem.category}</Badge>
                    <Badge tone={mem.status === "conflicted" ? "red" : mem.status === "review_due" ? "amber" : "green"}>
                      {mem.status}
                    </Badge>
                  </div>
                </div>
                <div className="mt-2 flex items-center gap-3 text-xs text-slate-500">
                  <span>Score: {(mem.composite_score * 100).toFixed(0)}%</span>
                  <span>v{mem.version}</span>
                  <span>Accesses: {mem.access_count}</span>
                  {mem.is_pinned && <Badge tone="amber">Pinned</Badge>}
                </div>
              </div>
            ))
          )}
        </div>

        <div className="nexus-card h-fit space-y-4">
          <h2 className="text-base font-semibold">Memory Detail & Provenance</h2>
          {!selected ? (
            <EmptyState text="Select a memory to inspect scoring factors and provenance." />
          ) : (
            <>
              <div>
                <div className="font-semibold">{selected.title}</div>
                <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">{selected.content}</p>
              </div>
              <div className="flex gap-2">
                <button className="nexus-btn text-xs" onClick={() => void reinforce(selected.id)}>
                  Reinforce
                </button>
                <button className="nexus-btn-secondary text-xs" onClick={() => void togglePin(selected)}>
                  {selected.is_pinned ? "Unpin" : "Pin"}
                </button>
              </div>
              {selected.metadata_json?.score_breakdown && (
                <div className="space-y-1.5 border-t border-slate-200 pt-3 text-xs dark:border-slate-800">
                  <div className="font-semibold">Score Breakdown</div>
                  {Object.entries(selected.metadata_json.score_breakdown.factors).map(([k, v]) => (
                    <div key={k} className="flex justify-between">
                      <span className="capitalize text-slate-500">{k.replace("_", " ")}</span>
                      <span className="font-mono">{(v * 100).toFixed(0)}%</span>
                    </div>
                  ))}
                </div>
              )}
              <div className="space-y-1.5 border-t border-slate-200 pt-3 text-xs dark:border-slate-800">
                <div className="font-semibold">Provenance Sources ({selected.sources.length})</div>
                {selected.sources.length === 0 ? (
                  <div className="text-slate-500">Created manually without linked source note.</div>
                ) : (
                  selected.sources.map((src) => (
                    <div key={src.id} className="rounded bg-slate-100 p-2 dark:bg-slate-800">
                      <div className="text-slate-600 dark:text-slate-300">{src.excerpt}</div>
                    </div>
                  ))
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
