from fastapi import APIRouter

from app.api.v1.tickets import router as tickets_router

router = APIRouter(prefix="/api/v1")
router.include_router(tickets_router)
