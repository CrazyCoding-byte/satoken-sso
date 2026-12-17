import uuid

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.types import Command

import utils.graph as graph_module
from utils.tools import bind_token, reset_token
from utils.tracing import JsonTraceHandler
from utils.grounding import apply_grounding
from core.prompt import SYSTEM_PROMPT
from utils.permission import fetch_permissions,set_permissions,reset_permissions
def make_config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}, "recursion_limit": 8}

async def build_input(thread_id: str, message: str) -> dict:
    """新线程才带 system;老线程只追加用户这句"""
    state = await graph_module.graph.aget_state(make_config(thread_id))
    history = (state.values or {}).get("messages", [])
    messages = [HumanMessage(content=message)]
    if not history:
        messages.insert(0, SystemMessage(content=SYSTEM_PROMPT))
    return {"messages": messages}

def _grounded_reply(messages: list) -> str:
    raw = messages[-1].text if messages else ""
    return apply_grounding(messages, raw)

async def run_turn(message: str, thread_id: str | None, satoken: str | None) -> dict:
    """同步跑一轮,返回最终结果 dict(给 /chat 用)"""
    thread_id = thread_id or str(uuid.uuid4())
    handle = bind_token(satoken)
    set_permissions(await fetch_permissions(satoken))
    trace = JsonTraceHandler(thread_id)
    cfg = make_config(thread_id)
    cfg["callbacks"] = [trace]
    try:
        payload = await build_input(thread_id, message)
        out = await graph_module.graph.ainvoke(payload, config=cfg, version="v2")
        if out.interrupts:
            return {"status": "pending_approval", "thread_id": thread_id,
                    "question": out.interrupts[0].value}
        return {"status": "done", "thread_id": thread_id,
                "reply": _grounded_reply(out.value["messages"])}
    finally:
        trace.flush()
        reset_token(handle)
        reset_permissions()

async def confirm_turn(thread_id: str, decision: str, satoken: str | None) -> dict:
    """确认/拒绝后继续跑(给 /chat/confirm 用)"""
    handle = bind_token(satoken)
    set_permissions(await fetch_permissions(satoken))
    trace = JsonTraceHandler(thread_id)
    cfg = make_config(thread_id)
    cfg["callbacks"] = [trace]
    try:
        out = await graph_module.graph.ainvoke(
            Command(resume=decision), config=cfg, version="v2",
        )
        if out.interrupts:
            return {"status": "pending_approval", "thread_id": thread_id,
                    "question": out.interrupts[0].value}
        return {"status": "done", "thread_id": thread_id,
                "reply": _grounded_reply(out.value["messages"])}
    finally:
        trace.flush()
        reset_token(handle)
        reset_permissions()

async def stream_turn(message: str, thread_id: str | None, satoken: str | None):
    """异步生成器,yield 事件 dict(给 /chat/stream 用)"""
    from langgraph.errors import GraphInterrupt

    thread_id = thread_id or str(uuid.uuid4())
    handle = bind_token(satoken)
    set_permissions(await fetch_permissions(satoken))
    trace = JsonTraceHandler(thread_id)
    cfg = make_config(thread_id)
    cfg["callbacks"] = [trace]
    try:
        payload = await build_input(thread_id, message)
        try:
            async for event in graph_module.graph.astream_events(
                    payload, config=cfg, version="v2"
            ):
                kind = event.get("event")
                data = event.get("data", {})
                if kind == "on_chat_model_stream":
                    content = getattr(data.get("chunk"), "content", None)
                    if content:
                        yield {"type": "token", "content": content}
                elif kind == "on_tool_start":
                    yield {"type": "status",
                           "content": f"正在调用工具: {data.get('name', '')}"}
                elif kind == "on_tool_end":
                    yield {"type": "status", "content": "工具调用完成"}
        except GraphInterrupt:
            state = await graph_module.graph.aget_state(cfg)
            if state.interrupts:
                yield {"type": "pending_approval", "thread_id": thread_id,
                       "question": state.interrupts[0].value}
                return
        final_state = await graph_module.graph.aget_state(cfg)
        messages = (final_state.values or {}).get("messages", [])
        yield {"type": "done", "thread_id": thread_id,
               "reply": _grounded_reply(messages)}
    except Exception as e:
        yield {"type": "error", "message": str(e)}
    finally:
        trace.flush()
        reset_token(handle)
        reset_permissions()