import { checkBackendHealth } from "../src/apiClient";
import { describe, expect, it, vi } from "vitest";
import { ChatGPTAdapter } from "../src/adapters/chatgpt";
import { ClaudeAdapter } from "../src/adapters/claude";
import { CopilotAdapter } from "../src/adapters/copilot";
import { GeminiAdapter } from "../src/adapters/gemini";
import { AdapterRegistry } from "../src/adapters/registry";
import { CaptureEngine } from "../src/captureEngine";
import { deriveStableArchiveId, normalizeConversation } from "../src/normalizer";
import { DEFAULT_EXTENSION_SETTINGS, type NormalizedConversation } from "../src/types";

/** Minimal deterministic DOM mock for adapter unit testing without external browser deps. */
function makeFakeDoc(title: string, elements: FakeEl[], extras: Record<string, FakeEl | null> = {}): Document {
  return {
    title,
    body: { childNodes: [] },
    querySelectorAll: (selector: string) =>
      elements.filter((el) => matchesSelectorGroup(el, selector)),
    querySelector: (selector: string) => {
      if (selector in extras) return extras[selector];
      return elements.find((el) => matchesSelectorGroup(el, selector)) ?? null;
    },
  } as unknown as Document;
}

interface FakeEl {
  nodeType: number;
  tagName: string;
  attrs: Record<string, string>;
  textContent: string;
  childNodes: FakeEl[];
  getAttribute: (name: string) => string | null;
  hasAttribute: (name: string) => boolean;
  querySelector: (sel: string) => FakeEl | null;
  contains: (other: unknown) => boolean;
}

function el(
  tagName: string,
  attrs: Record<string, string>,
  textContent = "",
  children: FakeEl[] = []
): FakeEl {
  const obj: FakeEl = {
    nodeType: 1,
    tagName: tagName.toUpperCase(),
    attrs,
    textContent,
    childNodes:
      children.length > 0
        ? children
        : textContent
          ? [
              {
                nodeType: 3,
                tagName: "#TEXT",
                attrs: {},
                textContent,
                childNodes: [],
                getAttribute: () => null,
                hasAttribute: () => false,
                querySelector: () => null,
                contains: () => false,
              },
            ]
          : [],
    getAttribute: (name: string) => attrs[name] ?? null,
    hasAttribute: (name: string) => name in attrs,
    querySelector: (sel: string) => {
      for (const child of obj.childNodes) {
        if (child.nodeType === 1 && matchesSelectorGroup(child, sel)) return child;
        const deep = child.querySelector(sel);
        if (deep) return deep;
      }
      return null;
    },
    contains: (other: unknown) => obj.childNodes.includes(other as FakeEl),
  };
  return obj;
}

function matchesSelectorGroup(node: FakeEl, selector: string): boolean {
  return selector.split(",").some((part) => matchesSingle(node, part.trim()));
}

function matchesSingle(node: FakeEl, sel: string): boolean {
  if (!sel) return false;
  if (sel.startsWith("[")) {
    const m = sel.match(/^\[([a-zA-Z0-9_-]+)(?:=['"]([^'"]+)['"])?\]$/);
    if (!m) return false;
    return m[2] !== undefined ? node.attrs[m[1]] === m[2] : m[1] in node.attrs;
  }
  if (sel.startsWith(".")) {
    return (node.attrs.class ?? "").split(/\s+/).includes(sel.slice(1));
  }
  if (sel === "code") return node.tagName === "CODE";
  if (sel === "pre") return node.tagName === "PRE";
  if (sel === "user-query") return node.tagName === "USER-QUERY";
  if (sel === "model-response") return node.tagName === "MODEL-RESPONSE";
  if (sel.startsWith("article[data-testid^=")) return node.tagName === "ARTICLE";
  return false;
}

