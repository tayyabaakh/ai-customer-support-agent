from fastapi import APIRouter

from app.api.v1.auth import router as auth_router
from app.api.v1.customers import router as customers_router
from app.api.v1.knowledge_answer import router as knowledge_answer_router
from app.api.v1.knowledge_documents import router as knowledge_documents_router
from app.api.v1.knowledge_search import router as knowledge_search_router
from app.api.v1.tickets import router as tickets_router
from app.api.v1.ticket_response_drafts import router as ticket_response_drafts_router

router = APIRouter(prefix="/api/v1")
router.include_router(auth_router)
router.include_router(customers_router)
router.include_router(tickets_router)
router.include_router(knowledge_documents_router)
router.include_router(knowledge_search_router)
router.include_router(ticket_response_drafts_router)
router.include_router(knowledge_answer_router)
