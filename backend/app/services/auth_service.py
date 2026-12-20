from app.core.exceptions import ConflictError, UnauthorizedError
from app.core.security import create_access_token, hash_password, verify_password
from app.models.core import AuditLog, User
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession


async def record_audit(
    db: AsyncSession,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    user_id: str | None = None,
    vault_id: str | None = None,
    details: dict | None = None,
    ip_address: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        user_id=user_id,
        vault_id=vault_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        details_json=details or {},
        ip_address=ip_address,
    )
    db.add(entry)
    await db.flush()
    return entry


async def register_user(db: AsyncSession, email: str, username: str, password: str) -> User:
    existing = await db.execute(
        select(User).where(or_(User.email == email.lower(), User.username == username))
    )
    if existing.scalar_one_or_none() is not None:
        raise ConflictError("A user with that email or username already exists")
    user = User(
        email=email.lower(),
        username=username,
        hashed_password=hash_password(password),
    )
    db.add(user)
    await db.flush()
    await record_audit(
        db,
        action="auth.register",
        resource_type="user",
        resource_id=user.id,
        user_id=user.id,
    )
    return user


async def authenticate_user(db: AsyncSession, email: str, password: str) -> tuple[User, str]:
    result = await db.execute(select(User).where(User.email == email.lower()))
    user = result.scalar_one_or_none()
    if user is None or not verify_password(password, user.hashed_password):
        raise UnauthorizedError("Invalid email or password")
    if not user.is_active:
        raise UnauthorizedError("User account is disabled")
    token = create_access_token(subject=user.id)
    await record_audit(
        db,
        action="auth.login",
        resource_type="user",
        resource_id=user.id,
        user_id=user.id,
    )
    return user, token