describe("All 4 platform adapters (deterministic DOM fixtures)", () => {
  it("ChatGPT extracts roles, code language, conversation ID, and detects streaming", () => {
    const adapter = new ChatGPTAdapter();
    expect(adapter.matchesUrl("https://chatgpt.com/c/conv123456")).toBe(true);
    expect(adapter.matchesUrl("https://claude.ai/chat/123")).toBe(false);

    const code = el("code", { class: "language-python" }, "print('hi')");
    const pre = el("pre", {}, "", [code]);
    const doc = makeFakeDoc("Python Help - ChatGPT", [
      el("div", { "data-message-author-role": "user", "data-message-id": "u1" }, "Say hi"),
      el("div", { "data-message-author-role": "assistant", "data-message-id": "a1" }, "", [
        el("p", {}, "Here is code:"),
        pre,
      ]),
    ]);
    const conv = adapter.extractConversation(doc, "https://chatgpt.com/c/conv123456");
    expect(conv.sourceConversationId).toBe("conv123456");
    expect(conv.title).toBe("Python Help");
    expect(conv.captureStatus).toBe("complete");
    expect(conv.messages).toHaveLength(2);
    expect(conv.messages[0].role).toBe("user");
    expect(conv.messages[1].blocks.some((b) => b.type === "code" && b.language === "python")).toBe(true);
  });

  it("Gemini extracts user-query & model-response and flags streaming", () => {
    const adapter = new GeminiAdapter();
    expect(adapter.matchesUrl("https://gemini.google.com/app/abcdef123")).toBe(true);
    const doc = makeFakeDoc("Graph Notes - Gemini", [
      el("user-query", {}, "Explain BFS"),
      el("model-response", { "data-is-streaming": "true" }, "BFS uses a queue..."),
    ]);
    const conv = adapter.extractConversation(doc, "https://gemini.google.com/app/abcdef123");
    expect(conv.sourceConversationId).toBe("abcdef123");
    expect(conv.captureStatus).toBe("streaming");
    expect(conv.messages.map((m) => m.role)).toEqual(["user", "assistant"]);
  });

  it("Claude extracts messages and preserves attachments", () => {
    const adapter = new ClaudeAdapter();
    expect(adapter.matchesUrl("https://claude.ai/chat/11111111-2222-3333-4444-555555555555")).toBe(true);
    const doc = makeFakeDoc("Architecture - Claude", [
      el("div", { "data-testid": "user-message" }, "", [
        el("p", {}, "Review this file"),
        el("div", { "data-testid": "file-attachment" }, "spec.pdf"),
      ]),
      el("div", { "data-testid": "assistant-message" }, "Looks solid."),
    ]);
    const conv = adapter.extractConversation(
      doc,
      "https://claude.ai/chat/11111111-2222-3333-4444-555555555555"
    );
    expect(conv.messages).toHaveLength(2);
    expect(conv.attachments).toHaveLength(1);
    expect(conv.attachments[0].filename).toBe("spec.pdf");
  });

  it("Copilot extracts messages and preserves unknown roles", () => {
    const adapter = new CopilotAdapter();
    expect(adapter.matchesUrl("https://copilot.microsoft.com/chats/copilot99")).toBe(true);
    const doc = makeFakeDoc("SQL Tips - Microsoft Copilot", [
      el("div", { "data-content": "user-message" }, "Index tips?"),
      el("div", { "data-content": "ai-message" }, "Add B-tree indexes."),
      el("div", { role: "article" }, "System banner"),
    ]);
    const conv = adapter.extractConversation(doc, "https://copilot.microsoft.com/chats/copilot99");
    expect(conv.sourceConversationId).toBe("copilot99");
    expect(conv.messages.map((m) => m.role)).toEqual(["user", "assistant", "unknown"]);
  });

  it("AdapterRegistry isolates throwing adapters without crashing", () => {
    const reg = new AdapterRegistry([
      {
        id: "chatgpt",
        displayName: "ChatGPT",
        domains: ["chatgpt.com"],
        matchesUrl: () => true,
        extractConversation: () => {
          throw new Error("DOM exploded");
        },
      },
    ]);
    const res = reg.safeExtract(makeFakeDoc("Oops", []), "https://chatgpt.com/c/12345678");
    expect(res?.data.captureStatus).toBe("incomplete");
    expect(res?.data.warnings[0]).toContain("DOM exploded");
  });
});

