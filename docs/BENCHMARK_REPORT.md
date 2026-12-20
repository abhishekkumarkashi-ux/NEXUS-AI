# NEXUS AI — Benchmark & Research Validation Report

All numbers below were **actually measured** by running `scripts/run_benchmark.py`. Raw output is saved in [benchmark_results.json](file:///c:/Users/hp%20world/.gemini/antigravity/scratch/AgentVC/NEXUS-AI/docs/benchmark_results.json).

## Reproduce
```powershell
.venv\Scripts\python.exe scripts\run_benchmark.py
```

## Test Conditions
- **Generated**: `2026-12-20T19:21:05.667191+00:00`
- **OS**: `Windows-11-10.0.26300-SP0`
- **Python**: `3.12.10`
- **CPU Count**: `12`
- **Embedding Model**: `local_hash v1.0 (384d)` (deterministic offline feature hashing)
- **LLM Model**: `extractive_local` (grounded verbatim extractive fallback)
- **Dataset**: 15 synthetic Obsidian notes (12 domain notes + 3 unrelated distractors), 15 chunks, 10 labeled evaluation queries (1 exact ground-truth target note per query).
- **Database / Vector Store**: Isolated in-memory SQLite + in-memory `LocalVectorStore`.

## Measured Results

### 1. Retrieval Comparison (Top-5)
| Mode | Precision@5* | Recall@5 | MRR | Avg Latency (ms) | Max/P95 Latency (ms) |
|---|---|---|---|---|---|
| Baseline (`vector` only) | `0.2000` | `1.0000` | `0.9333` | `4.72` | `5.52` |
| Keyword (`BM25` only) | `0.2000` | `1.0000` | `0.9500` | `4.18` | `6.70` |
| **NEXUS (`hybrid` RRF k=60 + reranker)** | **`0.2000`** | **`1.0000`** | **`0.9500`** | **`5.80`** | **`7.12`** |

*\*Note on Precision@5: each query in this 15-note dataset has exactly **1** ground-truth target note across 5 returned slots, so the mathematical ceiling for Precision@5 is `1/5 = 0.2000`.*

**Observation**: NEXUS Hybrid RAG matched or beat the vector-only baseline (`+0.0167` MRR) with only `~1.08 ms` additional mean latency over vector-only search.

### 2. Citation Correctness
- **Citations Returned**: `50`
- **Valid Citations Resolving to Active Vault Notes**: `50`
- **Correctness Rate**: **`100.0%` (`1.0`)**

### 3. Indexing & Extraction Throughput
- **Total Time** (15 notes: chunk + embed + memory extract + graph extract): `0.543 s`
- **Notes / sec**: **`27.62`**
- **Chunks / sec**: **`27.62`**

### 4. Adaptive Memory Scoring Validation
- **Stale unreinforced memory** (180 days old, 0 accesses, confidence 0.7): **`0.4350`**
- **Fresh reinforced memory** (0 days old, 8 accesses, confidence 0.9): **`0.7233`**
- **Net adaptive boost**: **`+0.2883`**

## Honest Limitations
1. **Small synthetic corpus**: 15 notes validate functional correctness and relative ranking signals, not large-scale retrieval quality across 10,000+ noisy notes.
2. **Offline lexical embeddings**: `local_hash` embeddings measure token/trigram overlap; dense neural models (`sentence-transformers` or Ollama embeddings) should be benchmarked on paraphrase-heavy queries where lexical overlap is low.
3. **Answer faithfulness**: Because `extractive_local` quotes retrieved lines verbatim, faithfulness is guaranteed by construction; generative faithfulness metrics (e.g., LLM-as-judge) require configuring a live LLM runtime.
4. **Latency scope**: Measured in-memory on localhost without disk I/O contention or remote Qdrant network hops.
