import {
  cleanTitle,
  extractBlocksFromElement,
  hostnameMatches,
  type PlatformAdapter,
} from "./base";
import type {
  ArchiveAttachmentRef,
  RawExtractedConversation,
  RawExtractedMessage,
  SpeakerRole,
} from "../types";

const USER_SPEAKER_HEADING_RE = /^(?:you|user)\s+said:?$/i;
const ASSISTANT_SPEAKER_HEADING_RE = /^(?:chatgpt|assistant)\s+said:?$/i;
const GENERIC_TITLE_RE =
  /^(?:chatgpt|new chat|what can i help with\??|where should we begin\??|ready when you are\.?)$/i;
const WELCOME_TEXT_RE =
  /^(?:what can i help with\??|where should we begin\??|ready when you are\.?|chatgpt can make mistakes\.?(?:\s*check important info\.?)?)$/i;

function normalizeRoleValue(raw: string | null | undefined): SpeakerRole | null {
  const val = (raw ?? "").trim().toLowerCase();
  if (val === "user" || val === "human") return "user";
  if (val === "assistant" || val === "model" || val === "bot" || val === "chatgpt") return "assistant";
  if (val === "system") return "system";
  if (val === "tool") return "tool";
  return null;
}

function getSpeakerFromHeading(el: Element): "user" | "assistant" | null {
  if (!/^h[1-6]$/i.test(el.tagName)) return null;
  const role = normalizeRoleValue(el.getAttribute("data-conversation-role"));
  if (role === "assistant" || role === "user") return role;
  const text = (el.textContent ?? "").replace(/\s+/g, " ").trim();
  if (USER_SPEAKER_HEADING_RE.test(text)) return "user";
  if (ASSISTANT_SPEAKER_HEADING_RE.test(text)) return "assistant";
  return null;
}

function isInsideChrome(el: Element, allowHeaderFooter = false): boolean {
  let cur: Element | null = el;
  while (cur) {
    const tag = cur.tagName.toLowerCase();
    if (["nav", "form", "aside", "dialog", "button", "textarea"].includes(tag)) return true;
    if (cur.hasAttribute("hidden") || cur.getAttribute("aria-hidden") === "true" ||
        cur.getAttribute("contenteditable") === "true" ||
        ["navigation","menu","toolbar","textbox","dialog","complementary"].includes(cur.getAttribute("role") || "")) return true;
    if (!allowHeaderFooter && (tag === "header" || tag === "footer")) return true;
    cur = cur.parentElement ?? null;
  }
  return false;
}

function containsComposer(el: Element): boolean {
  return Boolean(
    el.querySelector(
      "form, textarea, [contenteditable='true'], [data-testid='prompt-textarea']"
    )
  );
}

function filterOutermost(nodes: Element[]): Element[] {
  const kept: Element[] = [];
  for (const node of nodes) {
    if (kept.includes(node)) continue;
    if (kept.some((parent) => parent !== node && parent.contains(node))) continue;
    kept.push(node);
  }
  return kept;
}

function filterInnermost(nodes: Element[]): Element[] {
  const unique: Element[] = [];
  for (const node of nodes) {
    if (!unique.includes(node)) unique.push(node);
  }
  return unique.filter((node) => !unique.some((other) => other !== node && node.contains(other)));
}

function shouldSkipChatGPTElement(el: Element): boolean {
  if (getSpeakerFromHeading(el) !== null) return true;
  const role = (el.getAttribute("role") || "").toLowerCase();
  if (["toolbar","menu","navigation","textbox","dialog","separator"].includes(role)) return true;
  if (["aside","header","footer","dialog"].includes(el.tagName.toLowerCase()) ||
      el.hasAttribute("hidden") || el.getAttribute("aria-hidden") === "true" ||
      el.hasAttribute("data-conversation-role")) return true;
  const testId = (el.getAttribute("data-testid") || "").toLowerCase();
  if (testId === "prompt-textarea" || testId.includes("turn-action")) return true;
  if (el.hasAttribute("data-composer-input") || el.hasAttribute("data-composer-markdown")) return true;
  if (el.getAttribute("contenteditable") === "true" &&
      !el.closest?.("[data-oai-writing-block-surface] [data-markdown-copy-content]")) return true;
  return false;
}

