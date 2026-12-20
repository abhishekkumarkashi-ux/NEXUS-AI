import asyncio
from typing import Any

from app.core.config import get_settings
from app.core.exceptions import BadRequestError
from app.db.base import generate_uuid, utc_now
from app.engines.chunking import chunk_document
from app.engines.extractors import extract_from_bytes, normalize_text
from app.engines.vector_store import VectorRecord, VectorStore, get_vector_store
from app.models.core import User
from app.models.knowledge import Chunk, Note
from app.providers.base import EmbeddingProvider
from app.providers.embedding import get_embedding_provider
from app.schemas.ingestion import IngestionResultResponse, VaultReindexResponse
from app.services.auth_service import record_audit
from app.services.workspace_service import (
    compute_content_hash,
    create_note,
    get_user_note_or_404,
    get_user_vault_or_404,
    update_note,
    validate_relative_path,
)
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB


async def _embed_with_retry(
    provider: EmbeddingProvider, texts: list[str], max_retries: int = 3
) -> list[list[float]]:
    if not texts:
        return []
    last_exc: Exception | None = None
    for attempt in range(max_retries):
        try:
            return await provider.embed_texts(texts)
        except Exception as exc:
            last_exc = exc
            if attempt < max_retries - 1:
                await asyncio.sleep(0.05 * (2**attempt))
    assert last_exc is not None
    raise last_exc


async def _find_duplicate_note_id(
    db: AsyncSession, vault_id: str, content_hash: str, exclude_note_id: str
) -> str | None:
    result = await db.execute(
        select(Note.id).where(
            Note.vault_id == vault_id,
            Note.content_hash == content_hash,
            Note.id != exclude_note_id,
            Note.status == "active",
        )
    )
    return result.scalars().first()


