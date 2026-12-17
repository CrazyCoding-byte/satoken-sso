"""权限校验:从 Sa-Token 后端取当前用户的权限码,在工具层做准入控制。

这就是"权限穿透"——agent 不只是透传 token 给后端,而是自己先当守门员:
无权限的写操作,在调后端之前就被拦下。
"""
import os
from contextvars import ContextVar

import httpx

AUTH_API = os.getenv("BACKEND_AUTH_API", "http://localhost:8081")

# 工具名 → 需要的权限码(以后加写工具往这里填)
TOOL_PERMISSIONS = {
    "delete_order": "biz:order:delete",
}
# 请求级缓存:一轮对话只查一次权限(和 token 一样用 ContextVar 传递)
_permissions_var: ContextVar[set[str] | None] = ContextVar("user_permissions", default=None)


async def fetch_permissions(satoken: str | None) -> set[str]:
    """调后端/auth/permissions 拿当前token的权限吗。失败返回空集"""
    if not satoken:
        return set()
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(f"{AUTH_API}/auth/permission", headers={"satoken": satoken})
            r.raise_for_status()
            # 后端 Result 继承 HashMap, success(data) 序列化成 {"200": data},不是 {"data": ...}
            data = r.json().get("200")
            if not isinstance(data, list):
                return set()
            return {str(p) for p in data if p}
    except Exception:
        return set()

def set_permissions(perms:set[str])->None:
    _permissions_var.set(perms)

def reset_permissions()->None:
    _permissions_var.set(None)
def has_permissions(code:str)->bool:
    """当前用户是否拥有code权限("*"通配放行)"""
    perms = _permissions_var.get() or set()
    return "*" in perms or code in perms