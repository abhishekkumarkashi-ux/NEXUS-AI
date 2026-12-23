import type {
  ArchiveAttachmentRef,
  ContentBlock,
  PlatformId,
  RawExtractedConversation,
} from "../types";

export interface PlatformAdapter {
  readonly id: PlatformId;
  readonly displayName: string;
  readonly domains: readonly string[];
  matchesUrl(url: string): boolean;
  extractConversation(doc: Document, url: string, viewportOnly?: boolean): RawExtractedConversation;
}

export function hostnameMatches(url: string, allowedDomains: readonly string[]): boolean {
  try {
    const host = new URL(url).hostname.toLowerCase();
    return allowedDomains.some((d) => host === d || host.endsWith(`.${d}`));
  } catch {
    return false;
  }
}

export function extractLanguageFromCodeEl(codeEl: Element): string {
  const dataLang = codeEl.getAttribute("data-lang") || codeEl.getAttribute("data-language");
  if (dataLang) return dataLang.trim().toLowerCase();
  const cls = codeEl.getAttribute("class") || "";
  const match = cls.match(/\b(?:language|lang)-([a-zA-Z0-9_+#-]+)\b/);
  return match ? match[1].toLowerCase() : "";
}

export interface ExtractBlocksOptions {
  richText?: boolean;
  shouldSkipElement?: (el: Element) => boolean;
}

const SKIPPED_TAGS = new Set([
  "script",
  "style",
  "button",
  "svg",
  "noscript",
  "template",
  "textarea",
  "input",
  "select",
  "form",
  "nav",
]);

const BLOCK_TAGS = new Set([
  "p",
  "li",
  "div",
  "section",
  "article",
  "h1",
  "h2",
  "h3",
  "h4",
  "h5",
  "h6",
  "blockquote",
  "tr",
  "ul",
  "ol",
  "table",
]);

function extractCodeBlockLanguage(preEl: Element, codeEl: Element): string {
  const direct = extractLanguageFromCodeEl(codeEl) || extractLanguageFromCodeEl(preEl);
  if (direct) return direct;

  const firstEl = Array.from(preEl.childNodes).find((n) => n.nodeType === 1) as Element | undefined;
  if (firstEl && firstEl !== codeEl && !firstEl.contains(codeEl)) {
    const label = (firstEl.textContent ?? "")
      .replace(/(?:\s*(?:copy\s*code|copy|edit|run|wrap))+\s*$/i, "")
      .trim()
      .toLowerCase();
    if (/^[a-z][a-z0-9_+#-]{0,19}$/.test(label)) {
      return label;
    }
  }
  return "";
}

export function extractBlocksFromElement(
  root: Element,
  attachmentsOut: ArchiveAttachmentRef[],
  msgPrefix: string,
  options?: ExtractBlocksOptions
): ContentBlock[] {
  const blocks: ContentBlock[] = [];
  let textBuffer = "";
  const shouldSkipElement = options?.shouldSkipElement;

  const pushNewline = () => {
    if (textBuffer.length > 0 && !textBuffer.endsWith("\n")) {
      textBuffer += "\n";
    }
  };

  const flushText = () => {
    const cleaned = textBuffer
      .replace(/[ \t]+\n/g, "\n")
      .replace(/\n[ \t]+/g, "\n")
      .replace(/\n{3,}/g, "\n\n")
      .trim();
    if (cleaned) {
      blocks.push({ type: "text", text: cleaned, language: "" });
    }
    textBuffer = "";
  };

  const appendText = (raw: string) => {
    const collapsed = raw.replace(/\s+/g, " ");
    if (!collapsed) return;
    if (collapsed === " ") {
      if (textBuffer.length > 0 && !/[\s\n]$/.test(textBuffer)) {
        textBuffer += " ";
      }
      return;
    }
    if (textBuffer.length === 0 || textBuffer.endsWith("\n")) {
      textBuffer += collapsed.trimStart();
    } else if (textBuffer.endsWith(" ") && collapsed.startsWith(" ")) {
      textBuffer += collapsed.slice(1);
    } else {
      textBuffer += collapsed;
    }
  };

  const walk = (node: Node) => {
    if (node.nodeType === 3) {
      appendText(node.textContent ?? "");
      return;
    }
    if (node.nodeType !== 1) return;
    const el = node as Element;
    const tag = el.tagName.toLowerCase();

    if (SKIPPED_TAGS.has(tag)) return;
    if (shouldSkipElement?.(el)) return;

    if (tag === "br") {
      textBuffer += "\n";
      return;
    }

    if (options?.richText) {
      if (el.hasAttribute("data-oai-writing-block-surface")) {
        const writing = el.querySelector("[data-markdown-copy-content]");
        if (writing) walk(writing);
        return;
      }
      if (/^h[1-6]$/.test(tag) && el.hasAttribute("data-d-text-flow")) {
        pushNewline();
        textBuffer += "#".repeat(Number(tag[1])) + " ";
      }
      if (tag === "strong" && el.closest?.("[data-dil-response]")) {
        textBuffer += "**";
        Array.from(el.childNodes).forEach(walk);
        textBuffer += "**";
        return;
      }
      if (tag === "math" || el.classList?.contains("katex") || el.hasAttribute("data-math")) {
        const tex = el.querySelector("annotation[encoding='application/x-tex']")?.textContent ||
          el.getAttribute("data-math") || el.getAttribute("alttext") || el.textContent;
        if (tex) appendText("$" + tex.trim() + "$");
        return;
      }
      if (tag === "table") {
        const rows = Array.from(el.querySelectorAll("tr")).map(row =>
          Array.from(row.querySelectorAll("th, td")).map(cell =>
            extractBlocksFromElement(cell, attachmentsOut, msgPrefix, options)
              .map(block => block.text.replace(/\|/g, "\\|").replace(/\n/g, "<br>")).join(" ")
          )
        ).filter(row => row.length);
        if (rows.length) {
          pushNewline();
          rows.splice(1, 0, rows[0].map(() => "---"));
          textBuffer += rows.map(row => "| " + row.join(" | ") + " |").join("\n") + "\n";
        }
        return;
      }
    }

    if (tag === "pre" || (options?.richText && el.hasAttribute("data-code-block"))) {
      flushText();
      const codeEl = el.querySelector("code") || el.querySelector("pre, [contenteditable='false']") || el;
      const codeText = (codeEl.textContent ?? "").replace(/\r\n/g, "\n").trimEnd();
      if (codeText.trim()) {
        blocks.push({
          type: "code",
          text: codeText,
          language: extractCodeBlockLanguage(el, codeEl),
        });
      }
      return;
    }

    if (tag === "img") {
      flushText();
      const src = el.getAttribute("src") || "";
      const alt = el.getAttribute("alt") || "Image attachment";
      const safeRef = options?.richText ? null : src.startsWith("http://") || src.startsWith("https://") ? src : null;
      blocks.push({
        type: "image_ref",
        text: `[Image: ${alt}]`,
        language: "",
        label: alt,
        reference_url: safeRef,
      });
      attachmentsOut.push({
        attachment_id: `${msgPrefix}-img-${attachmentsOut.length}`,
        kind: "image",
        filename: alt.slice(0, 120) || "image",
        reference_url: safeRef,
        archived: false,
        reason: "External image reference preserved; binary download not attempted automatically.",
      });
      return;
    }

    if (el.hasAttribute("data-testid") && el.getAttribute("data-testid")?.includes("attachment")) {
      flushText();
      const label = (el.textContent ?? "").trim() || "Attached file";
      blocks.push({
        type: "file_ref",
        text: `[Attachment: ${label}]`,
        language: "",
        label,
      });
      attachmentsOut.push({
        attachment_id: `${msgPrefix}-file-${attachmentsOut.length}`,
        kind: "file",
        filename: label.slice(0, 120),
        archived: false,
        reason: "File attachment reference preserved.",
      });
      return;
    }

    if (BLOCK_TAGS.has(tag)) {
      if (tag === "li") {
        pushNewline();
        textBuffer += "- ";
      } else if (tag === "p" || tag === "blockquote" || /^h[1-6]$/.test(tag)) {
        pushNewline();
      }
      Array.from(el.childNodes).forEach(walk);
      pushNewline();
      return;
    }

    if (tag === "td" || tag === "th") {
      Array.from(el.childNodes).forEach(walk);
      if (textBuffer.length > 0 && !/[\s\n]$/.test(textBuffer)) {
        textBuffer += " ";
      }
      return;
    }

    Array.from(el.childNodes).forEach(walk);
  };

  walk(root);
  flushText();

  if (blocks.length === 0 && !shouldSkipElement) {
    const fallback = (root.textContent ?? "").trim();
    if (fallback) {
      blocks.push({ type: "text", text: fallback, language: "" });
    }
  }
  return blocks;
}

export function cleanTitle(raw: string | null | undefined, suffixRegex: RegExp, fallback: string): string {
  const cleaned = (raw ?? "").replace(suffixRegex, "").replace(/\s+/g, " ").trim();
  return cleaned || fallback;
}