async def index_note(
    db: AsyncSession,
    user: User,
    note: Note,
    force: bool = False,
    embedding_provider: EmbeddingProvider | None = None,
    vector_store: VectorStore | None = None,
    max_retries: int = 3,
) -> IngestionResultResponse:
    settings = get_settings()
    provider = embedding_provider or get_embedding_provider(settings)
    store = vector_store or get_vector_store(settings)

    duplicate_of = await _find_duplicate_note_id(db, note.vault_id, note.content_hash, note.id)

    existing_chunks = (
        await db.execute(select(Chunk).where(Chunk.note_id == note.id))
    ).scalars().all()

    # Incremental indexing: skip if chunks already exist for the current embedding model & note was indexed after last update
    if (
        not force
        and note.status == "active"
        and note.last_indexed_at is not None
        and existing_chunks
        and all(
            c.embedding_model == provider.model_name
            and c.embedding_version == provider.model_version
            for c in existing_chunks
        )
        and store.count(note.vault_id) > 0
        and all(c.vector_id and store.get_vector(note.vault_id, c.vector_id) is not None for c in existing_chunks)
    ):
        return IngestionResultResponse(
            note_id=note.id,
            relative_path=note.relative_path,
            status="skipped_unchanged",
            chunks_created=len(existing_chunks),
            embeddings_computed=0,
            embeddings_reused=len(existing_chunks),
            duplicate_of_note_id=duplicate_of,
            embedding_model=provider.model_name,
            embedding_version=provider.model_version,
        )

    text_chunks = chunk_document(
        note.content,
        chunk_size_tokens=settings.chunk_size_tokens,
        chunk_overlap_tokens=settings.chunk_overlap_tokens,
    )

    # Build reusable vector cache by chunk content_hash within this vault & model
    vault_chunks = (
        await db.execute(
            select(Chunk).where(
                Chunk.vault_id == note.vault_id,
                Chunk.embedding_model == provider.model_name,
                Chunk.embedding_version == provider.model_version,
                Chunk.vector_id.is_not(None),
            )
        )
    ).scalars().all()
    reusable_vectors: dict[str, list[float]] = {}
    for vc in vault_chunks:
        if vc.content_hash not in reusable_vectors and vc.vector_id:
            vec = store.get_vector(note.vault_id, vc.vector_id)
            if vec is not None:
                reusable_vectors[vc.content_hash] = vec

    to_embed_indices: list[int] = []
    to_embed_texts: list[str] = []
    resolved_vectors: list[list[float] | None] = [None] * len(text_chunks)
    reused = 0

    for i, tc in enumerate(text_chunks):
        cached = reusable_vectors.get(tc.content_hash)
        if cached is not None:
            resolved_vectors[i] = cached
            reused += 1
        else:
            to_embed_indices.append(i)
            to_embed_texts.append(tc.content)

    try:
        fresh_vectors = await _embed_with_retry(provider, to_embed_texts, max_retries=max_retries)
    except Exception as exc:
        note.status = "error"
        note.error_message = f"Embedding failed after {max_retries} attempt(s): {exc}"
        await db.flush()
        await record_audit(
            db,
            action="ingest.error",
            resource_type="note",
            resource_id=note.id,
            user_id=user.id,
            vault_id=note.vault_id,
            details={"error": note.error_message},
        )
        return IngestionResultResponse(
            note_id=note.id,
            relative_path=note.relative_path,
            status="error",
            chunks_created=0,
            embeddings_computed=0,
            embeddings_reused=0,
            duplicate_of_note_id=duplicate_of,
            error_message=note.error_message,
        )

    for idx, vec in zip(to_embed_indices, fresh_vectors, strict=True):
        resolved_vectors[idx] = vec
        reusable_vectors[text_chunks[idx].content_hash] = vec

    # Replace stale chunks and vectors cleanly
    store.delete_by_note(note.vault_id, note.id)
    await db.execute(delete(Chunk).where(Chunk.note_id == note.id))
    await db.flush()

    vector_records: list[VectorRecord] = []
    for tc, vec in zip(text_chunks, resolved_vectors, strict=True):
        assert vec is not None
        vector_id = generate_uuid()
        db.add(
            Chunk(
                note_id=note.id,
                vault_id=note.vault_id,
                chunk_index=tc.chunk_index,
                heading_hierarchy=tc.heading_hierarchy,
                content=tc.content,
                content_hash=tc.content_hash,
                token_count=tc.token_count,
                embedding_model=provider.model_name,
                embedding_version=provider.model_version,
                vector_id=vector_id,
            )
        )
        vector_records.append(
            VectorRecord(
                vector_id=vector_id,
                vault_id=note.vault_id,
                note_id=note.id,
                vector=vec,
                payload={
                    "relative_path": note.relative_path,
                    "title": note.title,
                    "source_type": note.source_type,
                    "tags": note.tags_json,
                    "heading_hierarchy": tc.heading_hierarchy,
                    "chunk_index": tc.chunk_index,
                    "content_hash": tc.content_hash,
                },
            )
        )

    if vector_records:
        store.upsert(vector_records)

    note.status = "active"
    note.error_message = None
    note.last_indexed_at = utc_now()
    await db.flush()

    await record_audit(
        db,
        action="ingest.indexed",
        resource_type="note",
        resource_id=note.id,
        user_id=user.id,
        vault_id=note.vault_id,
        details={
            "chunks": len(text_chunks),
            "computed": len(fresh_vectors),
            "reused": reused,
            "model": provider.model_name,
        },
    )

    return IngestionResultResponse(
        note_id=note.id,
        relative_path=note.relative_path,
        status="indexed",
        chunks_created=len(text_chunks),
        embeddings_computed=len(fresh_vectors),
        embeddings_reused=reused,
        duplicate_of_note_id=duplicate_of,
        embedding_model=provider.model_name,
        embedding_version=provider.model_version,
    )


