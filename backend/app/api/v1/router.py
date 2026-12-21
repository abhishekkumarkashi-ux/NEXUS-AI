from fastapi import APIRouter

from app.api.v1 import (
    admin,
    agents,
    auth,
    graph,
    ingestion,
    intelligence,
    memories,
    notes,
    projects,
    rag,
    sync,
    system,
    tasks,
    vaults,
)
from app.chat_archive import routes as chat_archive

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(system.router)
api_router.include_router(admin.router)
api_router.include_router(vaults.router)
api_router.include_router(sync.router)
api_router.include_router(ingestion.router)
api_router.include_router(rag.router)
api_router.include_router(chat_archive.router)
api_router.include_router(memories.router)
api_router.include_router(graph.router)
api_router.include_router(intelligence.router)
api_router.include_router(agents.router)
api_router.include_router(notes.router)
api_router.include_router(projects.router)
api_router.include_router(tasks.router)
