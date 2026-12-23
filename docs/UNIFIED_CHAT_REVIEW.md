# Unified chat review

The review covered the backend API, SQLite migrations, chat archive, retrieval, browser extension, dashboard, Obsidian plugin and CI. Earlier audit reports describe older working trees. Follow the [current setup instructions](../README.md#unified-chat).

## What changed

- Previously only the delivery queue held browser messages before Markdown sync. The backend now retains the latest snapshot for recall and rejects stale captures. Deleted archives require explicit recapture. The updated Obsidian plugin includes the revision when acknowledging delivery.
- The dashboard, popup and Obsidian can use the same authenticated history. Automatic answers run in a separate NEXUS thread per archive. A revised provider response alone does not trigger a second answer to the same question.
- Summaries contain selected sentences from saved turns. History results are separate from note evidence. Optional local synthesis falls back to extracts. The backend omits raw query text from retrieval decision logs.
- The extension now checks an already rendered page, separates capture fingerprints by destination and vault, and retains failed retries. The dashboard resets when switching vaults. CI now covers the extension.

## Verification

| Area | Result |
|---|---|
| Backend | 63 passed, one Windows symlink privilege skip. Ruff passed. |
| Database | SQLite upgrade, downgrade to base and second upgrade passed on a disposable database. Project database backed up and upgraded with unchanged archive count and successful integrity check. |
| Browser extension | 20 fixture and unit tests passed. Type checking and build passed. |
| Obsidian | 13 tests passed. Type checking and production build passed. |
| Dashboard | Type checking and Vite production build passed. No dashboard browser suite was present. |

## Remaining risks and checks

1. Test all four signed-in provider tabs on the target browser. Confirm a new prompt, streamed response, reload, edited response and offline retry. The extension depends on rendered page markup. A partial snapshot can replace a longer conversation. It cannot guarantee a record of every send.
2. Verify the chosen local model on representative prompts. Tests simulated Ollama success and connection failure. No comparison of answer quality was performed. A model call can extend a database write transaction, which matters for concurrent SQLite users.
3. Load-test large vaults before increasing recall limits. Summaries scan up to 50 recent archive snapshots and 200 recent NEXUS messages. They use word overlap and can miss paraphrases and older decisions. Offline storage is bounded to 100 snapshots and browser storage quotas.
4. Test the installed Obsidian plugin and dashboard against the restarted backend. Confirm the selected vault, extension permissions, token expiry and deletion behavior. Acknowledgements from older clients omit revision checks. Deleting an archive does not erase independently saved copies.
5. Docker deployment, external vector stores, live provider sessions and a live Ollama instance were outside the executed checks. No claim of exhaustive defect coverage is implied.
