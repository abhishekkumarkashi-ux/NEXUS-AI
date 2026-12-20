export interface ParsedMarkdownMetadata {
  frontmatter: Record<string, unknown>;
  tags: string[];
  wikilinks: string[];
}

const FRONTMATTER_RE = /^\ufeff?---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/;
const WIKILINK_RE = /\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]/g;
const INLINE_TAG_RE = /(?:^|\s)#([a-zA-Z][a-zA-Z0-9_/-]*)/g;
const FENCED_CODE_RE = /```[\s\S]*?```/g;

/**
 * Extracts lightweight metadata from Markdown WITHOUT mutating the source text.
 * Preserves YAML frontmatter and user-created wikilinks verbatim.
 */
export function extractMarkdownMetadata(content: string): ParsedMarkdownMetadata {
  const frontmatter: Record<string, unknown> = {};
  const tagSet = new Set<string>();
  let body = content;

  const fmMatch = FRONTMATTER_RE.exec(content);
  if (fmMatch) {
    const rawYaml = fmMatch[1];
    body = content.slice(fmMatch[0].length);
    for (const line of rawYaml.split(/\r?\n/)) {
      const colonIdx = line.indexOf(":");
      if (colonIdx <= 0) continue;
      const key = line.slice(0, colonIdx).trim();
      const rawValue = line.slice(colonIdx + 1).trim();
      if (!key) continue;

      if (rawValue.startsWith("[") && rawValue.endsWith("]")) {
        const items = rawValue
          .slice(1, -1)
          .split(",")
          .map((item) => item.trim().replace(/^["']|["']$/g, ""))
          .filter(Boolean);
        frontmatter[key] = items;
        if (key === "tags" || key === "tag") {
          for (const item of items) tagSet.add(item.replace(/^#/, ""));
        }
      } else {
        const cleanVal = rawValue.replace(/^["']|["']$/g, "");
        frontmatter[key] = cleanVal;
        if ((key === "tags" || key === "tag") && cleanVal) {
          for (const part of cleanVal.split(",")) {
            const t = part.trim().replace(/^#/, "");
            if (t) tagSet.add(t);
          }
        }
      }
    }
  }

  const bodyNoCode = body.replace(FENCED_CODE_RE, "");

  for (const match of bodyNoCode.matchAll(INLINE_TAG_RE)) {
    if (match[1]) tagSet.add(match[1]);
  }

  const wikilinks: string[] = [];
  const seenLinks = new Set<string>();
  for (const match of bodyNoCode.matchAll(WIKILINK_RE)) {
    const target = match[1]?.trim();
    if (target && !seenLinks.has(target)) {
      seenLinks.add(target);
      wikilinks.push(target);
    }
  }

  frontmatter._wikilinks = wikilinks;
  return {
    frontmatter,
    tags: Array.from(tagSet).sort(),
    wikilinks,
  };
}

export async function sha256Hex(content: string): Promise<string> {
  const bytes = new TextEncoder().encode(content);
  const digest = await globalThis.crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

export function isPathExcluded(path: string, excludedFolders: string[]): boolean {
  const normalized = path.replace(/\\/g, "/").replace(/^\/+/, "");
  return excludedFolders.some((folder) => {
    const clean = folder.replace(/\\/g, "/").replace(/^\/+|\/+$/g, "");
    return clean.length > 0 && (normalized === clean || normalized.startsWith(`${clean}/`));
  });
}