function findHeadingTurnContainers(scope: Element | Document, mainRoot: Element | null): Element[] {
  const allHeadings = Array.from(scope.querySelectorAll("h1, h2, h3, h4, h5, h6"));
  const speakerHeadings = allHeadings.filter((h) => getSpeakerFromHeading(h) !== null);
  if (speakerHeadings.length === 0) return [];

  const containers: Element[] = [];
  for (const heading of speakerHeadings) {
    let best: Element | null = heading.parentElement ?? null;
    let cur: Element | null = heading.parentElement ?? null;

    while (cur && cur !== mainRoot && cur.tagName.toLowerCase() !== "body" && cur.tagName.toLowerCase() !== "html") {
      if (isInsideChrome(cur, true) || containsComposer(cur)) break;
      const containedCount = speakerHeadings.filter((other) => cur!.contains(other)).length;
      if (containedCount > 1) break;
      best = cur;
      cur = cur.parentElement ?? null;
    }

    if (best && best !== mainRoot && !containers.includes(best)) {
      containers.push(best);
    }
  }

  return containers;
}

function inferRole(node: Element): SpeakerRole {
  if (node.hasAttribute("data-user-message-bubble") || node.hasAttribute("data-accepted-prompt-id")) return "user";
  if (node.hasAttribute("data-chatgpt-assistant-response") || node.hasAttribute("data-response-body") ||
      node.hasAttribute("data-final-response") || node.hasAttribute("data-dil-response")) return "assistant";
  // 1. Direct semantic attributes on the node
  const direct =
    normalizeRoleValue(node.getAttribute("data-message-author-role")) ??
    normalizeRoleValue(node.getAttribute("data-turn")) ??
    normalizeRoleValue(node.getAttribute("data-author-role")) ??
    normalizeRoleValue(node.getAttribute("data-role"));
  if (direct) return direct;

  // 2. data-testid semantic hints
  const testId = (node.getAttribute("data-testid") || "").toLowerCase();
  if (testId && !testId.startsWith("conversation-turn-")) {
    if (/\buser\b|user-message|human/.test(testId)) return "user";
    if (/\bassistant\b|\bchatgpt\b|\bmodel\b|\bbot\b/.test(testId)) return "assistant";
  }

  // 3. aria-label hints
  const ariaLabel = (node.getAttribute("aria-label") || "").trim();
  if (ariaLabel) {
    if (/^(?:you|user)\b/i.test(ariaLabel)) return "user";
    if (/^(?:chatgpt|assistant)\b/i.test(ariaLabel)) return "assistant";
  }

  // 4. Descendant semantic role markers
  if (
    node.querySelector(
      "[data-message-author-role='user'], [data-turn='user'], [data-author-role='user'], [data-testid='user-message']"
    )
  ) {
    return "user";
  }
  if (
    node.querySelector(
      "[data-message-author-role='assistant'], [data-turn='assistant'], [data-author-role='assistant'], [data-testid='assistant-message']"
    )
  ) {
    return "assistant";
  }
  if (node.querySelector("[data-message-author-role='system'], [data-turn='system']")) {
    return "system";
  }
  if (node.querySelector("[data-message-author-role='tool'], [data-turn='tool']")) {
    return "tool";
  }

  // 5. Accessible speaker heading inside the turn ("You said:" / "ChatGPT said:")
  const headingRole = findSpeakerHeadingRole(node);
  if (headingRole) return headingRole;

  // 6. Rendered markdown container heuristic (used specifically for assistant responses)
  if (node.querySelector(".markdown, [data-testid='markdown']")) {
    return "assistant";
  }

  return "unknown";
}

