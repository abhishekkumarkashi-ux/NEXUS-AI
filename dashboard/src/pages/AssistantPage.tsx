import { useEffect, useState } from "react";
import { api } from "../api";
import { Badge, EmptyState } from "../components/ui";
import type { Conversation, MessageItem } from "../types";

export function AssistantPage({ vaultId }: { vaultId: string }) {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string>("");
  const [messages, setMessages] = useState<MessageItem[]>([]);
  const [question, setQuestion] = useState("");
  const [mode, setMode] = useState<"hybrid" | "vector" | "keyword">("hybrid");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const loadConversations = async () => {
    const list = await api.listConversations(vaultId);
    setConversations(list);
    setActiveId(list.length > 0 ? list[0].id : "");
    if (list.length === 0) setMessages([]);
  };

  useEffect(() => {
    setActiveId("");
    setMessages([]);
    void loadConversations();
  }, [vaultId]);

  useEffect(() => {
    if (!activeId) {
      setMessages([]);
      return;
    }
    void api.listMessages(activeId).then(setMessages);
  }, [activeId]);

  const startConversation = async () => {
    const conv = await api.createConversation(vaultId, `Chat ${conversations.length + 1}`);
    setConversations([conv, ...conversations]);
    setActiveId(conv.id);
    setMessages([]);
  };

  const handleAsk = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!question.trim()) return;
    setLoading(true);
    setError("");
    try {
      let convId = activeId;
      if (!convId) {
        const conv = await api.createConversation(vaultId, question.slice(0, 48));
        setConversations([conv, ...conversations]);
        setActiveId(conv.id);
        convId = conv.id;
      }
      await api.ask(convId, question.trim(), mode);
      setQuestion("");
      const updated = await api.listMessages(convId);
      setMessages(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="grid h-[calc(100vh-5rem)] gap-4 lg:grid-cols-[260px_1fr]">
      <div className="nexus-card flex flex-col gap-3 overflow-y-auto">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold">Conversations</h2>
          <button className="nexus-btn-secondary text-xs" onClick={() => void startConversation()}>
            + New
          </button>
        </div>
        {conversations.length === 0 ? (
          <EmptyState text="Start a conversation to ask grounded questions." />
        ) : (
          conversations.map((c) => (
            <button
              key={c.id}
              onClick={() => setActiveId(c.id)}
              className={`rounded-lg px-3 py-2 text-left text-sm transition ${
                activeId === c.id
                  ? "bg-indigo-600 text-white"
                  : "hover:bg-slate-100 dark:hover:bg-slate-800"
              }`}
            >
              <div className="truncate font-medium">{c.title}</div>
            </button>
          ))
        )}
      </div>

      <div className="nexus-card flex flex-col overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-200 pb-3 dark:border-slate-800">
          <h1 className="text-lg font-semibold">AI Assistant (Evidence-Backed RAG)</h1>
          <select
            className="nexus-input w-auto py-1"
            value={mode}
            onChange={(e) => setMode(e.target.value as "hybrid" | "vector" | "keyword")}
          >
            <option value="hybrid">Hybrid (RRF)</option>
            <option value="vector">Vector Only</option>
            <option value="keyword">BM25 Keyword</option>
          </select>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto py-4">
          {messages.length === 0 ? (
            <EmptyState text="Ask a question about your synced Obsidian notes. Every answer cites real notes or clearly states when evidence is insufficient." />
          ) : (
            messages.map((m) => (
              <div
                key={m.id}
                className={`rounded-xl p-3 text-sm ${
                  m.role === "user"
                    ? "ml-auto max-w-[80%] bg-indigo-600 text-white"
                    : "mr-auto max-w-[90%] border border-slate-200 bg-slate-50 dark:border-slate-800 dark:bg-slate-950"
                }`}
              >
                <div className="whitespace-pre-wrap">{m.content}</div>
                {m.citations_json && m.citations_json.length > 0 && (
                  <div className="mt-3 space-y-1.5 border-t border-slate-200 pt-2 dark:border-slate-800">
                    <div className="text-xs font-semibold text-slate-500">Verified Citations</div>
                    {m.citations_json.map((cit) => (
                      <div
                        key={cit.chunk_id}
                        className="rounded border border-slate-200 p-2 text-xs dark:border-slate-800"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-medium">
                            [{cit.label}] {cit.relative_path}
                          </span>
                          <Badge tone="indigo">{(cit.score * 100).toFixed(0)}%</Badge>
                        </div>
                        <div className="mt-1 text-slate-500 dark:text-slate-400">{cit.excerpt}</div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))
          )}
        </div>

        {error && <div className="mb-2 rounded-lg bg-rose-500/10 p-2 text-xs text-rose-400">{error}</div>}

        <form onSubmit={handleAsk} className="flex gap-2 border-t border-slate-200 pt-3 dark:border-slate-800">
          <input
            className="nexus-input"
            placeholder="Ask a question grounded in your vault..."
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            disabled={loading}
          />
          <button type="submit" className="nexus-btn" disabled={loading}>
            {loading ? "Thinking..." : "Ask"}
          </button>
        </form>
      </div>
    </div>
  );
}
