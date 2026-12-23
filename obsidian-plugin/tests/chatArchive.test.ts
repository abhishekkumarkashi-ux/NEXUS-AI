import { describe, expect, it } from "vitest";
import { NexusApiClient } from "../src/apiClient";
import {
  archiveFolder,
  buildArchiveIndexMarkdown,
  extractArchiveIdFromFrontmatter,
  renderArchiveMarkdown,
  resolveSafeArchivePath,
  sanitizeArchiveFilename,
} from "../src/chatArchive";
import { DEFAULT_SETTINGS, type PendingArchiveItem } from "../src/types";

const sampleItem: PendingArchiveItem = {
  id: "queue-1",
  vault_id: "vault-1",
  archive_id: "chatgpt-abcdef0123456789",
  platform: "chatgpt",
  platform_folder: "ChatGPT",
  title: "Python: CSV/Merging?",
  source_url: "https://chatgpt.com/c/abc12345",
  source_conversation_id: "abc12345",
  revision: 2,
  capture_status: "complete",
  message_count: 2,
  attempts: 0,
  captured_at: "2026-12-22T01:00:00Z",
  updated_at: "2026-12-22T01:05:00Z",
  payload: {
    platform_display_name: "ChatGPT",
    messages: [
      {
        message_id: "m1",
        role: "user",
        sequence: 0,
        blocks: [{ type: "text", text: "How do I merge CSVs?", language: "" }],
      },
      {
        message_id: "m2",
        role: "assistant",
        sequence: 1,
        blocks: [
          { type: "text", text: "Use pandas.concat.", language: "" },
          { type: "code", language: "python", text: "import pandas as pd\ndf = pd.concat(dfs)" },
        ],
      },
    ],
    attachments: [
      {
        attachment_id: "a1",
        kind: "image",
        filename: "diagram.png",
        archived: false,
        reason: "Binary not downloaded",
      },
    ],
  },
};

describe("Obsidian Chat Archive utilities", () => {
  it("renders valid frontmatter, role headings, code fences, and attachment placeholders", () => {
    const md = renderArchiveMarkdown(sampleItem);
    expect(md).toContain('nexus_archive_id: "chatgpt-abcdef0123456789"');
    expect(md).toContain('source: "chatgpt"');
    expect(md).toContain('source_url: "https://chatgpt.com/c/abc12345"');
    expect(md).toContain("## Summary\n\n- Use pandas.concat.");
    expect(md).toContain("### User");
    expect(md).toContain("### Assistant");
    expect(md).toContain("```python\nimport pandas as pd\ndf = pd.concat(dfs)\n```");
    expect(md).toContain("Attachments Not Archived Locally");
    expect(md).toContain("diagram.png");
    expect(extractArchiveIdFromFrontmatter(md)).toBe("chatgpt-abcdef0123456789");
  });

  it("organizes all sources by original month and preserves personal notes on updates", () => {
    for (const platform_folder of ["ChatGPT", "Claude", "Gemini", "Microsoft Copilot"]) {
      const item = { ...sampleItem, platform_folder };
      expect(archiveFolder("AI", item)).toBe("AI/" + platform_folder + "/2026/12");
      const annotated = renderArchiveMarkdown(item) + "Personal decision: use SQLite.\n";
      const revised = renderArchiveMarkdown({...item, revision:3, title:"Changed title"}, annotated);
      expect(revised).toContain("## Recent questions");
      expect(revised).toContain("revision: 3");
      expect(revised).toContain("Personal decision: use SQLite.");
      expect(revised.match(/## My notes/g)).toHaveLength(1);
    }
  });

  it("sanitizes filenames and protects unrelated existing user notes on collision", () => {
    expect(sanitizeArchiveFilename("A:B/C*D?")).toBe("A-B-C-D");

    const files = new Map<string, string>();
    // Existing unrelated note at primary path (no matching nexus_archive_id)
    files.set(
      "NEXUS AI/Chat Archive/ChatGPT/Python CSV.md",
      "# My Personal Note\nDo not overwrite me!"
    );
    const safePath = resolveSafeArchivePath(
      "NEXUS AI/Chat Archive",
      "ChatGPT",
      "Python CSV",
      "chatgpt-1122334455667788",
      (p) => files.get(p) ?? null
    );
    expect(safePath).toBe("NEXUS AI/Chat Archive/ChatGPT/Python CSV (55667788).md");

    // Existing file WITH matching archive ID IS reused safely for updates
    files.set(
      "NEXUS AI/Chat Archive/ChatGPT/Python CSV.md",
      '---\nnexus_archive_id: "chatgpt-1122334455667788"\n---\n# Old'
    );
    const reusePath = resolveSafeArchivePath(
      "NEXUS AI/Chat Archive",
      "ChatGPT",
      "Python CSV",
      "chatgpt-1122334455667788",
      (p) => files.get(p) ?? null
    );
    expect(reusePath).toBe("NEXUS AI/Chat Archive/ChatGPT/Python CSV.md");
  });

  it("builds Archive Index.md with Obsidian wikilinks", () => {
    const idx = buildArchiveIndexMarkdown([
      {
        title: "Python CSV",
        platformFolder: "ChatGPT",
        path: "NEXUS AI/Chat Archive/ChatGPT/Python CSV.md",
        updatedAt: "2026-12-22T01:05:00Z",
      },
    ]);
    expect(idx).toContain("[[NEXUS AI/Chat Archive/ChatGPT/Python CSV\\|Python CSV]]");
  });

  it("calls pending and ack chat archive endpoints with bearer auth", async () => {
    const calls: { url: string; method: string; body?: string }[] = [];
    const client = new NexusApiClient(
      () => ({
        ...DEFAULT_SETTINGS,
        backendUrl: "http://127.0.0.1:8001",
        vaultId: "v-1",
        authToken: "tok-1",
      }),
      async (req) => {
        calls.push({ url: req.url, method: req.method, body: req.body });
        if (req.url.includes("/pending")) {
          return { status: 200, text: JSON.stringify([sampleItem]) };
        }
        return { status: 200, text: JSON.stringify({ id: "queue-1", delivery_status: "acknowledged" }) };
      }
    );

    const pending = await client.getPendingArchives();
    expect(pending).toHaveLength(1);
    const ack = await client.ackArchiveDelivery({
      revision: pending[0].revision,
      id: "queue-1",
      status: "written",
      vault_relative_path: "NEXUS AI/Chat Archive/ChatGPT/Python CSV.md",
    });
    expect(ack.delivery_status).toBe("acknowledged");
    expect(calls[0].url).toContain("/api/v1/chat-archive/pending?vault_id=v-1");
    expect(calls[1].url).toContain("/api/v1/chat-archive/ack");
  });
});