function findSpeakerHeadingRole(node: Element): "user" | "assistant" | null {
  for (const child of Array.from(node.childNodes)) {
    if (child.nodeType !== 1) continue;
    const el = child as Element;
    const role = getSpeakerFromHeading(el);
    if (role) return role;
    const nested = findSpeakerHeadingRole(el);
    if (nested) return nested;
  }
  return null;
}

function getMessageId(node: Element, idx: number): string {
  const source = node.getAttribute("data-accepted-prompt-id") ||
    node.closest?.("[data-accepted-prompt-id]")?.getAttribute("data-accepted-prompt-id") ||
    node.getAttribute("data-dil-message-id") ||
    node.querySelector("[data-dil-message-id]")?.getAttribute("data-dil-message-id");
  if (source?.trim()) return source.trim();
  const key = node.closest?.("[data-turn-key]")?.getAttribute("data-turn-key");
  if (key) return inferRole(node) + "-" + key;
  const direct =
    node.getAttribute("data-message-id") ||
    node.getAttribute("data-turn-id") ||
    node.getAttribute("data-testid") ||
    node.getAttribute("id");
  if (direct && direct.trim()) return direct.trim();
  const inner = node.querySelector("[data-message-id]");
  const innerId = inner?.getAttribute("data-message-id");
  if (innerId && innerId.trim()) return innerId.trim();
  return `chatgpt-${idx}`;
}

const ADAPTER_DIAG_BUILD = "chatgpt-diag-2026-12-23";

interface TierDefinition {
  name: string;
  rawCount: number;
  nodes: Element[];
  allowWelcomeText: boolean;
}

interface TierDiagnostic {
  tier: string;
  raw: number;
  filtered: number;
  extracted: number;
}

function collectSafeDomStats(doc: Document, scope: Element | Document) {
  const mainCount = doc.querySelectorAll("main").length;
  const isElementScope = scope !== doc;
  const safeCount = (selector: string): number => {
    try {
      return scope.querySelectorAll(selector).length;
    } catch {
      return -1;
    }
  };

  // Collect only attribute *names* (never values or text content) for schema diagnosis.
  const dataAttrNames = new Set<string>();
  const customTagNames = new Set<string>();
  let shadowHostCount = 0;

  try {
    const allEls = Array.from(scope.querySelectorAll("*"));
    const sampleLimit = Math.min(allEls.length, 4000);
    for (let i = 0; i < sampleLimit; i++) {
      const el = allEls[i];
      const tag = el.tagName.toLowerCase();
      if (tag.includes("-") && customTagNames.size < 20) {
        customTagNames.add(tag);
      }
      if ((el as Element & { shadowRoot?: ShadowRoot | null }).shadowRoot) {
        shadowHostCount += 1;
      }
      const attrs = (el as Element & { attributes?: ArrayLike<{ name: string }> }).attributes;
      if (attrs && dataAttrNames.size < 30) {
        for (let j = 0; j < attrs.length; j++) {
          const name = attrs[j].name;
          if (name.startsWith("data-") && dataAttrNames.size < 30) {
            dataAttrNames.add(name);
          }
        }
      }
    }
  } catch {
    // Ignore mock DOMs without full Element APIs
  }

  return {
    mainCount,
    scopeTag: isElementScope ? (scope as Element).tagName.toLowerCase() : "document",
    totalElementsInScope: safeCount("*"),
    articleCount: safeCount("article"),
    sectionCount: safeCount("section"),
    headingCount: safeCount("h1, h2, h3, h4, h5, h6"),
    preCount: safeCount("pre"),
    formCount: safeCount("form"),
    iframeCount: safeCount("iframe"),
    shadowHostCount,
    attrCounts: {
      dataMessageAuthorRole: safeCount("[data-message-author-role]"),
      dataTurn: safeCount("[data-turn]"),
      dataTurnId: safeCount("[data-turn-id]"),
      dataConversationTurnTestId: safeCount("[data-testid^='conversation-turn-']"),
      dataMessageId: safeCount("[data-message-id]"),
      dataMessageContent: safeCount("[data-message-content]"),
      roleArticle: safeCount("[role='article']"),
      markdownClass: safeCount(".markdown"),
      anyDataTestId: safeCount("[data-testid]"),
    },
    dataAttrNames: Array.from(dataAttrNames).sort(),
    customTagNames: Array.from(customTagNames).sort(),
  };
}

