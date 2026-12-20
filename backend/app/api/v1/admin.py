from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.core import User
from app.services import admin_service
from app.services.auth_service import record_audit

router = APIRouter(prefix="/admin", tags=["Security & Governance"])


class RestoreRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)


@router.get("/audit-logs")
async def get_audit_logs(
    vault_id: str | None = None,
    action: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    logs = await admin_service.list_audit_logs(
        db, current_user, vault_id=vault_id, action=action, limit=limit
    )
    return [
        {
            "id": log.id,
            "vault_id": log.vault_id,
            "action": log.action,
            "resource_type": log.resource_type,
            "resource_id": log.resource_id,
            "details_json": log.details_json,
            "created_at": log.created_at.isoformat(),
        }
        for log in logs
    ]


@router.post("/export/{vault_id}")
async def export_vault(
    vault_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await admin_service.export_vault_data(db, current_user, vault_id)


@router.post("/backup")
async def create_backup(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    info = admin_service.create_sqlite_backup()
    await record_audit(
        db,
        action="admin.backup_created",
        resource_type="backup",
        resource_id=info["filename"],
        user_id=current_user.id,
        details={"size_bytes": info["size_bytes"]},
    )
    return info


@router.get("/backups")
async def list_backups(_: User = Depends(get_current_user)) -> list[dict[str, Any]]:
    return admin_service.list_sqlite_backups()


@router.post("/restore")
async def restore_backup(
    payload: RestoreRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    info = admin_service.restore_sqlite_backup(payload.filename)
    await record_audit(
        db,
        action="admin.backup_restored",
        resource_type="backup",
        resource_id=payload.filename,
        user_id=current_user.id,
    )
    return info


@router.delete("/account")
async def delete_account(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await admin_service.delete_user_account(db, current_user)
