# NEXUS AI — Demo Video Script (~3 Minutes)

1. **0:00 — Problem & Vision**: Explain why plain note folders and stateless RAG chatbots forget context, miss contradictions, and disconnect projects.
2. **0:25 — Local-First Setup**: Show `docker compose up` or `uvicorn` + `http://localhost:5173` dashboard login + `Settings` page showing `PRIVACY_MODE=local_only`.
3. **0:50 — Obsidian Integration**: Open Obsidian with `demo-vault/`, show the **NEXUS AI** plugin sidebar connected, trigger **Sync Vault**, and note that YAML frontmatter and `[[wikilinks]]` remain untouched.
4. **1:20 — Hybrid RAG with Verified Citations**: Ask *"How does Hybrid RAG fuse BM25 and vector search?"* in **AI Assistant** — highlight the `[S1]` citation resolving to `Architecture/Hybrid RAG Engine.md` and ask an unrelated question to show honest insufficient-evidence refusal.
5. **1:50 — Adaptive Memory Engine**: Open **Memory Explorer**, show the 4 memory categories (`semantic`, `episodic`, `procedural`, `project`), inspect the interpretable **Score Breakdown**, click **Reinforce**, and run **Decay & Review Sweep**.
6. **2:15 — Knowledge Graph & Health**: Open **Knowledge Graph** to click nodes/edges and inspect verbatim evidence; switch to **Knowledge Health** to show the detected `[[Vector Quantization]]` gap and the **Privacy Policy** contradiction side-by-side.
7. **2:40 — Controlled Agents & Human Approval**: Launch the **Maintenance Agent**, review its proposed note stub in the **Approval Queue**, click **Approve**, and show the new note appearing while originals remain intact.
8. **2:55 — Wrap-up**: Show `docs/BENCHMARK_REPORT.md` (real measured metrics) and `POST /api/v1/admin/export/{vault_id}` JSON backup.