export class ChatGPTAdapter implements PlatformAdapter {
  readonly id = "chatgpt" as const;
  readonly displayName = "ChatGPT";
  readonly domains = ["chatgpt.com", "chat.openai.com"] as const;

  matchesUrl(url: string): boolean {
    return hostnameMatches(url, this.domains);
  }

  private extractConversationId(url: string): string | null {
    const m = url.match(/\/(?:c|share)\/([a-zA-Z0-9_-]{8,})/);
    return m ? m[1] : null;
  }

  private extractTitle(doc: Document): string {
    const cleanedDocTitle = cleanTitle(doc.title, /\s*[-|–—]\s*ChatGPT$/i, "");
    if (cleanedDocTitle && !GENERIC_TITLE_RE.test(cleanedDocTitle)) {
      return cleanedDocTitle;
    }

    const activeNavTitle = doc.querySelector("nav a[aria-current='page'], nav [aria-selected='true']");
    const navText = cleanTitle(activeNavTitle?.textContent, /\s*[-|–—]\s*ChatGPT$/i, "");
    if (navText && !GENERIC_TITLE_RE.test(navText)) {
      return navText;
    }

    const headerHeading = doc.querySelector("header h1");
    const headerText = cleanTitle(headerHeading?.textContent, /\s*[-|–—]\s*ChatGPT$/i, "");
    if (headerText && !GENERIC_TITLE_RE.test(headerText) && !getSpeakerFromHeading(headerHeading!)) {
      return headerText;
    }

    return "ChatGPT Conversation";
  }

  private extractFromCandidates(
    candidates: Element[],
    attachmentsOut: ArchiveAttachmentRef[],
    allowWelcomeText = true
  ): RawExtractedMessage[] {
    const messages: RawExtractedMessage[] = [];
    const attachments: ArchiveAttachmentRef[] = [];
    const ids = new Set<string>();

    candidates.forEach((node, idx) => {
      const contentRoot = node.hasAttribute("data-accepted-prompt-id") ? node :
        node.querySelector("[data-user-message-bubble], [data-response-body]") ||
        node.querySelector("[data-message-content], [data-user-message], [data-testid='message-content'], .markdown") ||
        node;
      const baseId = getMessageId(node, idx).slice(0, 110);
      let msgId = baseId;
      for (let suffix = 2; ids.has(msgId); suffix++) msgId = baseId + "-" + suffix;
      let blocks = extractBlocksFromElement(contentRoot, attachments, msgId, {
        richText: true,
        shouldSkipElement: shouldSkipChatGPTElement,
      });
      if (node.hasAttribute("data-accepted-prompt-id")) {
        // ChatGPT places prompt images inside viewer buttons, outside the text bubble.
        // Keep a reference only. The src often contains an expiring signed URL.
        const thumbnails = Array.from(node.querySelectorAll("img[aria-hidden='true'], button img"));
        const images = thumbnails.map((image, index) => {
          const label = (image.getAttribute("alt")?.trim() || "Image attachment").slice(0, 120);
          attachments.push({
            attachment_id: msgId + "-image-" + index, kind: "image", filename: label,
            archived: false, reference_url: null, reason: "ChatGPT thumbnail reference only.",
          });
          return { type: "image_ref" as const, text: "[Image: " + label + "]", language: "", label };
        });
        blocks.unshift(...images);
      }
      if (blocks.length === 0 && contentRoot !== node && !node.hasAttribute("data-chatgpt-assistant-response")) {
        blocks = extractBlocksFromElement(node, attachments, msgId, {
          richText: true,
          shouldSkipElement: shouldSkipChatGPTElement,
        });
      }
      if (blocks.length === 0) return;

      if (!allowWelcomeText) {
        const combined = blocks.map((b) => b.text).join(" ").replace(/\s+/g, " ").trim();
        if (!combined || WELCOME_TEXT_RE.test(combined)) return;
      }

      const role = inferRole(node);
      ids.add(msgId);
      messages.push({ messageId: msgId, role, blocks });
    });

    if (messages.length > 0) {
      attachmentsOut.push(...attachments);
    }
    return messages;
  }

