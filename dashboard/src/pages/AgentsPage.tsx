import { useEffect, useState } from "react";
import { api } from "../api";
import { Badge, EmptyState } from "../components/ui";
import type { AgentAction, AgentDescriptor, AgentRun } from "../types";

export function AgentsPage({ vaultId }: { vaultId: string }) {
  const [agents, setAgents] = useState<AgentDescriptor[]>([]);
  const [runs, setRuns] = useState<AgentRun[]>([]);
  const [approvals, setApprovals] = useState<AgentAction[]>([]);
  const [researchQuery, setResearchQuery] = useState("");
  const [running, setRunning] = useState("");
  const [error, setError] = useState("");

  const load = async () => {
    try {
      const [a, r, ap] = await Promise.all([
        api.listAgents(),
        api.listAgentRuns(vaultId),
        api.pendingApprovals(vaultId),
      ]);
      setAgents(a);
      setRuns(r);
      setApprovals(ap);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  useEffect(() => {
    void load();
  }, [vaultId]);

  const triggerAgent = async (name: string) => {
    setRunning(name);
    setError("");
    try {
      const input = name === "research" ? { query: researchQuery.trim() || "architecture" } : {};
      await api.runAgent(vaultId, name, input);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setRunning("");
    }
  };

  const decide = async (actionId: string, decision: "approved" | "rejected") => {
    setError("");
    try {
      await api.decideApproval(actionId, decision);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const cancel = async (runId: string) => {
    setError("");
    try {
      await api.cancelRun(runId);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Agent Center</h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Execute controlled multi-agent workflows and approve or reject proposed changes.
        </p>
      </div>

      {error && <div className="rounded-lg bg-rose-500/10 p-3 text-sm text-rose-400">{error}</div>}

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {agents.map((ag) => (
          <div key={ag.name} className="nexus-card flex flex-col justify-between gap-3">
            <div>
              <div className="flex items-center justify-between gap-2">
                <h3 className="font-semibold">{ag.title}</h3>
                <Badge tone={ag.can_propose_actions ? "amber" : "green"}>
                  {ag.can_propose_actions ? "Approval-gated" : "Read-only"}
                </Badge>
              </div>
              <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{ag.description}</p>
              <div className="mt-2 flex flex-wrap gap-1">
                {ag.permissions.map((p) => (
                  <Badge key={p} tone="slate">{p}</Badge>
                ))}
              </div>
            </div>
            <div className="space-y-2">
              {ag.name === "research" && (
                <input
                  className="nexus-input py-1.5 text-xs"
                  placeholder="Research query..."
                  value={researchQuery}
                  onChange={(e) => setResearchQuery(e.target.value)}
                />
              )}
              <button
                className="nexus-btn w-full"
                disabled={running !== ""}
                onClick={() => void triggerAgent(ag.name)}
              >
                {running === ag.name ? "Running..." : `Run ${ag.title}`}
              </button>
            </div>
          </div>
        ))}
      </div>

      <div className="nexus-card space-y-3">
        <h2 className="text-base font-semibold">Approval Queue ({approvals.length})</h2>
        {approvals.length === 0 ? (
          <EmptyState text="No proposed agent actions awaiting approval." />
        ) : (
          <div className="space-y-2">
            {approvals.map((act) => (
              <div key={act.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 p-3 dark:border-slate-800">
                <div>
                  <div className="flex items-center gap-2">
                    <Badge tone="amber">{act.action_type}</Badge>
                    {act.target_path && <span className="font-mono text-xs text-slate-400">{act.target_path}</span>}
                  </div>
                  <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{act.description}</p>
                </div>
                <div className="flex gap-2">
                  <button className="nexus-btn text-xs" onClick={() => void decide(act.id, "approved")}>
                    Approve
                  </button>
                  <button className="nexus-btn-secondary text-xs" onClick={() => void decide(act.id, "rejected")}>
                    Reject
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="nexus-card space-y-3">
        <h2 className="text-base font-semibold">Execution History ({runs.length})</h2>
        {runs.length === 0 ? (
          <EmptyState text="No agent runs recorded yet." />
        ) : (
          <div className="space-y-2">
            {runs.slice(0, 15).map((run) => (
              <div key={run.id} className="rounded-lg border border-slate-200 p-3 text-sm dark:border-slate-800">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="font-medium">{run.agent_name}</span>
                    <Badge tone={run.status === "completed" ? "green" : run.status === "failed" ? "red" : "amber"}>
                      {run.status}
                    </Badge>
                    <span className="text-xs text-slate-500">{new Date(run.created_at).toLocaleString()}</span>
                  </div>
                  {run.status === "awaiting_approval" && (
                    <button className="nexus-btn-secondary text-xs" onClick={() => void cancel(run.id)}>
                      Cancel
                    </button>
                  )}
                </div>
                {run.error_message && (
                  <div className="mt-1 text-xs text-rose-400">{run.error_message}</div>
                )}
                <pre className="mt-2 max-h-28 overflow-auto rounded bg-slate-100 p-2 text-xs dark:bg-slate-950">
                  {JSON.stringify(run.output_json, null, 2)}
                </pre>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
