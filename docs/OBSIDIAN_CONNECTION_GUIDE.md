# NEXUS AI — Obsidian Plugin Connection Guide (Windows)

> Connect an existing Obsidian vault to your running NEXUS AI backend safely. The plugin never silently overwrites your Markdown notes, YAML frontmatter, or wikilinks.

---

## 1. Build the Plugin

```powershell
cd obsidian-plugin
npm ci
npm run typecheck
npm test
npm run build
```

This produces `obsidian-plugin\main.js` (gitignored).

---

## 2. Install into Your Obsidian Vault

Choose your vault root folder (for example, `C:\Users\<You>\Documents\MyVault` or the included `demo-vault` for safe testing).

Create the plugin folder and copy **only** the three plugin files:

```powershell
$vaultPath = "C:\path\to\your\test-vault"
$dest = Join-Path $vaultPath ".obsidian\plugins\nexus-ai"
New-Item -ItemType Directory -Force -Path $dest | Out-Null
Copy-Item "obsidian-plugin\manifest.json", "obsidian-plugin\main.js", "obsidian-plugin\styles.css" -Destination $dest -Force
```

In Obsidian:
1. Open **Settings → Community plugins**.
2. Turn off **Restricted mode** (if enabled).
3. Click **Reload plugins** (refresh icon).
4. Enable **NEXUS AI**.

---

## 3. Obtain Your Vault ID & JWT Token

1. Start NEXUS AI backend (e.g., on `http://127.0.0.1:8001` if port `8000` is occupied) and the dashboard (`http://localhost:5173`).
2. Register or sign in on the dashboard and create a vault (or select an existing vault).
3. Go to **Settings → Obsidian Plugin Pairing** and click **Copy Vault ID**.
4. Obtain a JWT bearer token from `/api/v1/auth/login` (PowerShell):

```powershell
$login = Invoke-RestMethod -Uri "http://127.0.0.1:8001/api/v1/auth/login" -Method Post -ContentType "application/json" -Body '{"email":"you@example.com","password":"YOUR_PASSWORD"}'
$login.access_token | Set-Clipboard
```

*(Never commit or share your token or `data.json`.)*

---

## 4. Configure the Plugin in Obsidian

Open **Settings → NEXUS AI**:

| Field | Value |
|---|---|
| **Backend URL** | `http://127.0.0.1:8001` (or `http://127.0.0.1:8000` if NEXUS AI runs there) |
| **Vault ID** | UUID copied from dashboard **Settings → Obsidian Plugin Pairing** |
| **Authentication Token** | JWT bearer token from `/api/v1/auth/login` |
| **Auto-sync vault changes** | On (indexes create, modify, rename, and delete events incrementally) |
| **Excluded folders** | `.obsidian, .trash, .git` |

Click **Check Health**:
- The plugin now verifies **both** `status === "ok"` **and** `app === "NEXUS AI"`.
- If another service (like AgentVCS) responds on that port, **Check Health** correctly reports it unreachable instead of giving a false positive.

---

## 5. Run Initial & Incremental Sync

1. Open the command palette (`Ctrl+P`) and run:
   - **`NEXUS AI: Open Sidebar`** — view connection badge, indexed note count, queue count, note versions, chat box, and pending approvals.
   - **`NEXUS AI: Run Incremental Vault Sync`** — indexes all eligible `.md` files whose SHA-256 hash changed since the last sync.
   - **`NEXUS AI: Index Current Note`** — syncs only the active note.
   - **`NEXUS AI: Retry Pending Sync Queue`** — flushes offline-queued events once backend is back online.
2. Editing, renaming, creating, or deleting `.md` notes automatically queues debounced incremental sync events.
3. All AI-generated or agent-proposed edits appear in **Pending Suggestions & Approvals** and require explicit **Approve** / **Reject**.

---

## Verification Scope Note

- Automated build, TypeScript typecheck, Vitest unit/contract tests (including wrong-app identity rejection in `checkHealth()`), and backend sync API integration tests are verified programmatically.
- Live interactive testing inside the Obsidian Desktop GUI (`C:\Program Files\Obsidian\Obsidian.exe`) requires opening a user-chosen vault and completing the pairing steps above; do **not** treat code-level tests as a live Obsidian UI verification.
