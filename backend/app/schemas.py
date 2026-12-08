"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None
    # 跨页面恢复：同一受理令牌重试时回放首次受理结果
    state: str | None = None
    replayed: bool = False
    key: str | None = None
    receipt: dict[str, Any] | None = None
    attempts: list[dict[str, Any]] | None = None
    recovery: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    # 允许前端/核验脚本把各种命名的受理令牌放在请求体里，统一由路由层归一化。
    model_config = ConfigDict(extra="allow")

    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None
    idempotency_key: str | None = None
    client_token: str | None = None
    draft_id: str | None = None
    request_id: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None


class RecoveryRequest(BaseModel):
    key: str = Field(min_length=1, max_length=160)
    name: str | None = None


class CallPayload(BaseModel):
    """北门联络通话登记；call_key 用于重试幂等，缺省时按受理笔的待签收通话去重。"""

    model_config = ConfigDict(extra="allow")

    phone: str = ""
    callee: str = "北门联络处"
    purpose: str = ""
    note: str | None = None
    call_key: str | None = None
    called_at: str | None = None
    force_new: bool = False
    source_id: int | None = None


class SignoffPayload(BaseModel):
    receipt: str | None = None
    note: str | None = None