  private getCandidateTiers(scope: Element | Document, mainRoot: Element | null): TierDefinition[] {
    // A single virtualized turn can contain BOTH a prompt and its answer.
    // Query the two leaves together so the browser preserves source order.
    const transcript = Array.from(scope.querySelectorAll(
      "[data-user-message-bubble], [data-chatgpt-assistant-response], [data-final-response], " +
      "[data-turn-response] [data-response-body], [data-turn-transcript] [data-dil-response], " +
      "[data-turn-transcript] [data-accepted-prompt-id], [data-message-author-role]"
    ));
    const live = transcript.some(el => !el.hasAttribute("data-message-author-role"));
    const rawAuthorRole = Array.from(scope.querySelectorAll("[data-message-author-role]"));
    const rawTurn = Array.from(scope.querySelectorAll("[data-turn]"));
    const rawConvTurnTestId = Array.from(
      scope.querySelectorAll("[data-testid^='conversation-turn-']")
    );
    const headingContainers = findHeadingTurnContainers(scope, mainRoot);
    const rawMessageTestId = Array.from(
      scope.querySelectorAll(
        "[data-testid='user-message'], [data-testid='assistant-message'], [data-testid='message']"
      )
    );
    const rawMessageId = Array.from(scope.querySelectorAll("[data-message-id]"));
    const rawArticles = Array.from(scope.querySelectorAll("article, [role='article']"));
    const rawSections = Array.from(scope.querySelectorAll("section"));

    return [
      {
        name: "chatgpt-transcript",
        rawCount: transcript.length,
        nodes: live ? filterOutermost(transcript.filter(el => !isInsideChrome(el))) : [],
        allowWelcomeText: true,
      },
      {
        name: "data-message-author-role",
        rawCount: rawAuthorRole.length,
        nodes: filterOutermost(rawAuthorRole.filter((el) => !isInsideChrome(el, true))),
        allowWelcomeText: true,
      },
      {
        name: "data-turn",
        rawCount: rawTurn.length,
        nodes: filterOutermost(rawTurn.filter((el) => !isInsideChrome(el, true))),
        allowWelcomeText: true,
      },
      {
        name: "conversation-turn-testid",
        rawCount: rawConvTurnTestId.length,
        nodes: filterOutermost(rawConvTurnTestId.filter((el) => !isInsideChrome(el, true))),
        allowWelcomeText: true,
      },
      {
        name: "speaker-heading",
        rawCount: headingContainers.length,
        nodes: headingContainers,
        allowWelcomeText: true,
      },
      {
        name: "message-testid",
        rawCount: rawMessageTestId.length,
        nodes: filterOutermost(rawMessageTestId.filter((el) => !isInsideChrome(el, true))),
        allowWelcomeText: true,
      },
      {
        name: "data-message-id",
        rawCount: rawMessageId.length,
        nodes: filterOutermost(rawMessageId.filter((el) => !isInsideChrome(el, true))),
        allowWelcomeText: true,
      },
      {
        name: "article",
        rawCount: rawArticles.length,
        nodes: filterInnermost(
          rawArticles.filter((el) => !isInsideChrome(el, false) && !containsComposer(el))
        ),
        allowWelcomeText: false,
      },
      {
        name: "section",
        rawCount: rawSections.length,
        nodes: filterInnermost(
          rawSections.filter((el) => !isInsideChrome(el, false) && !containsComposer(el))
        ),
        allowWelcomeText: false,
      },
    ];
  }

