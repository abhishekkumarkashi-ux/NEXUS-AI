import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { Badge, EmptyState } from "../components/ui";
import type { EntityItem, RelationshipItem, SubgraphResponse } from "../types";

export function GraphPage({ vaultId }: { vaultId: string }) {
  const [graph, setGraph] = useState<SubgraphResponse | null>(null);
  const [selectedEdge, setSelectedEdge] = useState<RelationshipItem | null>(null);
  const [selectedNode, setSelectedNode] = useState<EntityItem | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const load = async (entityId?: string) => {
    try {
      setError("");
      setGraph(await api.getSubgraph(vaultId, entityId));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  useEffect(() => {
    setSelectedNode(null);
    setSelectedEdge(null);
    setNotice("");
    void load();
  }, [vaultId]);

  const extractVault = async () => {
    try {
      setError("");
      const res = await api.extractGraphVault(vaultId);
      setNotice(
        `Extracted ${res.notes_processed} note(s): +${res.entities_created} entities, +${res.relationships_created} relationships.`
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const updateEdge = async (edge: RelationshipItem, status: "verified" | "rejected") => {
    try {
      setError("");
      await api.updateRelationship(edge.id, status);
      setSelectedEdge(null);
      await load(selectedNode?.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const positions = useMemo(() => {
    const map = new Map<string, { x: number; y: number }>();
    const nodes = graph?.nodes ?? [];
    const cx = 360;
    const cy = 220;
    const r = 165;
    nodes.forEach((n, idx) => {
      const angle = (2 * Math.PI * idx) / Math.max(nodes.length, 1);
      map.set(n.id, {
        x: cx + r * Math.cos(angle),
        y: cy + r * Math.sin(angle),
      });
    });
    return map;
  }, [graph]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Knowledge Graph</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Interactive entity graph with evidence-backed relationship inspection.
          </p>
        </div>
        <div className="flex gap-2">
          {selectedNode && (
            <button
              className="nexus-btn-secondary"
              onClick={() => {
                setSelectedNode(null);
                void load();
              }}
            >
              Reset View
            </button>
          )}
          <button className="nexus-btn" onClick={() => void extractVault()}>
            Extract Vault Graph
          </button>
        </div>
      </div>

      {error && <div className="rounded-lg bg-rose-500/10 p-2.5 text-sm text-rose-400">{error}</div>}
      {notice && <div className="rounded-lg bg-emerald-500/10 p-2.5 text-sm text-emerald-400">{notice}</div>}

      <div className="grid gap-4 lg:grid-cols-[1fr_340px]">
        <div className="nexus-card overflow-hidden">
          {!graph || graph.nodes.length === 0 ? (
            <EmptyState text="No graph entities yet. Ingest notes and click 'Extract Vault Graph'." />
          ) : (
            <svg viewBox="0 0 720 440" className="h-[440px] w-full">
              {graph.edges.map((edge) => {
                const a = positions.get(edge.source_entity_id);
                const b = positions.get(edge.target_entity_id);
                if (!a || !b) return null;
                const active = selectedEdge?.id === edge.id;
                return (
                  <line
                    key={edge.id}
                    x1={a.x}
                    y1={a.y}
                    x2={b.x}
                    y2={b.y}
                    stroke={active ? "#6366f1" : edge.status === "suggested" ? "#f59e0b" : "#64748b"}
                    strokeWidth={active ? 3 : 1.5}
                    strokeDasharray={edge.status === "suggested" ? "4 3" : undefined}
                    className="cursor-pointer opacity-75 hover:opacity-100"
                    onClick={() => {
                      setSelectedEdge(edge);
                      setSelectedNode(null);
                    }}
                  />
                );
              })}
              {graph.nodes.map((node) => {
                const pos = positions.get(node.id);
                if (!pos) return null;
                const active = selectedNode?.id === node.id;
                return (
                  <g
                    key={node.id}
                    className="cursor-pointer"
                    onClick={() => {
                      setSelectedNode(node);
                      setSelectedEdge(null);
                      void load(node.id);
                    }}
                  >
                    <circle
                      cx={pos.x}
                      cy={pos.y}
                      r={active ? 18 : 13}
                      fill={node.entity_type === "technology" ? "#6366f1" : node.entity_type === "topic" ? "#10b981" : "#3b82f6"}
                      className="opacity-90"
                    />
                    <text
                      x={pos.x}
                      y={pos.y + 26}
                      textAnchor="middle"
                      fontSize="11"
                      className="fill-slate-700 dark:fill-slate-200"
                    >
                      {node.name.slice(0, 18)}
                    </text>
                  </g>
                );
              })}
            </svg>
          )}
        </div>

        <div className="nexus-card h-fit space-y-3">
          <h2 className="text-base font-semibold">Inspector</h2>
          {selectedEdge ? (
            <div className="space-y-3 text-sm">
              <div className="flex items-center justify-between">
                <Badge tone="indigo">{selectedEdge.relation_type}</Badge>
                <Badge tone={selectedEdge.status === "verified" ? "green" : "amber"}>
                  {selectedEdge.status} ({(selectedEdge.confidence * 100).toFixed(0)}%)
                </Badge>
              </div>
              <div className="rounded bg-slate-100 p-2.5 text-xs dark:bg-slate-800">
                {selectedEdge.evidence_excerpt || "No excerpt stored."}
              </div>
              <div className="flex gap-2">
                <button className="nexus-btn text-xs" onClick={() => void updateEdge(selectedEdge, "verified")}>
                  Verify
                </button>
                <button
                  className="nexus-btn-secondary text-xs"
                  onClick={() => void updateEdge(selectedEdge, "rejected")}
                >
                  Reject
                </button>
              </div>
            </div>
          ) : selectedNode ? (
            <div className="space-y-2 text-sm">
              <div className="font-semibold">{selectedNode.name}</div>
              <Badge tone="indigo">{selectedNode.entity_type}</Badge>
              <div className="text-xs text-slate-500">Mentions: {selectedNode.mention_count}</div>
              {selectedNode.description && <p className="text-xs text-slate-400">{selectedNode.description}</p>}
            </div>
          ) : (
            <div className="text-xs text-slate-500">
              Showing {graph?.node_count ?? 0} nodes and {graph?.edge_count ?? 0} relationships.
              Click any node to focus its ego-graph, or any edge (dashed = suggested) to inspect evidence.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
