import type { PendingArchiveItem } from "./types";

const INVALID_FILENAME_RE = /[\\/:*?"<>|#^\[\]]+/g;

export function sanitizeArchiveFilename(title: string): string {
  const cleaned = title
    .replace(INVALID_FILENAME_RE, "-")
    .replace(/\s+/g, " ")
    .replace(/^[.\s-]+|[.\s-]+$/g, "")
    .slice(0, 90);
  return cleaned || "Untitled Conversation";
}

function escapeYaml(value: string): string {
  return JSON.stringify(value);
}

function roleHeading(role: string): string {
  switch (role) {
    case "user":
      return "### User";
    case "assistant":
      return "### Assistant";
    case "system":
      return "### System";
    case "tool":
      return "### Tool";
    default:
      return "### Unknown";
  }
}

const PERSONAL_NOTES = "\n<!-- nexus-personal-notes -->\n";

export function archiveFolder(base: string, item: PendingArchiveItem): string {
  const month = /^(\d{4})-(0[1-9]|1[0-2])-/.exec(item.captured_at);
  const platform = item.platform_folder || item.platform;
  return [base, platform, ...(month ? [month[1], month[2]] : [])].join("/");
}

export function renderArchiveMarkdown(item: PendingArchiveItem, previous = ""): string {
  const p = item.payload;
  const tags = ["nexus/chat-archive", `source/${item.platform}`];
  const fmLines = [
    "---",
    `title: ${escapeYaml(item.title)}`,
    `source: ${escapeYaml(item.platform)}`,
  ];
  if (item.source_conversation_id) {
    fmLines.push(`source_conversation_id: ${escapeYaml(item.source_conversation_id)}`);
  }
  if (item.source_url) {
    fmLines.push(`source_url: ${escapeYaml(item.source_url)}`);
  }
  fmLines.push(
    `captured_at: ${escapeYaml(item.captured_at)}`,
    `updated_at: ${escapeYaml(item.updated_at)}`,
    `capture_status: ${escapeYaml(item.capture_status)}`,
    `message_count: ${item.message_count}`,
    `revision: ${item.revision}`,
    `nexus_archive_id: ${escapeYaml(item.archive_id)}`,
    `tags: [${tags.map(escapeYaml).join(", ")}]`,
    "---",
    ""
  );

  const bodyLines: string[] = [`# ${item.title}`, ""];
  if (item.source_url) {
    bodyLines.push(`> Source: [${p.platform_display_name || item.platform}](${item.source_url})`, "");
  }

  // Older servers may return only the transcript. Keep their recap local.
  const summary = p.summary ?? p.messages.filter(m => m.role === "assistant")
    .map(m => m.blocks.find(b => b.type === "text" && b.text.trim())?.text.trim() ?? "")
    .filter(Boolean).slice(-3).map(text => text.split(/(?<=[.!?])\s+|\n/)[0].slice(0, 300));
  if (summary.length) {
    bodyLines.push("## Summary", "");
    for (const line of summary) bodyLines.push("- " + line.replace(/\s+/g, " ").trim());
    bodyLines.push("");
  }

  const questions = p.messages.filter(m => m.role === "user")
    .map(m => m.blocks.filter(b => b.type === "text").map(b => b.text).join(" ").trim())
    .filter(Boolean).slice(-3);
  if (questions.length) {
    bodyLines.push("## Recent questions", "");
    for (const question of questions) {
      bodyLines.push("- " + question.replace(/\s+/g, " ").slice(0, 200));
    }
    bodyLines.push("");
  }
  bodyLines.push("## Conversation", "");
  for (const msg of p.messages) {
    const heading = roleHeading(msg.role);
    bodyLines.push(heading);
    if (msg.timestamp) {
      bodyLines.push(`_${msg.timestamp}_`);
    }
    bodyLines.push("");
    for (const block of msg.blocks) {
      if (block.type === "code") {
        const fence = block.text.includes("```") ? "````" : "```";
        bodyLines.push(`${fence}${block.language || ""}`, block.text, fence, "");
      } else if (block.type === "image_ref") {
        const label = block.label || "Image";
        bodyLines.push(
          block.reference_url
            ? `![${label}](${block.reference_url}) *(reference only — binary not downloaded)*`
            : `> [Unarchived Image: ${label}]`,
          ""
        );
      } else if (block.type === "file_ref") {
        bodyLines.push(`> [Attachment Reference: ${block.label || block.text || "File"}]`, "");
      } else if (block.type === "unsupported") {
        bodyLines.push(`> [Unsupported content preserved: ${block.label || block.text}]`, "");
      } else {
        bodyLines.push(block.text, "");
      }
    }
  }

  const unarchivedAttachments = (p.attachments || []).filter((a) => !a.archived);
  if (unarchivedAttachments.length > 0) {
    bodyLines.push("---", "", "## Attachments Not Archived Locally", "");
    for (const att of unarchivedAttachments) {
      bodyLines.push(
        `- **${att.filename}** (${att.kind})${att.reason ? ` — ${att.reason}` : ""}`
      );
    }
    bodyLines.push("");
  }

  const boundary = previous.lastIndexOf(PERSONAL_NOTES);
  const personal = boundary >= 0 ? previous.slice(boundary + PERSONAL_NOTES.length) : "## My notes\n\n";
  return fmLines.join("\n") + bodyLines.join("\n").trimEnd() + "\n" + PERSONAL_NOTES + personal;
}

export function extractArchiveIdFromFrontmatter(content: string): string | null {
  const fmMatch = content.match(/^\uFEFF?---\r?\n([\s\S]*?)\r?\n---/);
  if (!fmMatch) return null;
  const idMatch = fmMatch[1].match(/^nexus_archive_id:\s*["']?([^"'\r\n]+)["']?\s*$/m);
  return idMatch ? idMatch[1].trim() : null;
}

/**
 * Determine a safe vault-relative Markdown path that:
 * 1. Reuses the existing file if its frontmatter `nexus_archive_id` matches.
 * 2. Never overwrites an unrelated user-created note on filename collision.
 */
export function resolveSafeArchivePath(
  baseFolder: string,
  platformFolder: string,
  title: string,
  archiveId: string,
  readExisting: (path: string) => string | null
): string {
  const cleanBase = baseFolder.replace(/^\/+|\/+$/g, "") || "NEXUS AI/Chat Archive";
  const cleanPlat = platformFolder.replace(/^\/+|\/+$/g, "") || "Unknown";
  const safeName = sanitizeArchiveFilename(title);
  const shortId = archiveId.slice(-8);

  const primary = `${cleanBase}/${cleanPlat}/${safeName}.md`;
  const primaryContent = readExisting(primary);
  if (primaryContent === null) return primary;
  if (extractArchiveIdFromFrontmatter(primaryContent) === archiveId) return primary;

  const disambiguated = `${cleanBase}/${cleanPlat}/${safeName} (${shortId}).md`;
  const disambContent = readExisting(disambiguated);
  if (disambContent === null) return disambiguated;
  if (extractArchiveIdFromFrontmatter(disambContent) === archiveId) return disambiguated;

  let counter = 2;
  while (counter < 100) {
    const candidate = `${cleanBase}/${cleanPlat}/${safeName} (${shortId}-${counter}).md`;
    const existing = readExisting(candidate);
    if (existing === null || extractArchiveIdFromFrontmatter(existing) === archiveId) {
      return candidate;
    }
    counter += 1;
  }
  throw new Error("No available archive filename.");
}

export function buildArchiveIndexMarkdown(
  entries: { title: string; platformFolder: string; path: string; updatedAt: string }[]
): string {
  const sorted = [...entries].sort((a, b) => b.updatedAt.localeCompare(a.updatedAt));
  const lines = [
    "---",
    'title: "Chat Archive Index"',
    'tags: ["nexus/chat-archive", "nexus/index"]',
    "---",
    "",
    "# NEXUS AI — Chat Archive Index",
    "",
    `Total archived conversations: **${sorted.length}**`,
    "",
    "| Platform | Conversation | Updated |",
    "|---|---|---|",
  ];
  for (const e of sorted) {
    const linkPath = e.path.replace(/\.md$/i, "");
    lines.push(`| ${e.platformFolder} | [[${linkPath}\\|${e.title}]] | ${e.updatedAt.slice(0, 10)} |`);
  }
  return lines.join("\n") + "\n";
}
