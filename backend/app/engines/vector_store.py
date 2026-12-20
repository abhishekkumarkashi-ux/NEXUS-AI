import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from app.core.config import Settings, get_settings


@dataclass
class VectorRecord:
    vector_id: str
    vault_id: str
    note_id: str
    vector: list[float]
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass
class VectorSearchHit:
    vector_id: str
    note_id: str
    score: float
    payload: dict[str, Any]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


class VectorStore(Protocol):
    def upsert(self, records: list[VectorRecord]) -> None: ...

    def search(
        self,
        vault_id: str,
        query_vector: list[float],
        limit: int = 10,
        filters: dict[str, Any] | None = None,
    ) -> list[VectorSearchHit]: ...

    def delete_by_note(self, vault_id: str, note_id: str) -> int: ...

    def delete_vault(self, vault_id: str) -> None: ...

    def update_note_payload(
        self, vault_id: str, note_id: str, updates: dict[str, Any]
    ) -> int: ...

    def get_vector(self, vault_id: str, vector_id: str) -> list[float] | None: ...

    def count(self, vault_id: str) -> int: ...


class LocalVectorStore:
    """
    Persistent cosine-similarity vector store backed by per-vault JSON files on disk
    (or purely in memory when `storage_dir=None`). Zero external dependencies required.
    """

    def __init__(self, storage_dir: str | Path | None = "./data/vectors") -> None:
        self._storage_dir = Path(storage_dir) if storage_dir is not None else None
        self._cache: dict[str, dict[str, VectorRecord]] = {}
        if self._storage_dir is not None:
            self._storage_dir.mkdir(parents=True, exist_ok=True)

    def _vault_file(self, vault_id: str) -> Path:
        assert self._storage_dir is not None
        safe_id = "".join(c for c in vault_id if c.isalnum() or c in ("-", "_"))
        return self._storage_dir / f"{safe_id}.json"

    def _load(self, vault_id: str) -> dict[str, VectorRecord]:
        if vault_id in self._cache:
            return self._cache[vault_id]
        records: dict[str, VectorRecord] = {}
        if self._storage_dir is not None:
            path = self._vault_file(vault_id)
            if path.exists():
                raw = json.loads(path.read_text(encoding="utf-8"))
                for item in raw:
                    rec = VectorRecord(
                        vector_id=item["vector_id"],
                        vault_id=item["vault_id"],
                        note_id=item["note_id"],
                        vector=item["vector"],
                        payload=item.get("payload", {}),
                    )
                    records[rec.vector_id] = rec
        self._cache[vault_id] = records
        return records

    def _save(self, vault_id: str) -> None:
        if self._storage_dir is None:
            return
        records = self._cache.get(vault_id, {})
        path = self._vault_file(vault_id)
        tmp = path.with_suffix(".json.tmp")
        serialized = [
            {
                "vector_id": rec.vector_id,
                "vault_id": rec.vault_id,
                "note_id": rec.note_id,
                "vector": rec.vector,
                "payload": rec.payload,
            }
            for rec in records.values()
        ]
        tmp.write_text(json.dumps(serialized), encoding="utf-8")
        tmp.replace(path)

    def upsert(self, records: list[VectorRecord]) -> None:
        touched_vaults: set[str] = set()
        for rec in records:
            store = self._load(rec.vault_id)
            store[rec.vector_id] = rec
            touched_vaults.add(rec.vault_id)
        for vault_id in touched_vaults:
            self._save(vault_id)

    def search(
        self,
        vault_id: str,
        query_vector: list[float],
        limit: int = 10,
        filters: dict[str, Any] | None = None,
    ) -> list[VectorSearchHit]:
        store = self._load(vault_id)
        hits: list[VectorSearchHit] = []
        for rec in store.values():
            if filters and not _matches_filters(rec, filters):
                continue
            score = cosine_similarity(query_vector, rec.vector)
            hits.append(
                VectorSearchHit(
                    vector_id=rec.vector_id,
                    note_id=rec.note_id,
                    score=score,
                    payload=rec.payload,
                )
            )
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:limit]

    def delete_by_note(self, vault_id: str, note_id: str) -> int:
        store = self._load(vault_id)
        to_delete = [vid for vid, rec in store.items() if rec.note_id == note_id]
        for vid in to_delete:
            del store[vid]
        if to_delete:
            self._save(vault_id)
        return len(to_delete)

    def delete_vault(self, vault_id: str) -> None:
        self._cache.pop(vault_id, None)
        if self._storage_dir is not None:
            path = self._vault_file(vault_id)
            if path.exists():
                path.unlink()

    def update_note_payload(
        self, vault_id: str, note_id: str, updates: dict[str, Any]
    ) -> int:
        store = self._load(vault_id)
        updated = 0
        for rec in store.values():
            if rec.note_id == note_id:
                rec.payload.update(updates)
                updated += 1
        if updated:
            self._save(vault_id)
        return updated

    def get_vector(self, vault_id: str, vector_id: str) -> list[float] | None:
        rec = self._load(vault_id).get(vector_id)
        return rec.vector if rec else None

    def count(self, vault_id: str) -> int:
        return len(self._load(vault_id))


def _matches_filters(rec: VectorRecord, filters: dict[str, Any]) -> bool:
    for key, expected in filters.items():
        if key == "note_id":
            if rec.note_id != expected:
                return False
        elif key == "tags":
            note_tags = {str(t).lower() for t in rec.payload.get("tags", [])}
            req_tags = {str(t).lower() for t in expected}
            if not req_tags.issubset(note_tags):
                return False
        else:
            if rec.payload.get(key) != expected:
                return False
    return True


_default_store: LocalVectorStore | None = None


def get_vector_store(settings: Settings | None = None) -> VectorStore:
    global _default_store
    cfg = settings or get_settings()
    if _default_store is None:
        if cfg.qdrant_mode == "memory":
            _default_store = LocalVectorStore(storage_dir=None)
        else:
            _default_store = LocalVectorStore(storage_dir=Path(cfg.qdrant_path) / "local_vectors")
    return _default_store


def set_vector_store_override(store: VectorStore | None) -> None:
    global _default_store
    _default_store = store
