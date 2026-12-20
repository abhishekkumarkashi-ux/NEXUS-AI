from collections.abc import AsyncGenerator

import pytest
import pytest_asyncio
from app.core.middleware import reset_rate_limiter, set_rate_limit_override
from app.db.base import Base
from app.db.session import get_db
from app.engines.vector_store import LocalVectorStore, set_vector_store_override
from app.main import app
from app.models import *  # noqa: F401, F403
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine


@pytest_asyncio.fixture(autouse=True)
async def isolated_vector_store() -> AsyncGenerator[LocalVectorStore, None]:
    reset_rate_limiter()
    set_rate_limit_override(None)
    store = LocalVectorStore(storage_dir=None)
    set_vector_store_override(store)
    yield store
    set_vector_store_override(None)
    reset_rate_limiter()
    set_rate_limit_override(None)


@pytest_asyncio.fixture()
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    test_engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)

    @event.listens_for(test_engine.sync_engine, "connect")
    def set_pragma(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=test_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as session:
        yield session

    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await test_engine.dispose()


@pytest_asyncio.fixture()
async def client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        try:
            yield db_session
            await db_session.commit()
        except Exception:
            await db_session.rollback()
            raise

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture()
def test_user_payload() -> dict[str, str]:
    return {
        "email": "alice@example.com",
        "username": "alice_nexus",
        "password": "StrongPassword123!",
    }
