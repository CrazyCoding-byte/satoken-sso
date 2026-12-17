import json
from contextvars import ContextVar
from typing import Annotated
import httpx
from langchain_core.tools import tool
from pydantic import Field
from langgraph.types import interrupt
from langgraph.config import get_store
from utils.rag import search as rag_search
from utils.permission import has_permissions
ORDERS_API = "http://localhost:8083"
AUTH_API = "http://localhost:8081"

_token: ContextVar[str | None] = ContextVar("user_token", default=None)


def bind_token(token: str | None):
    return _token.set(token)


def reset_token(handle) -> None:
    _token.reset(handle)


async def _delete_json(url: str) -> tuple[bool, object]:
    headers = {"Accept": "application/json"}
    if _token.get():
        headers["satoken"] = _token.get()
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.delete(url, headers=headers)
        payload = resp.json()
    except httpx.HTTPError as exc:
        return False, f"请求{url}失败:{exc.__class__.__name__}{exc}"
    except ValueError:
        return False, f"{url}返回的不是JSON(HTTP{resp.status_code})"
    if isinstance(payload, dict) and "200" in payload:
        return True, payload["200"]
    if isinstance(payload, dict) and "500" in payload:
        return False, payload["500"]
    return False, f"HTTP{resp.status_code}:{payload}"


@tool
async def query_knowledge(question: str) -> str:
    """查询订单系统的业务规则、权限说明和数据规范。回答制度类问题前要调用这个工具"""
    return await rag_search(question)


@tool
async def delete_order(order_id: Annotated[int, Field(ge=1, description="要删除订单 ID")], ) -> str:
    """删除一条订单,写操作,执行前会暂停等待用户确认"""
    if not has_permissions("biz:order:delete"):
        return "操作失败:当前用户无权限删除订单(缺少权限 biz:order:delete)"
    decision = interrupt({"action": "delete_order", "order_id": order_id}, )
    if str(decision).strip().lower() != "approve":
        return "用户拒绝了删除操作,订单没有变化"
    ok, data = await _delete_json(f"{ORDERS_API}/order/{order_id}")
    if not ok:
        return f"删除失败:{data}"
    if data is not True:
        return f"删除未执行：订单 {order_id} 此前已被删除，数据库状态没有变化。"
    return f"订单{order_id}已删除"


@tool
async def query_orders(current: Annotated[int, Field(ge=1, description="页码,从1开始")] = 1,
                       size: Annotated[int, Field(ge=1, le=50, description="每页条数,1~50")] = 10,
                       ) -> str:
    """查询当前登录用户能看到的订单分页列表。后端会按租户/部门/角色改写 SQL，条数就是数据权限范围。"""
    ok, data = await _get_json(ORDERS_API, "/order/page", {"current": current, "size": size})
    if not ok:
        return f"查询订单失败：{data}"
    return json.dumps(data, ensure_ascii=False, default=str)[:3000]


@tool
async def current_user() -> str:
    """查询当前登录用户是谁、属于那个租户和部门、有那些权限标识"""
    ok, data = await _get_json(AUTH_API, "/auth/info")
    if not ok:
        return f"查询失败:{data}"
    return json.dumps(data, ensure_ascii=False, default=str)


@tool
async def save_memory(key: str, value: str) -> str:
    """记住一条关于用户的长期事实。key 用简短英文，例如 name、city、favorite_color"""
    await get_store().aput(("memories",), key, {"text": value})
    return f"已记住 {key} = {value}"


@tool
async def recall_memory() -> str:
    """取回所有关于该用户的长期记忆"""
    items = await get_store().asearch(("memories",))
    if not items:
        return "还没有任何长期记忆"
    return "；".join(f"{i.key}={i.value['text']}" for i in items)


async def _get_json(base: str, path: str, params: dict | None = None) -> tuple[bool, object]:
    headers = {"Accept": "application/json"}
    if _token.get():
        headers["satoken"] = _token.get()
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(base + path, params=params, headers=headers)
        payload = resp.json()
    except httpx.HTTPError as exc:
        return False, f"请求 {base}{path} 失败：{exc.__class__.__name__} {exc}"
    except ValueError:
        return False, f"{base}{path}返回的不是JSON(HTTP{resp.status_code})"
    if isinstance(payload, dict) and "200" in payload:
        return True, payload["200"]  # 你后端Result的信封
    if isinstance(payload, dict) and "500" in payload:
        return False, payload["500"]
    return False, f"Http{resp.status_code}:{payload}"


TOOLS = [query_orders, current_user, delete_order, save_memory, recall_memory,query_knowledge]