describe("Normalizer & CaptureEngine", () => {
  it("derives stable IDs with priority: platform+id > url > fallback fingerprint", async () => {
    const msgs = [{ message_id: "m1", role: "user" as const, sequence: 0, blocks: [{ type: "text" as const, text: "Hello", language: "" }] }];
    const id1 = await deriveStableArchiveId("chatgpt", "conv-1", "https://chatgpt.com/c/other", msgs);
    const id2 = await deriveStableArchiveId("chatgpt", "conv-1", "https://chatgpt.com/c/conv-1?ref=x", msgs);
    expect(id1).toBe(id2);

    const urlId1 = await deriveStableArchiveId("gemini", null, "https://gemini.google.com/app/x?a=1", msgs);
    const urlId2 = await deriveStableArchiveId("gemini", null, "https://gemini.google.com/app/x/?b=2", msgs);
    expect(urlId1).toBe(urlId2);

    const norm = await normalizeConversation(
      {
        platform: "copilot",
        title: "Test",
        sourceUrl: "https://copilot.microsoft.com/chats/c123456",
        sourceConversationId: "c123456",
        messages: [{ role: "unknown", blocks: [{ type: "text", text: "Hi", language: "" }] }],
        attachments: [],
        captureStatus: "complete",
        warnings: [],
      },
      "vault-1"
    );
    expect(norm.messages[0].role).toBe("unknown");
  });

  it("enforces global/platform pause, streaming hold, dedup skip, explicit recapture, and offline queue", async () => {
    const engine = new CaptureEngine();
    const sent: NormalizedConversation[] = [];
    const offline: NormalizedConversation[] = [];
    const doc = makeFakeDoc("Chat - ChatGPT", [
      el("div", { "data-message-author-role": "user" }, "Hello"),
    ]);
    const url = "https://chatgpt.com/c/enginetest1";
    const baseSettings = {
      ...DEFAULT_EXTENSION_SETTINGS,
      vaultId: "v1",
      authToken: "t1",
      globalPaused: false,
      platformAutoCapture: { chatgpt: false, gemini: false, claude: false, copilot: false },
    };

    const transport = {
      send: async (_s: typeof baseSettings, c: NormalizedConversation) => {
        sent.push(c);
        return { ok: true, status: "queued" as const, archiveId: c.archive_id, revision: 1, message: "ok" };
      },
      enqueueOffline: async (c: NormalizedConversation) => {
        offline.push(c);
      },
    };

    // Auto disabled by default
    expect((await engine.captureNow(doc, url, baseSettings, transport, { manual: false })).status).toBe("paused");
    // Global pause overrides per-platform enable
    const paused = { ...baseSettings, globalPaused: true, platformAutoCapture: { ...baseSettings.platformAutoCapture, chatgpt: true } };
    expect((await engine.captureNow(doc, url, paused, transport, { manual: false })).status).toBe("paused");

    // Manual capture succeeds once, skips duplicate, forces explicit re-capture
    expect((await engine.captureNow(doc, url, baseSettings, transport, { manual: true })).status).toBe("queued");
    expect((await engine.captureNow(doc, url, baseSettings, transport, { manual: true })).status).toBe("unchanged");
    expect((await engine.captureNow(doc, url, baseSettings, transport, { manual: true, explicitRecapture: true })).status).toBe("queued");
    expect(sent).toHaveLength(2);

    // Offline transport queues safely for retry
    const offlineRes = await engine.captureNow(
      doc,
      url,
      baseSettings,
      {
        send: async () => ({ ok: false, status: "offline_queued", message: "offline" }),
        enqueueOffline: async (c) => {
          offline.push(c);
        },
      },
      { manual: true, explicitRecapture: true }
    );
    expect(offlineRes.status).toBe("offline_queued");
    expect(offline).toHaveLength(1);
  });
});

describe("Cross-provider archive captures", () => {
  it.each([
    ["claude", "https://claude.ai/chat/thread-12345", "data-message-author-role", "user", "assistant"],
    ["gemini", "https://gemini.google.com/u/2/app/thread-12345", "data-test-id", "user-query", "model-response"],
    ["copilot", "https://copilot.microsoft.com/c/thread-12345", "data-testid", "user-message", "assistant-message"],
  ])("sends one ordered pair and one archive ID for %s", async (platform, url, attr, user, assistant) => {
    const child = el("div", {[attr]:assistant}, "Answer");
    const wrapper = el("div", {[attr]:assistant}, "", [child]);
    const doc = makeFakeDoc("Topic", [el("div", {[attr]:user}, "Question"), wrapper, child]);
    const engine = new CaptureEngine();
    const sent: NormalizedConversation[] = [];
    const settings = {...DEFAULT_EXTENSION_SETTINGS, vaultId:"vault-test",
      platformAutoCapture:{...DEFAULT_EXTENSION_SETTINGS.platformAutoCapture,[platform]:true}};
    const transport = {
      send: async (_: unknown, value: NormalizedConversation) => {
        sent.push(value);
        return {ok:true, status:"queued" as const, message:"ok"};
      }, enqueueOffline: async () => {},
    };
    await engine.captureNow(doc,url,settings,transport,{manual:false});
    await engine.captureNow(doc,url,settings,transport,{manual:false});
    expect(sent).toHaveLength(1);
    expect(sent[0].source_conversation_id).toBe("thread-12345");
    expect(sent[0].messages.map(m=>[m.role,m.sequence,m.blocks[0].text])).toEqual([
      ["user",0,"Question"],["assistant",1,"Answer"],
    ]);
  });
});

it("requires authenticated vault access even when public health is OK", async () => {
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(Response.json({ status: "ok", app: "NEXUS AI" }))
    .mockResolvedValueOnce(new Response(null, { status: 401 }));
  vi.stubGlobal("fetch", fetchMock);
  try {
    const result = await checkBackendHealth({
      ...DEFAULT_EXTENSION_SETTINGS, backendUrl: "http://localhost:8001", vaultId: "vault", authToken: "test",
    });
    expect(result).toEqual({ ok: false, message: "Sign in again" });
    expect(fetchMock.mock.calls[1][0]).toBe("http://localhost:8001/api/v1/vaults/vault/sync/status");
  } finally {
    vi.unstubAllGlobals();
  }
});
