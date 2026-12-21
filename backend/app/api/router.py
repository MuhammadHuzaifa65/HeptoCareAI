from fastapi import APIRouter
from app.api import auth, screening, uploads, chatbot, profile, whatif

api_router = APIRouter()
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(screening.router, prefix="/screening", tags=["screening"])
api_router.include_router(uploads.router, prefix="/uploads", tags=["uploads"])
api_router.include_router(chatbot.router, prefix="/chatbot", tags=["chatbot"])
api_router.include_router(profile.router, prefix="/profile", tags=["profile"])
api_router.include_router(whatif.router, prefix="/whatif", tags=["whatif"])

from app.api.billing import router as billing_router
api_router.include_router(billing_router, tags=["membership"])
