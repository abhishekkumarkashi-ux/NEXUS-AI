import { describe, expect, it } from "vitest";
import { NexusApiClient } from "../src/apiClient";
import { extractMarkdownMetadata, isPathExcluded, sha256Hex } from "../src/markdown";
import { SyncQueue } from "../src/syncQueue";
import { DEFAULT_SETTINGS } from "../src/types";

describe("Obsidian markdown metadata extraction", () => {
  it("preserves YAML frontmatter, extracts tags and wikilinks, ignores code blocks", () => {
    const content = [
      "---",
      "title: Graph Note",
      "tags: [graph, memory]",
      "status: active",
      "---",
      "# Graph Note",
      "See [[Adaptive Memory]] and [[Hybrid RAG|RAG System]]. #pkms/core",
      "```ts",
      "// #ignored [[IgnoredLink]]",
      "```",
    ].join("\n");

    const meta = extractMarkdownMetadata(content);
    expect(meta.frontmatter.title).toBe("Graph Note");
    expect(meta.frontmatter.status).toBe("active");
    expect(meta.wikilinks).toEqual(["Adaptive Memory", "Hybrid RAG"]);
    expect(meta.tags).toEqual(["graph", "memory", "pkms/core"]);
  });

  it("computes deterministic SHA-256 content hash", async () => {
    const h1 = await sha256Hex("hello nexus");
    const h2 = await sha256Hex("hello nexus");
    const h3 = await sha256Hex("hello world");
    expect(h1).toHaveLength(64);
    expect(h1).toBe(h2);
    expect(h1).not.toBe(h3);
  });

  it("excludes configured vault system folders", () => {
    expect(isPathExcluded(".obsidian/plugins/nexus-ai/data.json", [".obsidian", ".trash"])).toBe(true);
    expect(isPathExcluded(".trash/old.md", [".obsidian", ".trash"])).toBe(true);
    expect(isPathExcluded("Notes/architecture.md", [".obsidian", ".trash"])).toBe(false);
  });
});

describe("Offline SyncQueue", () => {
  it("collapses duplicate create/modify events for same path and preserves rename/delete", () => {
    const q = new SyncQueue();
    q.enqueue({ event_id: "1", event_type: "modify", relative_path: "a.md", content: "v1" });
    q.enqueue({ event_id: "2", event_type: "modify", relative_path: "a.md", content: "v2" });
    q.enqueue({
      event_id: "3",
      event_type: "rename",
      old_relative_path: "a.md",
      relative_path: "b.md",
    });
    q.enqueue({ event_id: "4", event_type: "delete", relative_path: "b.md" });

    expect(q.size).toBe(3);
    expect(q.getAll()[0].event.content).toBe("v2");
    expect(q.getAll()[1].event.event_type).toBe("rename");
    expect(q.getAll()[2].event.event_type).toBe("delete");
  });

  it("does not collapse create/modify across an intervening delete", () => {
    const q = new SyncQueue();
    q.enqueue({ event_id: "1", event_type: "modify", relative_path: "a.md", content: "old" });
    q.enqueue({ event_id: "2", event_type: "delete", relative_path: "a.md" });
    q.enqueue({ event_id: "3", event_type: "create", relative_path: "a.md", content: "new" });
    expect(q.size).toBe(3);
    expect(q.getAll().map((i) => i.event.event_type)).toEqual(["modify", "delete", "create"]);
    expect(q.getAll()[2].event.content).toBe("new");
  });

  it("drops events after max failed retry attempts", () => {
    const q = new SyncQueue();
    q.enqueue({ event_id: "e1", event_type: "modify", relative_path: "x.md", content: "x" });
    for (let i = 0; i < 2; i++) {
      expect(q.markFailed(new Set(["e1"]), "offline", 3)).toHaveLength(0);
    }
    const dropped = q.markFailed(new Set(["e1"]), "offline", 3);
    expect(dropped).toHaveLength(1);
    expect(q.size).toBe(0);
  });
});

describe("NexusApiClient", () => {
  it("sends bearer token and parses sync batch response", async () => {
    const captured: { url: string; auth?: string } = { url: "" };
    const api = new NexusApiClient(
      () => ({
        ...DEFAULT_SETTINGS,
        backendUrl: "http://127.0.0.1:8000/",
        vaultId: "vault-123",
        authToken: "jwt-token-xyz",
      }),
      async (req) => {
        captured.url = req.url;
        captured.auth = req.headers.Authorization;
        return {
          status: 200,
          text: JSON.stringify({ processed: 1, skipped: 0, errors: 0, results: [] }),
        };
      }
    );

    const res = await api.sendSyncBatch([
      { event_id: "e1", event_type: "create", relative_path: "note.md", content: "hi" },
    ]);
    expect(captured.url).toBe("http://127.0.0.1:8000/api/v1/vaults/vault-123/sync/batch");
    expect(captured.auth).toBe("Bearer jwt-token-xyz");
    expect(res.processed).toBe(1);
  });

  it("reuses active conversation ID per vault across follow-up askVault calls", async () => {
    const paths: string[] = [];
    const api = new NexusApiClient(
      () => ({
        ...DEFAULT_SETTINGS,
        backendUrl: "http://127.0.0.1:8000",
        vaultId: "vault-abc",
        authToken: "tok",
      }),
      async (req) => {
        paths.push(req.url);
        if (req.url.endsWith("/chat/conversations")) {
          return { status: 201, text: JSON.stringify({ id: "conv-1" }) };
        }
        return {
          status: 200,
          text: JSON.stringify({ answer: "ok", sufficient_evidence: true, citations: [] }),
        };
      }
    );

    await api.askVault("First question");
    await api.askVault("Follow up");
    const createCalls = paths.filter((p) => p.endsWith("/chat/conversations"));
    const askCalls = paths.filter((p) => p.endsWith("/chat/conversations/conv-1/ask"));
    expect(createCalls).toHaveLength(1);
    expect(askCalls).toHaveLength(2);
  });

  it("verifies backend app identity in checkHealth", async () => {
    const wrongAppClient = new NexusApiClient(
      () => ({ ...DEFAULT_SETTINGS, backendUrl: "http://127.0.0.1:8000" }),
      async () => ({ status: 200, text: JSON.stringify({ status: "ok", app: "AgentVCS" }) })
    );
    expect(await wrongAppClient.checkHealth()).toBe(false);

    const nexusClient = new NexusApiClient(
      () => ({ ...DEFAULT_SETTINGS, backendUrl: "http://127.0.0.1:8001" }),
      async () => ({ status: 200, text: JSON.stringify({ status: "ok", app: "NEXUS AI" }) })
    );
    expect(await nexusClient.checkHealth()).toBe(true);
  });
});
