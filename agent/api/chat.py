import json

from fastapi import APIRouter, Header
from fastapi.responses import StreamingResponse

from api.schemas import ChatRequest, ConfirmRequest
import core.agent as agent_service
import utils.graph as graph_module

router = APIRouter()

def _sse(etype: str, data: dict) -> str:
    return f"data: {json.dumps({'type': etype, **data}, ensure_ascii=False)}\n\n"

@router.get("/")
async def root():
    return {"service": "sa-agent", "docs": "/docs"}

@router.post("/chat")
async def chat(req: ChatRequest, satoken: str | None = Header(default=None)):
    return await agent_service.run_turn(req.message, req.thread_id, satoken)

@router.post("/chat/stream")
async def chat_stream(req: ChatRequest, satoken: str | None = Header(default=None)):
    return StreamingResponse(
        (_sse(e["type"], e) async for e in agent_service.stream_turn(req.message, req.thread_id, satoken)),
        media_type="text/event-stream",
    )

@router.post("/chat/confirm")
async def confirm(req: ConfirmRequest, satoken: str | None = Header(default=None)):
    return await agent_service.confirm_turn(req.thread_id, req.decision, satoken)

@router.get("/chat/history/{thread_id}")
async def history(thread_id: str):
    state = await graph_module.graph.aget_state(agent_service.make_config(thread_id))
    messages = (state.values or {}).get("messages", [])
    return {
        "thread_id": thread_id,
        "count": len(messages),
        "messages": [
            {"type": type(m).__name__, "content": str(m.content)[:300]}
            for m in messages
        ],
    }