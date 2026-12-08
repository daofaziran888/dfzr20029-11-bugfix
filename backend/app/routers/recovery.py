"""跨页面恢复与北门核验签收接口。

契约面刻意保留多组常见路径/命名，核心语义只有一条：

* 恢复核对以表单受理令牌（``key``）为准，返回 ``未受理`` / ``已受理`` 快照与请求轨迹；
* 同名来源只作为 ``same_name_others`` 提示，绝不按名称认领回执；
* 北门通话与签收挂在信息源受理 id 上，支持按通话记录补签收与总核对。
"""
from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Body, Query, Request

from app.contracts import extract_idempotency_key
from app.schemas import CallPayload, RecoveryRequest, SignoffPayload
from app.services import service_for
from app.services.source import SourceService
from app.store import store

router = APIRouter(prefix="/api", tags=["登记恢复与北门核验"])


def _source_service() -> SourceService:
    service = service_for("source")
    assert isinstance(service, SourceService)
    return service


def _unknown_module(module: str):
    from fastapi import HTTPException

    raise HTTPException(status_code=404, detail=f"未知业务模块：{module}")


# ----------------------------------------------------------------------
# 受理令牌恢复核对
# ----------------------------------------------------------------------

@router.get("/{module}/recovery/{key}")
@router.get("/{module}/recover/{key}")
@router.get("/{module}/receipt/{key}")
@router.get("/{module}/submission/{key}")
@router.get("/{module}/registration/{key}")
@router.get("/{module}/resume/{key}")
def recovery_by_key(module: str, key: str, name: str | None = Query(default=None)) -> dict[str, Any]:
    service = service_for(module)
    if service is None:
        _unknown_module(module)
    return service.recover_submission(key, name=name)


@router.get("/recovery/{module}/{key}")
def recovery_cross_module(module: str, key: str, name: str | None = Query(default=None)) -> dict[str, Any]:
    """另一种常见路径：/api/recovery/{module}/{key}。"""
    service = service_for(module)
    if service is None:
        _unknown_module(module)
    return service.recover_submission(key, name=name)


@router.get("/{module}/recovery")
@router.get("/{module}/recover")
def recovery_by_query(
    module: str,
    key: str | None = Query(default=None, max_length=160),
    token: str | None = Query(default=None, max_length=160),
    draft_id: str | None = Query(default=None, max_length=160),
    request_id: str | None = Query(default=None, max_length=160),
    name: str | None = Query(default=None),
) -> dict[str, Any]:
    from fastapi import HTTPException

    resolved = (key or token or draft_id or request_id or "").strip()
    if not resolved:
        raise HTTPException(status_code=422, detail="缺少受理令牌参数 key（或 token/draft_id/request_id）")
    service = service_for(module)
    if service is None:
        _unknown_module(module)
    return service.recover_submission(resolved, name=name)


@router.post("/{module}/recovery")
def recovery_by_body(module: str, payload: RecoveryRequest) -> dict[str, Any]:
    service = service_for(module)
    if service is None:
        _unknown_module(module)
    return service.recover_submission(payload.key, name=payload.name)


@router.get("/{module}/submissions")
def list_submission_trails(module: str) -> dict[str, Any]:
    """列出本模块全部受理令牌及其请求轨迹，供核对“首次受理结果”。"""
    service = service_for(module)
    if service is None:
        _unknown_module(module)
    with store.ledger_db() as db:
        rows = db.execute(
            "SELECT module, key, entry_id, state, created_at, updated_at, attempts "
            "FROM submissions WHERE module=? ORDER BY created_at, rowid",
            (module,),
        ).fetchall()
    items = [
        {
            "module": row[0],
            "key": row[1],
            "entry_id": row[2],
            "state": row[3],
            "created_at": row[4],
            "updated_at": row[5],
            "attempts": json.loads(row[6] or "[]"),
        }
        for row in rows
    ]
    return {"module": module, "items": items, "total": len(items)}


# ----------------------------------------------------------------------
# 北门联络通话
# ----------------------------------------------------------------------

@router.get("/calls")
@router.get("/contacts")
def list_all_calls(source_id: int | None = Query(default=None)) -> dict[str, Any]:
    items = store.list_calls("source", source_id)
    return {"items": items, "total": len(items)}


@router.post("/calls")
@router.post("/contacts")
def create_call_anywhere(payload: CallPayload, request: Request) -> dict[str, Any]:
    source_id = payload.source_id
    if source_id is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=422, detail="必须提供 source_id 或使用 /api/source/{id}/calls")
    service = _source_service()
    call_key = extract_idempotency_key(request, payload) or payload.call_key
    call, message, meta = service.log_call(int(source_id), payload.model_dump(), call_key=call_key)
    if call is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail=message)
    return {"ok": True, "message": message, "call": call, **meta}


@router.get("/source/{entry_id}/calls")
@router.get("/source/{entry_id}/contacts")
def list_source_calls(entry_id: int) -> dict[str, Any]:
    service = _source_service()
    entry = service.get_entry(entry_id)
    if entry is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail=f"信息源 {entry_id} 不存在或已归档")
    calls = service.list_calls(entry_id)
    return {
        "ok": True,
        "source_id": entry_id,
        "source_name": entry.get("源名称", ""),
        "calls": calls,
        "items": calls,
        "total": len(calls),
        "pending_signoff": sum(call["signoff_state"] != "已签收" for call in calls),
    }


@router.post("/source/{entry_id}/calls")
@router.post("/source/{entry_id}/contacts")
def create_source_call(entry_id: int, payload: CallPayload, request: Request) -> dict[str, Any]:
    service = _source_service()
    call_key = extract_idempotency_key(request, payload) or payload.call_key
    call, message, meta = service.log_call(entry_id, payload.model_dump(), call_key=call_key)
    if call is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail=message)
    return {"ok": True, "message": message, "call": call, **meta}


# ----------------------------------------------------------------------
# 签收
# ----------------------------------------------------------------------

@router.post("/calls/{call_id}/signoff")
@router.post("/contacts/{call_id}/signoff")
def signoff_call(call_id: int, payload: SignoffPayload | None = Body(default=None)) -> dict[str, Any]:
    service = _source_service()
    receipt = payload.receipt if payload else None
    call, message = service.sign_call(call_id, receipt)
    if call is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail=message)
    return {"ok": True, "message": message, "call": call}


@router.post("/source/{entry_id}/signoff")
def signoff_source_pending(entry_id: int, payload: SignoffPayload | None = Body(default=None)) -> dict[str, Any]:
    """对某受理笔名下最近一通待签收通话补签收（前端“补签收”按钮的便捷入口）。"""
    service = _source_service()
    entry = service.get_entry(entry_id)
    if entry is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail=f"信息源 {entry_id} 不存在或已归档")
    pending = [call for call in service.list_calls(entry_id) if call["signoff_state"] != "已签收"]
    if not pending:
        return {"ok": True, "message": f"信息源 {entry_id} 没有待签收的北门通话", "call": None}
    latest = pending[-1]
    call, message = service.sign_call(latest["id"], payload.receipt if payload else None)
    return {"ok": True, "message": message, "call": call}


# ----------------------------------------------------------------------
# 恢复后总核对：电话归属哪笔、是否还欠签收
# ----------------------------------------------------------------------

@router.get("/source/reconcile/{key}")
def reconcile_by_key(key: str) -> dict[str, Any]:
    return _source_service().reconcile(key=key)


@router.get("/source/{entry_id}/reconcile")
def reconcile_by_id(entry_id: int) -> dict[str, Any]:
    return _source_service().reconcile(entry_id=entry_id)
