# NEXUS AI — Universal Chat Archive Guide

Capture conversations from **ChatGPT**, **Google Gemini**, **Anthropic Claude**, and **Microsoft Copilot** and store them as permanent, searchable Markdown documents inside your Obsidian vault — with **zero generative LLM dependencies**.

---

## Architecture Flow

```text
Chatbot website (ChatGPT / Gemini / Claude / Copilot)
    ↓
MV3 Browser Extension adapter (narrow host permissions, no cookies/history)
    ↓
Common normalized conversation schema + SHA-256 fingerprint
    ↓
Authenticated POST /api/v1/chat-archive/capture
    ↓
SQLite chat_archive_items stores history and a temporary delivery queue
    ↓
Obsidian Plugin (GET /pending -> safe write -> sendSyncEvent -> POST /ack)
    ↓
Permanent Markdown in NEXUS AI/Chat Archive/<Platform>/<YYYY>/<MM>/<Title>.md
    (acknowledgement clears the delivery payload and preserves history_json)
    ↓
Existing Sync -> Chunks -> local_hash 384d Vectors -> Hybrid RAG + ExtractiveAnswerEngine
```

---

## 1. Upgrade the Database Schema

```powershell
.\.venv\Scripts\alembic.exe upgrade head
```

Migration `b2c3d4e5f607` adds retained history and backfills pending messages. Earlier acknowledged conversations require import or recapture. The previous migration adds the reversible `chat_archive_items` operational delivery queue table (`a1b2c3d4e5f6`). Existing notes, chunks, memories, graphs, and conversations are untouched.

---

## 2. Build & Load the Browser Extension (Chrome / Edge / Brave / Chromium)

```powershell
cd browser-extension
npm install
npm run typecheck
npm test
npm run build
```

Load into Chrome/Chromium:
1. Open `chrome://extensions` (or `edge://extensions`).
2. Enable **Developer mode** (top right).
3. Click **Load unpacked**.
4. Select `NEXUS-AI\browser-extension\`.
5. Click the **NEXUS AI** extension icon and configure:
   - **Backend URL**: `http://127.0.0.1:8001` (or `http://127.0.0.1:8000` if port `8000` is free)
   - **Vault ID**: Copy from Dashboard → **Settings → Obsidian Plugin Pairing**
   - **Auth Token**: JWT from `POST /api/v1/auth/login`
6. Click **Save Settings**.

### Shared replies and retention

See [Unified chat](../README.md#unified-chat) for summary limits and optional local generation. Turn on **Also answer captured prompts** to save an independent NEXUS reply in Assistant for the latest question in each changed complete snapshot. This also works for manual captures. Deleting a snapshot leaves separate NEXUS conversations and synced notes intact.

### Capture Modes
- **Manual**: Open any conversation on ChatGPT, Gemini, Claude, or Copilot and click **Save to Obsidian** (or **Re-capture** to force an update).
- **Automatic**: Explicitly toggle each platform checkbox in the popup. Global **Pause Auto-Capture** overrides all platforms. Streaming responses wait until complete before saving.
- **Offline Retry**: If the backend is unreachable, captures are stored locally in `chrome.storage.local` and retried via **Retry Queue**.

> **Honest Validation Status**: All 4 platform adapters (`ChatGPT`, `Gemini`, `Claude`, `Microsoft Copilot`) are validated against deterministic DOM fixtures (`browser-extension/tests/extension.test.ts`). **Live real-world browser session validation against authenticated chatbot accounts is pending.**

---

## 3. Configure the Obsidian Plugin

1. Rebuild the plugin if updating:
   ```powershell
   cd obsidian-plugin
   npm run build
   ```
2. Copy `manifest.json`, `main.js`, and `styles.css` into `<YourVault>/.obsidian/plugins/nexus-ai/` and reload Obsidian.
3. In **Settings → NEXUS AI**:
   - **Chat Archive folder**: default `NEXUS AI/Chat Archive`
   - **Auto-pull pending chat archives**: On (polls every 60s when open)
4. Or run manually via command palette (`Ctrl+P`): **`NEXUS AI: Pull Pending Chat Archives`** (or click **Pull Archives** in the sidebar).

Files are written under:
- `NEXUS AI/Chat Archive/ChatGPT/`
- `NEXUS AI/Chat Archive/Gemini/`
- `NEXUS AI/Chat Archive/Claude/`
- `NEXUS AI/Chat Archive/Microsoft Copilot/`
- `NEXUS AI/Chat Archive/Archive Index.md`

The **Summary** section extracts one relevant sentence from up to three recent assistant answers. Code-only or unanswered conversations can have no summary. The complete transcript follows separately. New files use the capture year and month. An existing archive keeps its path when the conversation title changes. Write personal annotations under **My notes** and keep the marker above it intact. Updates replace the generated transcript and preserve this section.

### Using notes in a new chat

1. Configure the same backend and vault in both clients. If either displays **Sign in again**, sign in to NEXUS and update that client's token privately. Click **Save Settings** in Chrome and **Check Health** in Obsidian. Enable automatic note sync and archive pulling.
2. Refresh open provider tabs after reloading the extension. Open a conversation with visible messages. Use **Re-capture** after a rejected upload and check the confirmed message count. Leave Obsidian open for the next pull or use **Pull Archives**.
3. Start **New chat** in the extension for a recap or **New chat with vault history** in Obsidian. Ask about a specific topic from an earlier chat or regular note. Check the cited filenames. A recap uses saved turns. Question retrieval also searches indexed Markdown.
4. The optional dashboard reply is a separate NEXUS answer. To share context with a provider's own chat, review the text and use **Copy for another chat**. Paste only what you intend to share. No vault context is automatically inserted into provider prompts.

Existing unrelated user notes with the same filename are **never overwritten** (identity is verified via frontmatter `nexus_archive_id`).

---

## 4. Import Fallback (Official Exports)

In the Dashboard → **Chat Archive → Import Official Conversation Export**:
- Upload ChatGPT `conversations.json`, Claude export JSON, or normalized generic JSON (max 20 MB).
- Click **Preview** to inspect parsed titles, message counts, and duplicates before queueing.
- Click **Queue for Obsidian** to send through the same deduplication and Obsidian delivery pipeline.

---

## 5. Retrieve Conversations via Hybrid RAG

Once the plugin writes and syncs an archive file, ask in **Knowledge Assistant** or Obsidian sidebar:
> `"Find my earlier discussion about Python CSV merging."`

NEXUS retrieves matching passages using `local_hash` + `BM25Okapi` + RRF (`k=60`) and returns deterministic extractive excerpts with verified citations pointing to `NEXUS AI/Chat Archive/<Platform>/<YYYY>/<MM>/<Title>.md`.

---

## 6. Known Limitations

- Live DOM structures on chatbot websites change periodically; real-browser verification against active ChatGPT/Gemini/Claude/Copilot accounts is pending. Use the official JSON **Import Fallback** whenever DOM capture is incomplete.
- External image/file attachments are preserved as descriptive Markdown placeholders/references and are not automatically downloaded.
- Backend `pending_payload_json` is cleared upon Obsidian acknowledgment; to re-write an already acknowledged conversation after deleting the local file, click **Re-capture** in the extension.
