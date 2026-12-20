from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.core import User, Vault
from app.schemas.workspace import VaultCreate, VaultResponse, VaultUpdate
from app.services import workspace_service

router = APIRouter(prefix="/vaults", tags=["Vaults"])


@router.get("", response_model=list[VaultResponse])
async def list_vaults(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[Vault]:
    return await workspace_service.list_vaults(db, current_user)


@router.post("", response_model=VaultResponse, status_code=status.HTTP_201_CREATED)
async def create_vault(
    payload: VaultCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Vault:
    return await workspace_service.create_vault(
        db,
        user=current_user,
        name=payload.name,
        path=payload.path,
        description=payload.description,
    )


@router.get("/{vault_id}", response_model=VaultResponse)
async def get_vault(
    vault_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Vault:
    return await workspace_service.get_user_vault_or_404(db, vault_id, current_user)


@router.patch("/{vault_id}", response_model=VaultResponse)
async def update_vault(
    vault_id: str,
    payload: VaultUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Vault:
    vault = await workspace_service.get_user_vault_or_404(db, vault_id, current_user)
    return await workspace_service.update_vault(
        db, vault, current_user, payload.model_dump(exclude_unset=True)
    )


@router.delete("/{vault_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_vault(
    vault_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    vault = await workspace_service.get_user_vault_or_404(db, vault_id, current_user)
    await workspace_service.delete_vault(db, vault, current_user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
