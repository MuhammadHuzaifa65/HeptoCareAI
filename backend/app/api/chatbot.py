"""
Chatbot API router.
POST /message — send a message and receive an educational AI reply
"""

import logging
from fastapi import APIRouter, HTTPException, Depends

from app.schemas.chatbot import ChatMessage, ChatResponse
from app.services.chatbot_service import get_chat_response

from app.api.access import get_current_user_id, require_subscription

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/message", response_model=ChatResponse, dependencies=[Depends(require_subscription)])
async def chat(
    body: ChatMessage,
    user_id: str = Depends(get_current_user_id),
):
    if not body.message.strip():
        raise HTTPException(status_code=422, detail="Message cannot be empty")

    result = get_chat_response(message=body.message, session_id=body.session_id)
    return ChatResponse(**result)
