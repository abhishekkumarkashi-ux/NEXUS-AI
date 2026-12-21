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
  extractConversation(doc: Document, url: string): RawExtractedConversation;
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

export function extractBlocksFromElement(
  root: Element,
  attachmentsOut: ArchiveAttachmentRef[],
  msgPrefix: string
): ContentBlock[] {
  const blocks: ContentBlock[] = [];
  const textBuffer: string[] = [];

  const flushText = () => {
    const joined = textBuffer.join("\n").replace(/\n{3,}/g, "\n\n").trim();
    if (joined) {
      blocks.push({ type: "text", text: joined, language: "" });
    }
    textBuffer.length = 0;
  };

  const walk = (node: Node) => {
    if (node.nodeType === 3) {
      const txt = node.textContent ?? "";
      if (txt.trim()) textBuffer.push(txt.trimEnd());
      return;
    }
    if (node.nodeType !== 1) return;
    const el = node as Element;
    const tag = el.tagName.toLowerCase();

    if (tag === "script" || tag === "style" || tag === "button" || tag === "svg") return;

    if (tag === "pre") {
      flushText();
      const codeEl = el.querySelector("code") || el;
      const codeText = (codeEl.textContent ?? "").replace(/\r\n/g, "\n").trimEnd();
      if (codeText.trim()) {
        blocks.push({
          type: "code",
          text: codeText,
          language: extractLanguageFromCodeEl(codeEl),
        });
      }
      return;
    }

    if (tag === "img") {
      flushText();
      const src = el.getAttribute("src") || "";
      const alt = el.getAttribute("alt") || "Image attachment";
      const safeRef = src.startsWith("http://") || src.startsWith("https://") ? src : null;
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

    if (tag === "p" || tag === "li" || tag === "div" || tag === "h1" || tag === "h2" || tag === "h3" || tag === "h4" || tag === "blockquote") {
      if (tag === "li") textBuffer.push("- ");
      Array.from(el.childNodes).forEach(walk);
      textBuffer.push("\n");
      return;
    }

    Array.from(el.childNodes).forEach(walk);
  };

  walk(root);
  flushText();

  if (blocks.length === 0) {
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
