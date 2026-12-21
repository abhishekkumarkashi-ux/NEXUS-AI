# NEXUS AI — User Guide

## 1. Starting the Backend
```powershell
.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```
API docs are available at `http://127.0.0.1:8000/docs`.

## 2. Starting the Web Dashboard
```powershell
Set-Location dashboard
npm run dev
```
Open `http://localhost:5173`, register an account, sign in, and create your first vault (matching your Obsidian vault name).

## 3. Installing the Obsidian Plugin
1. Build the plugin (`cd obsidian-plugin && npm run build`) producing `main.js`.
2. Copy `manifest.json`, `main.js`, and `styles.css` into `<YourVault>/.obsidian/plugins/nexus-ai/`.
3. Enable **NEXUS AI** in Obsidian → Settings → Community Plugins.
4. Enter:
   - **Backend URL**: `http://127.0.0.1:8000`
   - **Vault ID**: UUID from the dashboard / `/api/v1/vaults`
   - **Authentication Token**: JWT from `POST /api/v1/auth/login`
5. Click **Check Health** and open the NEXUS AI sidebar.

## 4. Recommended Workflow
1. Sync your vault notes (automatic via vault listeners or command **Run Incremental Vault Sync** — sync immediately chunks and embeds notes using `local_hash` 384d embeddings).
2. Ask grounded questions in **Knowledge Assistant** or the Obsidian sidebar (**Ask About Current Note** / **Ask About Selected Text**). Answers are assembled deterministically in **Extractive Mode** from verified vault passages with zero generative LLM calls.
3. Extract memories & knowledge graph using the **Agent Center** (`memory` and `knowledge_graph` agents).
4. Review conflicts, knowledge gaps, and consolidations in **Knowledge Health**.
5. Approve or reject proposed agent actions from the **Approval Queue** or Obsidian sidebar.

## 5. Backups & Data Governance
- Create a backup snapshot: `POST /api/v1/admin/backup` (stored in `data/backups/`).
- Export all vault knowledge as JSON: `POST /api/v1/admin/export/{vault_id}`.
- Restore from backup: `POST /api/v1/admin/restore` with `{"filename": "nexus_backup_....db"}`.
- Delete account & wipe vector data: `DELETE /api/v1/admin/account`.