  extractConversation(doc: Document, url: string, viewportOnly = false): RawExtractedConversation {
    const warnings: string[] = [];
    const attachments: ArchiveAttachmentRef[] = [];
    let messages: RawExtractedMessage[] = [];
    let matchedTier: string | null = null;
    const tierDiagnostics: TierDiagnostic[] = [];

    const mainRoot = doc.querySelector("main") || doc.querySelector("[role='main']");
    const scope: Element | Document = mainRoot ?? doc;

    const viewport = viewportOnly ? scope.querySelector(".thread-scroll-container")?.getBoundingClientRect() : null;
    const inView = (el: Element) => {
      if (!viewport) return true;
      const box = el.closest("[data-virtualized-turn]")?.getBoundingClientRect();
      return !box || (box.bottom > viewport.top && box.top < viewport.bottom);
    };
    for (const tier of this.getCandidateTiers(scope, mainRoot)) {
      if (viewport) tier.nodes = tier.nodes.filter(inView);
      if (tier.nodes.length === 0) {
        tierDiagnostics.push({
          tier: tier.name,
          raw: tier.rawCount,
          filtered: 0,
          extracted: 0,
        });
        continue;
      }
      const extracted = this.extractFromCandidates(tier.nodes, attachments, tier.allowWelcomeText);
      tierDiagnostics.push({
        tier: tier.name,
        raw: tier.rawCount,
        filtered: tier.nodes.length,
        extracted: extracted.length,
      });
      if (!tier.allowWelcomeText && !extracted.some(m => m.role !== "unknown")) continue;
      if (extracted.length > 0) {
        messages = extracted;
        matchedTier = tier.name;
        break;
      }
    }

    const isStreaming = Boolean(
      doc.querySelector(
        "[data-turn-transcript] [data-streaming='true'], .result-streaming, button[data-testid='stop-button'], button[aria-label*='Stop'], [data-is-streaming='true']"
      )
    );
    const virtualTurns = Array.from(scope.querySelectorAll("[data-virtualized-turn]")).filter(inView);
    const roles = Array.from(scope.querySelectorAll("[data-conversation-role]"))
      .filter(el => inView(el) && !isInsideChrome(el))
      .map(el => normalizeRoleValue(el.getAttribute("data-conversation-role")))
      .filter(role => role === "user" || role === "assistant");
    const partial = virtualTurns.some(turn => !turn.querySelector("[data-turn-transcript]")) ||
      (matchedTier === "chatgpt-transcript" && (
        messages[0]?.role === "assistant" || roles.some((role, index) => messages[index]?.role !== role) ||
        Array.from(scope.querySelectorAll("[data-accepted-prompt-id] [data-loading-indicator]")).some(inView)
      ));
    if (partial && messages.length) warnings.push("Some turns are not loaded. Scroll through the chat and re-capture.");
    if (messages.length === 0) {
      warnings.push("No ChatGPT message elements detected on the active page.");
    }

    if (typeof console !== "undefined" && typeof console.info === "function") {
      const diag: Record<string, unknown> = {
        build: ADAPTER_DIAG_BUILD,
        matchedTier,
        messageCount: messages.length,
        isStreaming,
        tiers: tierDiagnostics,
      };
      if (messages.length === 0) {
        diag.domStats = collectSafeDomStats(doc, scope);
      }
      console.info("[NEXUS Chat Archive][chatgpt]", diag);
    }

    return {
      platform: this.id,
      title: this.extractTitle(doc),
      sourceUrl: url,
      sourceConversationId: this.extractConversationId(url),
      messages,
      attachments,
      captureStatus: messages.length === 0 ? "incomplete" : isStreaming ? "streaming" : partial ? "partial" : "complete",
      warnings,
    };
  }
}
