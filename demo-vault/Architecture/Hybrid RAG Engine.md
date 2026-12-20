---
title: Hybrid RAG Engine
tags: [rag, search]
---
# Hybrid RAG Engine

Hybrid retrieval uses BM25 keyword search and cosine vector similarity fused with Reciprocal Rank Fusion (RRF k=60).
FastAPI serves search and cited Q&A over `/api/v1/search` and `/api/v1/chat`.
Every citation resolves to an active note in the vault. See [[Vector Quantization]] for future scaling.
