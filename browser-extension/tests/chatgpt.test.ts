import { describe, expect, it, vi } from "vitest";
import { ChatGPTAdapter } from "../src/adapters/chatgpt";
import { joinWindows, collectTranscript } from "../src/chatgptTranscript";
import { CaptureEngine } from "../src/captureEngine";
import { DEFAULT_EXTENSION_SETTINGS } from "../src/types";
import { sendCaptureToBackend } from "../src/apiClient";
import { normalizeConversation } from "../src/normalizer";

interface DomNode {
  nodeType: number;
  tagName: string;
  attrs: Record<string, string>;
  childNodes: DomNode[];
  parentElement: DomNode | null;
  textContent: string;
  getAttribute(name: string): string | null;
  hasAttribute(name: string): boolean;
  contains(other: unknown): boolean;
  querySelector(selector: string): DomNode | null;
  querySelectorAll(selector: string): DomNode[];
}

function text(value: string): DomNode {
  const node: DomNode = {
    nodeType: 3,
    tagName: "#TEXT",
    attrs: {},
    childNodes: [],
    parentElement: null,
    get textContent() {
      return value;
    },
    getAttribute: () => null,
    hasAttribute: () => false,
    contains: (other) => other === node,
    querySelector: () => null,
    querySelectorAll: () => [],
  };
  return node;
}

function el(
  tag: string,
  attrs: Record<string, string> = {},
  children: Array<DomNode | string> = []
): DomNode {
  const node: DomNode = {
    nodeType: 1,
    tagName: tag.toUpperCase(),
    attrs,
    childNodes: [],
    parentElement: null,
    get textContent() {
      return node.childNodes.map((c) => c.textContent).join("");
    },
    getAttribute(name: string) {
      return Object.prototype.hasOwnProperty.call(node.attrs, name) ? node.attrs[name] : null;
    },
    hasAttribute(name: string) {
      return Object.prototype.hasOwnProperty.call(node.attrs, name);
    },
    contains(other: unknown) {
      if (other === node) return true;
      return node.childNodes.some((child) => child === other || child.contains(other));
    },
    querySelector(selector: string) {
      return node.querySelectorAll(selector)[0] ?? null;
    },
    querySelectorAll(selector: string) {
      const descendants: DomNode[] = [];
      const collect = (parent: DomNode) => {
        for (const child of parent.childNodes) {
          if (child.nodeType === 1) {
            descendants.push(child);
            collect(child);
          }
        }
      };
      collect(node);
      return descendants.filter((d) => matchesSelectorList(d, selector, node));
    },
  };

  node.childNodes = children.map((child) => {
    const childNode = typeof child === "string" ? text(child) : child;
    if (childNode.nodeType === 1) childNode.parentElement = node;
    return childNode;
  });

  return node;
}

function makeDoc(title: string, children: DomNode[]): Document {
  const body = el("body", {}, children);
  const docRoot = el("html", {}, [body]);
  const doc = {
    title,
    body,
    querySelector(selector: string) {
      return docRoot.querySelector(selector);
    },
    querySelectorAll(selector: string) {
      return docRoot.querySelectorAll(selector);
    },
  };
  return doc as unknown as Document;
}

function matchesSelectorList(node: DomNode, selectorList: string, scope: DomNode): boolean {
  return splitTopLevelCommas(selectorList).some((sel) => matchesDescendantChain(node, sel.trim(), scope));
}

function splitTopLevelCommas(input: string): string[] {
  const parts: string[] = [];
  let buf = "";
  let inBracket = false;
  for (const ch of input) {
    if (ch === "[") inBracket = true;
    else if (ch === "]") inBracket = false;
    if (ch === "," && !inBracket) {
      parts.push(buf);
      buf = "";
    } else {
      buf += ch;
    }
  }
  if (buf) parts.push(buf);
  return parts;
}

function matchesDescendantChain(node: DomNode, chain: string, scope: DomNode): boolean {
  const tokens = chain.match(/(?:\[[^\]]*\]|[^\s])+/g) ?? [];
  if (tokens.length === 0) return false;
  if (!matchesCompound(node, tokens[tokens.length - 1])) return false;

  let cur: DomNode | null = node.parentElement;
  for (let i = tokens.length - 2; i >= 0; i--) {
    const target = tokens[i];
    let found: DomNode | null = null;
    while (cur && cur !== scope.parentElement) {
      if (matchesCompound(cur, target)) {
        found = cur;
        break;
      }
      cur = cur.parentElement;
    }
    if (!found) return false;
    cur = found.parentElement;
  }
  return true;
}