async def _upsert_and_index_note(
    db: AsyncSession,
    user: User,
    vault_id: str,
    relative_path: str,
    title: str,
    content: str,
    source_type: str,
    frontmatter: dict[str, Any],
    tags: list[str],
    force_reindex: bool = False,
) -> IngestionResultResponse:
    await get_user_vault_or_404(db, vault_id, user)
    safe_path = validate_relative_path(relative_path)
    existing = (
        await db.execute(
            select(Note).where(Note.vault_id == vault_id, Note.relative_path == safe_path)
        )
    ).scalar_one_or_none()

    if existing is None:
        note = await create_note(
            db,
            user=user,
            vault_id=vault_id,
            relative_path=safe_path,
            title=title,
            content=content,
            frontmatter_json=frontmatter,
            tags_json=tags,
            source_type=source_type,
        )
        return await index_note(db, user, note, force=True)

    new_hash = compute_content_hash(content)
    content_changed = new_hash != existing.content_hash
    await update_note(
        db,
        existing,
        user=user,
        title=title,
        content=content,
        frontmatter_json=frontmatter,
        tags_json=tags,
        change_summary="Re-ingested content",
    )
    return await index_note(db, user, existing, force=force_reindex or content_changed)


async def ingest_text(
    db: AsyncSession,
    user: User,
    vault_id: str,
    relative_path: str,
    title: str,
    content: str,
    source_type: str = "paste",
    tags: list[str] | None = None,
    force_reindex: bool = False,
) -> IngestionResultResponse:
    cleaned = normalize_text(content)
    if not cleaned:
        raise BadRequestError("Content must not be empty after normalization")
    return await _upsert_and_index_note(
        db,
        user=user,
        vault_id=vault_id,
        relative_path=relative_path,
        title=title,
        content=cleaned,
        source_type=source_type,
        frontmatter={"ingested_as": source_type},
        tags=tags or [],
        force_reindex=force_reindex,
    )


async def ingest_file(
    db: AsyncSession,
    user: User,
    vault_id: str,
    filename: str,
    raw_bytes: bytes,
    folder: str = "Imports",
    force_reindex: bool = False,
) -> IngestionResultResponse:
    # Verify ownership and path safety BEFORE parsing untrusted bytes
    await get_user_vault_or_404(db, vault_id, user)
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise BadRequestError("Uploaded file exceeds the 20 MB limit")
    if len(raw_bytes) == 0:
        raise BadRequestError("Uploaded file is empty")

    safe_folder = validate_relative_path(folder) if folder.strip() else ""
    safe_filename = validate_relative_path(filename)
    rel_path = f"{safe_folder}/{safe_filename}" if safe_folder else safe_filename
    rel_path = validate_relative_path(rel_path)

    extracted = extract_from_bytes(safe_filename, raw_bytes)
    if not extracted.content.strip():
        raise BadRequestError(f"No extractable text found in '{safe_filename}'")
    return await _upsert_and_index_note(
        db,
        user=user,
        vault_id=vault_id,
        relative_path=rel_path,
        title=extracted.title,
        content=extracted.content,
        source_type=extracted.source_type,
        frontmatter=extracted.frontmatter,
        tags=extracted.tags,
        force_reindex=force_reindex,
    )


async def list_note_chunks(db: AsyncSession, user: User, note_id: str) -> list[Chunk]:
    note = await get_user_note_or_404(db, note_id, user)
    result = await db.execute(
        select(Chunk).where(Chunk.note_id == note.id).order_by(Chunk.chunk_index.asc())
    )
    return list(result.scalars().all())


async def reindex_vault(
    db: AsyncSession, user: User, vault_id: str, force: bool = False
) -> VaultReindexResponse:
    await get_user_vault_or_404(db, vault_id, user)
    notes = (
        await db.execute(
            select(Note).where(Note.vault_id == vault_id, Note.status.in_(["active", "error"]))
        )
    ).scalars().all()

    results: list[IngestionResultResponse] = []
    indexed = 0
    skipped = 0
    errors = 0

    for note in notes:
        res = await index_note(db, user, note, force=force)
        results.append(res)
        if res.status == "indexed":
            indexed += 1
        elif res.status == "skipped_unchanged":
            skipped += 1
        else:
            errors += 1

    return VaultReindexResponse(
        vault_id=vault_id,
        indexed=indexed,
        skipped=skipped,
        errors=errors,
        results=results,
    )