function matchesCompound(node: DomNode, selector: string): boolean {
  let rest = selector.trim();
  if (!rest) return false;

  // Tag prefix
  const tagMatch = rest.match(/^[a-zA-Z][a-zA-Z0-9-]*/);
  if (tagMatch) {
    if (node.tagName !== tagMatch[0].toUpperCase()) return false;
    rest = rest.slice(tagMatch[0].length);
  }

  while (rest.length > 0) {
    if (rest.startsWith(".")) {
      const m = rest.match(/^\.([a-zA-Z0-9_-]+)/);
      if (!m) return false;
      const classes = (node.getAttribute("class") ?? "").split(/\s+/).filter(Boolean);
      if (!classes.includes(m[1])) return false;
      rest = rest.slice(m[0].length);
    } else if (rest.startsWith("#")) {
      const m = rest.match(/^#([a-zA-Z0-9_-]+)/);
      if (!m) return false;
      if (node.getAttribute("id") !== m[1]) return false;
      rest = rest.slice(m[0].length);
    } else if (rest.startsWith("[")) {
      const m = rest.match(/^\[([a-zA-Z0-9_-]+)(?:(\^=|\*=|=)(?:'([^']*)'|"([^"]*)"|([^\]]*)))?\]/);
      if (!m) return false;
      const attr = m[1];
      const op = m[2];
      const expected = m[3] ?? m[4] ?? m[5];
      if (!op) {
        if (!node.hasAttribute(attr)) return false;
      } else {
        const actual = node.getAttribute(attr);
        if (actual === null) return false;
        if (op === "=" && actual !== expected) return false;
        if (op === "^=" && !actual.startsWith(expected)) return false;
        if (op === "*=" && !actual.includes(expected)) return false;
      }
      rest = rest.slice(m[0].length);
    } else {
      return false;
    }
  }

  return true;
}

describe("ChatGPTAdapter (robust real-DOM fixture suite)", () => {
  const adapter = new ChatGPTAdapter();
  const chatUrl = "https://chatgpt.com/c/6789abcd-1234-5678-90ab-cdef12345678";

  it("extracts classic data-message-author-role turns with inline formatting and code blocks", () => {
    const doc = makeDoc("Python CSV Merge - ChatGPT", [
      el("nav", {}, [el("a", { href: "/c/other" }, ["Other Chat"])]),
      el("main", {}, [
        el("div", { "data-testid": "conversation-turn-1" }, [
          el("div", { "data-message-author-role": "user", "data-message-id": "msg-u1" }, [
            el("div", { "data-message-content": "" }, [
              el("p", {}, ["How do I merge two CSV files in Python?"]),
            ]),
          ]),
        ]),
        el("div", { "data-testid": "conversation-turn-2" }, [
          el("div", { "data-message-author-role": "assistant", "data-message-id": "msg-a1" }, [
            el("div", { class: "markdown" }, [
              el("p", {}, ["Use ", el("code", {}, ["pandas.concat()"]), " and ", el("strong", {}, ["to_csv()"]), ":"]),
              el("pre", {}, [
                el("div", {}, [el("span", {}, ["python"]), el("button", {}, ["Copy code"])]),
                el("code", { class: "language-python" }, ["import pandas as pd\ndf = pd.concat([a, b])\n"]),
              ]),
              el("ul", {}, [
                el("li", {}, ["Preserves headers"]),
                el("li", {}, ["Fast for medium files"]),
              ]),
            ]),
          ]),
          el("button", { "data-testid": "copy-turn-action-button" }, ["Copy"]),
        ]),
        el("form", {}, [el("textarea", { id: "prompt-textarea" }, [])]),
      ]),
    ]);

    const conv = adapter.extractConversation(doc, chatUrl);
    expect(conv.platform).toBe("chatgpt");
    expect(conv.title).toBe("Python CSV Merge");
    expect(conv.sourceConversationId).toBe("6789abcd-1234-5678-90ab-cdef12345678");
    expect(conv.captureStatus).toBe("complete");
    expect(conv.warnings).toEqual([]);
    expect(conv.messages).toHaveLength(2);

    expect(conv.messages[0].role).toBe("user");
    expect(conv.messages[0].messageId).toBe("msg-u1");
    expect(conv.messages[0].blocks).toEqual([
      { type: "text", text: "How do I merge two CSV files in Python?", language: "" },
    ]);

    expect(conv.messages[1].role).toBe("assistant");
    expect(conv.messages[1].messageId).toBe("msg-a1");
    expect(conv.messages[1].blocks).toEqual([
      { type: "text", text: "Use pandas.concat() and to_csv():", language: "" },
      { type: "code", text: "import pandas as pd\ndf = pd.concat([a, b])", language: "python" },
      { type: "text", text: "- Preserves headers\n- Fast for medium files", language: "" },
    ]);
  });

  it("extracts modern data-turn containers when data-message-author-role is absent", () => {
    const doc = makeDoc("Docker Guide - ChatGPT", [
      el("main", {}, [
        el("article", { "data-turn": "user", "data-turn-id": "turn-1" }, [
          el("h5", { class: "sr-only" }, ["You said:"]),
          el("div", {}, ["Explain multi-stage Docker builds"]),
        ]),
        el("article", { "data-turn": "assistant", "data-turn-id": "turn-2" }, [
          el("h6", { class: "sr-only" }, ["ChatGPT said:"]),
          el("div", { class: "markdown" }, [
            el("p", {}, ["Multi-stage builds keep final images small."]),
            el("pre", {}, [
              el("code", { "data-lang": "dockerfile" }, ["FROM node:22 AS build\nFROM nginx:alpine"]),
            ]),
          ]),
          el("div", { role: "toolbar" }, [el("button", {}, ["Good response"]), el("span", {}, ["Actions"])]),
        ]),
      ]),
    ]);

    const conv = adapter.extractConversation(doc, chatUrl);
    expect(conv.captureStatus).toBe("complete");
    expect(conv.messages).toHaveLength(2);
    expect(conv.messages[0].role).toBe("user");
    expect(conv.messages[0].messageId).toBe("turn-1");
    expect(conv.messages[0].blocks[0].text).toBe("Explain multi-stage Docker builds");
    expect(conv.messages[1].role).toBe("assistant");
    expect(conv.messages[1].messageId).toBe("turn-2");
    expect(conv.messages[1].blocks[0].text).toBe("Multi-stage builds keep final images small.");
    expect(conv.messages[1].blocks[1]).toEqual({
      type: "code",
      text: "FROM node:22 AS build\nFROM nginx:alpine",
      language: "dockerfile",
    });
  });

  it("extracts non-article conversation-turn divs and infers code language from pre header", () => {
    const doc = makeDoc("TS Helpers - ChatGPT", [
      el("main", {}, [
        el("div", { "data-testid": "conversation-turn-1", "aria-label": "You said" }, [
          el("div", {}, ["Write a typed debounce helper"]),
        ]),
        el("section", { "data-testid": "conversation-turn-2" }, [
          el("div", { class: "markdown" }, [
            el("p", {}, ["Here is a TypeScript debounce function:"]),
            el("pre", {}, [
              el("div", {}, [el("div", {}, ["typescript"]), el("button", {}, ["Copy code"])]),
              el("div", {}, [el("code", {}, ["export function debounce<T>(fn: T) { return fn; }"])]),
            ]),
          ]),
        ]),
        el("div", { "data-testid": "conversation-turn-3" }, [
          el("h5", {}, ["You said:"]),
          el("p", {}, ["Thanks!"]),
        ]),
      ]),
    ]);

    const conv = adapter.extractConversation(doc, chatUrl);
    expect(conv.captureStatus).toBe("complete");
    expect(conv.messages.map((m) => m.role)).toEqual(["user", "assistant", "user"]);
    expect(conv.messages.map((m) => m.messageId)).toEqual([
      "conversation-turn-1",
      "conversation-turn-2",
      "conversation-turn-3",
    ]);
    expect(conv.messages[1].blocks[1]).toEqual({
      type: "code",
      text: "export function debounce<T>(fn: T) { return fn; }",
      language: "typescript",
    });
    expect(conv.messages[2].blocks[0].text).toBe("Thanks!");
  });

  it("extracts pure div/section turns using only 'You said:' / 'ChatGPT said:' headings (no data-* attrs or classes)", () => {
    const doc = makeDoc("Heading Only - ChatGPT", [
      el("main", {}, [
        el("div", { class: "css-rand-abc" }, [
          el("div", { class: "css-rand-1" }, [
            el("h5", { class: "css-sr-only" }, ["You said:"]),
            el("div", { class: "css-user-bubble" }, [el("p", {}, ["First prompt"])]),
          ]),
          el("div", { class: "css-rand-2" }, [
            el("h6", { class: "css-sr-only" }, ["ChatGPT said:"]),
            el("div", { class: "css-assistant-wrap" }, [
              el("p", {}, ["First reply with ", el("code", {}, ["inline_code"]), "."]),
              el("pre", {}, [el("code", { class: "language-bash" }, ["echo hello"])]),
            ]),
            el("button", {}, ["Copy"]),
          ]),
          el("div", { class: "css-rand-3" }, [
            el("h5", { class: "css-sr-only" }, ["You said:"]),
            el("div", { class: "css-user-bubble" }, [el("p", {}, ["Follow-up question"])]),
          ]),
          el("div", { class: "css-rand-4" }, [
            el("h6", { class: "css-sr-only" }, ["ChatGPT said:"]),
            el("div", { class: "css-assistant-wrap" }, [el("p", {}, ["Follow-up answer"])]),
          ]),
        ]),
        el("form", {}, [el("textarea", {}, []), el("button", {}, ["Send"])]),
      ]),
    ]);

    const conv = adapter.extractConversation(doc, chatUrl);
    expect(conv.captureStatus).toBe("complete");
    expect(conv.messages.map((m) => m.role)).toEqual(["user", "assistant", "user", "assistant"]);
    expect(conv.messages[0].blocks[0].text).toBe("First prompt");
    expect(conv.messages[1].blocks[0].text).toBe("First reply with inline_code.");
    expect(conv.messages[1].blocks[1]).toEqual({
      type: "code",
      text: "echo hello",
      language: "bash",
    });
    expect(conv.messages[2].blocks[0].text).toBe("Follow-up question");
    expect(conv.messages[3].blocks[0].text).toBe("Follow-up answer");
  });

  it("handles a single user turn with speaker heading without capturing the composer form", () => {
    const doc = makeDoc("Single Turn - ChatGPT", [
      el("main", {}, [
        el("div", {}, [
          el("h5", {}, ["You said:"]),
          el("p", {}, ["Only message so far"]),
        ]),
        el("form", {}, [el("div", { contenteditable: "true" }, ["draft text"])]),
      ]),
    ]);

    const conv = adapter.extractConversation(doc, chatUrl);
    expect(conv.messages).toHaveLength(1);
    expect(conv.messages[0].role).toBe("user");
    expect(conv.messages[0].blocks[0].text).toBe("Only message so far");
  });

  it("falls through empty data-message-author-role placeholders to valid turns", () => {
    const doc = makeDoc("Placeholder Fallback - ChatGPT", [
      el("main", {}, [
        el("div", { "data-message-author-role": "assistant" }, []),
        el("section", { "data-turn": "user" }, [el("p", {}, ["Real question"])]),
        el("section", { "data-turn": "assistant" }, [el("p", {}, ["Real answer"])]),
      ]),
    ]);

    const conv = adapter.extractConversation(doc, chatUrl);
    expect(conv.messages.map((m) => m.role)).toEqual(["user", "assistant"]);
    expect(conv.messages[0].blocks[0].text).toBe("Real question");
    expect(conv.messages[1].blocks[0].text).toBe("Real answer");
  });

  it("deduplicates nested generic sections by selecting innermost conversation turns", () => {
    const doc = makeDoc("Nested Sections - ChatGPT", [
      el("main", {}, [
        el("section", {}, [
          el("section", {}, [el("p", {}, ["Prompt inside section"])]),
          el("section", {}, [el("div", { class: "markdown" }, [el("p", {}, ["Reply inside section"])])]),
        ]),
      ]),
    ]);

    const conv = adapter.extractConversation(doc, chatUrl);
    expect(conv.messages).toHaveLength(2);
    expect(conv.messages[0].role).toBe("unknown");
    expect(conv.messages[0].blocks[0].text).toBe("Prompt inside section");
    expect(conv.messages[1].role).toBe("assistant");
    expect(conv.messages[1].blocks[0].text).toBe("Reply inside section");
  });

  it("returns 0 messages (incomplete) on an empty New Chat page", () => {
    const doc = makeDoc("ChatGPT", [
      el("main", {}, [
        el("section", {}, [el("h1", {}, ["What can I help with?"])]),
        el("form", {}, [el("textarea", { id: "prompt-textarea" }, [])]),
      ]),
    ]);

    const conv = adapter.extractConversation(doc, "https://chatgpt.com/");
    expect(conv.messages).toHaveLength(0);
    expect(conv.captureStatus).toBe("incomplete");
    expect(conv.warnings[0]).toContain("No ChatGPT message elements detected");
    expect(conv.title).toBe("ChatGPT Conversation");
  });

  it("falls back to active nav link or header h1 when doc.title is generic 'ChatGPT'", () => {
    const docWithNav = makeDoc("ChatGPT", [
      el("nav", {}, [el("a", { "aria-current": "page" }, ["Kubernetes Ingress Setup"])]),
      el("main", {}, [el("div", { "data-turn": "user" }, ["Hi"])]),
    ]);
    expect(adapter.extractConversation(docWithNav, chatUrl).title).toBe("Kubernetes Ingress Setup");

    const docWithHeader = makeDoc("ChatGPT", [
      el("header", {}, [el("h1", {}, ["GraphQL Pagination"])]),
      el("main", {}, [el("div", { "data-turn": "user" }, ["Hi"])]),
    ]);
    expect(adapter.extractConversation(docWithHeader, chatUrl).title).toBe("GraphQL Pagination");
  });

  it("detects streaming state across ChatGPT stop-button and data-is-streaming indicators", () => {
    const doc = makeDoc("Streaming - ChatGPT", [
      el("main", {}, [
        el("div", { "data-turn": "user" }, ["Write a poem"]),
        el("div", { "data-turn": "assistant", "data-is-streaming": "true" }, ["Roses are red..."]),
      ]),
    ]);

    const conv = adapter.extractConversation(doc, chatUrl);
    expect(conv.captureStatus).toBe("streaming");
    expect(conv.messages).toHaveLength(2);
  });

  it("ignores articles and links outside <main> when <main> exists", () => {
    const doc = makeDoc("Scoped Main - ChatGPT", [
      el("aside", {}, [el("article", {}, ["Sidebar promotional card"])]),
      el("main", {}, [
        el("div", { "data-turn": "user" }, ["Hello"]),
        el("div", { "data-turn": "assistant" }, ["Hi there!"]),
      ]),
    ]);

    const conv = adapter.extractConversation(doc, chatUrl);
    expect(conv.messages).toHaveLength(2);
    expect(conv.messages.map((m) => m.blocks[0].text)).toEqual(["Hello", "Hi there!"]);
  });

  it("normalizes extracted ChatGPT conversation cleanly for backend capture payload", async () => {
    const doc = makeDoc("Normalization Check - ChatGPT", [
      el("main", {}, [
        el("div", { "data-turn": "user", "data-turn-id": "u1" }, ["Show SQL"]),
        el("div", { "data-turn": "assistant", "data-turn-id": "a1" }, [
          el("pre", {}, [el("code", { class: "language-sql" }, ["SELECT 1;"])]),
        ]),
      ]),
    ]);

    const raw = adapter.extractConversation(doc, chatUrl);
    const normalized = await normalizeConversation(raw, "vault-uuid-1");
    expect(normalized.platform).toBe("chatgpt");
    expect(normalized.title).toBe("Normalization Check");
    expect(normalized.capture_status).toBe("complete");
    expect(normalized.messages.map((m) => [m.sequence, m.role])).toEqual([
      [0, "user"],
      [1, "assistant"],
    ]);
    expect(normalized.messages[1].blocks[0]).toEqual({
      type: "code",
      text: "SELECT 1;",
      language: "sql",
    });
  });

  it("emits privacy-safe diagnostic counts with no conversation text or tokens", () => {
    const infoSpy = vi.spyOn(console, "info").mockImplementation(() => {});
    try {
      const secretText = "SUPER_SECRET_CONVERSATION_BODY_12345";
      const doc = makeDoc("Diag Test - ChatGPT", [
        el("main", {}, [
          el("div", { "data-turn": "user" }, [secretText]),
        ]),
      ]);
      adapter.extractConversation(doc, "https://chatgpt.com/c/diag12345?token=FAKE_JWT");
      expect(infoSpy).toHaveBeenCalledTimes(1);
      const [prefix, payload] = infoSpy.mock.calls[0];
      expect(prefix).toBe("[NEXUS Chat Archive][chatgpt]");
      const serialized = JSON.stringify(payload);
      expect(serialized).not.toContain(secretText);
      expect(serialized).not.toContain("FAKE_JWT");
      expect(serialized).not.toContain("Diag Test");
      expect((payload as { matchedTier: string }).matchedTier).toBe("data-turn");
      expect((payload as { messageCount: number }).messageCount).toBe(1);
      expect((payload as { build: string }).build).toBe("chatgpt-diag-2026-12-23");

      infoSpy.mockClear();
      const emptyDoc = makeDoc("ChatGPT", [
        el("main", {}, [el("div", { "data-custom-flag": "SECRET_VAL" }, [secretText])]),
      ]);
      adapter.extractConversation(emptyDoc, "https://chatgpt.com/");
      expect(infoSpy).toHaveBeenCalledTimes(1);
      const emptyPayload = infoSpy.mock.calls[0][1] as {
        matchedTier: string | null;
        messageCount: number;
        domStats?: { mainCount: number; scopeTag: string };
        tiers: Array<{ tier: string; raw: number; filtered: number; extracted: number }>;
      };
      expect(emptyPayload.matchedTier).toBeNull();
      expect(emptyPayload.messageCount).toBe(0);
      expect(emptyPayload.domStats?.mainCount).toBe(1);
      expect(emptyPayload.domStats?.scopeTag).toBe("main");
      expect(emptyPayload.tiers.length).toBeGreaterThanOrEqual(8);
      const emptySerialized = JSON.stringify(emptyPayload);
      expect(emptySerialized).not.toContain(secretText);
      expect(emptySerialized).not.toContain("SECRET_VAL");
    } finally {
      infoSpy.mockRestore();
    }
  });
});

// Reconstructed from structural diagnostics on chatgpt.com. No account content.
describe("ChatGPT virtualized transcript", () => {
  const url = "https://chatgpt.com/c/test-12345678";
  const adapter = new ChatGPTAdapter();
  function turn(id: string, imageOnly = false) {
    return el("div", {"data-virtualized-turn": ""}, [
      el("div", {"data-turn-key": id}, [
        el("div", {"data-turn-transcript": ""}, [
          el("h4", {"data-conversation-role":"user"}, ["You", "You said:"]),
          el("div", {"data-accepted-prompt-id": "prompt-" + id}, [
            el("button", {"aria-haspopup":"dialog"}, [
              el("img", {"aria-hidden":"true", src:"https://example.invalid/secret", alt:"attachment"}),
            ]),
            ...(imageOnly ? [] : [el("div", {"data-user-message-bubble":""}, ["Question"])]),
          ]),
          el("div", {"data-turn-response":""}, [
            el("div", {"data-chatgpt-assistant-response":"", "data-final-response":""}, [
              el("h4", {"data-conversation-role":"assistant"}, ["ChatGPT", "ChatGPT said:"]),
              el("div", {"data-response-body":""}, [
                el("div", {"data-dil-response":"", "data-dil-message-id":"reply-" + id}, [
                  el("p", {}, ["Answer"]),
                  el("div", {"data-code-block":"", "data-language":"python"}, [
                    el("button", {}, ["Copy code"]),
                    el("pre", {}, [el("code", {}, ["print(42)"])]),
                  ]),
                  el("table", {}, [
                    el("tr", {}, [el("th", {}, ["A"]), el("th", {}, ["B"])]),
                    el("tr", {}, [el("td", {}, ["1"]), el("td", {}, ["2"])]),
                  ]),
                  el("math", {}, [el("annotation", {encoding:"application/x-tex"}, ["x^2"])]),
                  el("div", {"data-oai-writing-block-surface":""}, [
                    el("button", {}, ["Copy writing block"]),
                    el("div", {"data-markdown-copy-content":""}, [el("p", {}, ["Writing body"])]),
                  ]),
                ]),
              ]),
              el("button", {}, ["Share"]),
            ]),
          ]),
        ]),
      ]),
    ]);
  }
  const doc = (...nodes: DomNode[]) => makeDoc("Fixture", [el("main", {}, nodes)]);
  const extract = (...nodes: DomNode[]) => adapter.extractConversation(doc(...nodes), url);
  const settings = { ...DEFAULT_EXTENSION_SETTINGS, authToken:"test", vaultId:"test",
    platformAutoCapture: {...DEFAULT_EXTENSION_SETTINGS.platformAutoCapture, chatgpt:true} };

  it("reads one pair per live turn including image-only prompts, code, tables and math", () => {
    const result = extract(el("aside", {}, [turn("sidebar")]), turn("1"), turn("2", true),
      el("form", {}, [turn("composer")]), el("div", {contenteditable:"true"}, ["Draft"]));
    expect(result.messages.map(m=>m.role)).toEqual(["user","assistant","user","assistant"]);
    expect(new Set(result.messages.map(m=>m.messageId)).size).toBe(4);
    expect(result.attachments).toHaveLength(2);
    expect(result.messages[2].blocks[0].type).toBe("image_ref");
    expect(result.messages[1].blocks[1]).toEqual({type:"code", language:"python", text:"print(42)"});
    const text = result.messages[1].blocks.map(b=>b.text).join("\n");
    expect(text).toContain("| A | B |\n| --- | --- |\n| 1 | 2 |");
    expect(text).toContain("$x^2$");
    expect(text).toContain("Writing body");
    expect(JSON.stringify(result)).not.toMatch(/sidebar|composer|secret|Draft|Copy code|Share|ChatGPT said/);
  });

  it("joins overlapping windows in source order and rejects gaps or another conversation", () => {
    const first = extract(turn("1"), turn("2"));
    const second = extract(turn("2"), turn("3"));
    const merged = joinWindows(first,second)!;
    expect(merged.messages).toHaveLength(6);
    expect(merged.attachments).toHaveLength(3);
    expect(joinWindows(first,extract(turn("3")))).toBeNull();
    expect(joinWindows(first,{...second,sourceConversationId:"different"})).toBeNull();
  });

  it("waits for the top to stabilize and restores the scroll position", async () => {
    vi.useFakeTimers();
    try {
      let moves = 0;
      const host = { scrollTop: 750, scrollHeight: 1750, clientHeight: 1000, isConnected: true,
        scrollTo({top}: {top:number}) { this.scrollTop = ++moves === 1 ? 120 : Math.min(750, top); },
        querySelectorAll: () => [] };
      const page = { location:{href:url}, querySelector:()=>host, addEventListener:vi.fn(),
        removeEventListener:vi.fn() } as unknown as Document;
      const collection = collectTranscript(page,url,()=>host.scrollTop === 0 ?
        extract(turn("1"),turn("2")) : extract(turn("2"),turn("3")));
      await vi.runAllTimersAsync();
      expect((await collection).messages).toHaveLength(6);
      expect(host.scrollTop).toBe(750);
    } finally { vi.useRealTimers(); }
  });

  it("rejects empty, loading and streaming snapshots and deduplicates completed auto captures", async () => {
    const engine = new CaptureEngine();
    const send = vi.fn(async () => ({ok:true,status:"queued" as const,message:"ok"}));
    const capture = (page: Document, manual=false) => engine.captureNow(page,url,settings,
      {send,enqueueOffline:vi.fn()},{manual, explicitRecapture:manual});
    expect((await capture(doc(),true)).ok).toBe(false);
    await capture(doc(turn("1"),el("div", {"data-virtualized-turn":""}, [])));
    await capture(doc(turn("1"),el("div", {"data-is-streaming":"true"}, [])));
    expect(send).not.toHaveBeenCalled();
    await capture(doc(turn("1")));
    await capture(doc(turn("1")));
    await capture(doc(turn("1")),true);
    expect(send).toHaveBeenCalledTimes(2);
  });

  it("reports actual extracted count on 401 and rejects empty backend acknowledgements",async()=>{
    const payload=await normalizeConversation(extract(turn("1")), "test");
    const fetchMock=vi.fn().mockResolvedValueOnce(new Response("private", {status:401}))
      .mockResolvedValueOnce(Response.json({message_count:0}));
    vi.stubGlobal("fetch",fetchMock);
    try {
      const denied=await sendCaptureToBackend(settings,payload);
      expect(denied.ok).toBe(false);
      expect(denied.message).toContain("2 messages extracted");
      expect(denied.message).not.toContain("private");
      expect((await sendCaptureToBackend(settings,payload)).ok).toBe(false);
    } finally {vi.unstubAllGlobals();}
  });
});
