"""信息源管理领域服务。

在通用登记骨架之上，补上“本次受理号生命周期 ↔ 核验状态 ↔ 北门通话签收”的关联：

- 登记行的数字 ``id`` 就是清单编号（场景中的“编号 6”），受理令牌负责跨断网恢复，
  站务编号（如名称里的 ``N7``）只是业务别名，绝不参与回执认领。
- ``移交待核验`` 把原登记（同一 id）移交核验岗，主状态进入待确认、核验子状态进入待核验。
- 北门联络通话按受理笔登记，通话与签收台账挂在 source id 上；恢复后可核对
  实际那通电话归哪笔、是否还欠一次签收；待签收通话存在时重复登记会被去重，
  不会因为“库里已经有编号”而再打一次电话。
"""
from __future__ import annotations

import re
from typing import Any

from app.services.base import BaseModuleService, normalize_key
from app.store import now_iso, store

_STATION_CODE_RE = re.compile(r"([A-Za-z]{1,4}\s?\d{1,4})")


def extract_station_code(text: Any) -> str:
    """从“站务编号N7 / 北门 N7”这类名称或备注中提取站务编号，提取不到返回空串。"""
    if not text:
        return ""
    match = _STATION_CODE_RE.search(str(text).replace(" ", ""))
    return match.group(1).upper() if match else ""


class SourceService(BaseModuleService):
    MODULE = "source"
    ENTITY = "信息源"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["源名称", "源类型", "URL", "采集频率", "负责人", "是否启用", "备注"]
    REQUIRED_FIELDS = ["源名称", "源类型", "URL"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {
        "提交确认": "待确认",
        "提交信息源": "已确认",
        "撤回记录": "已撤回",
        # 前台把原登记（同一受理号）移交核验岗；主状态仍走既有待确认流转。
        "移交待核验": "待确认",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    # ------------------------------------------------------------------
    # 登记装饰：初始化核验生命周期与站务编号别名
    # ------------------------------------------------------------------

    def _decorate_new_entry(self, entry: dict[str, Any], values: dict[str, Any]) -> None:
        name = str(values.get("源名称") or "")
        note = str(values.get("备注") or "")
        station = extract_station_code(name) or extract_station_code(note)
        entry["核验状态"] = "未核验"
        entry["station_code"] = station
        entry["核验移交时间"] = ""
        entry["签收状态"] = "无通话"

    def list_entries(self, **kwargs: Any) -> tuple[list[dict[str, Any]], int]:
        items, total = super().list_entries(**kwargs)
        # 列表行附带通话签收摘要，供清单直接展示“是否欠签收”，不改变既有字段与筛选行为。
        for row in items:
            calls = store.list_calls(self.MODULE, int(row["id"]))
            row["call_summary"] = {
                "total": len(calls),
                "pending_signoff": sum(call["signoff_state"] != "已签收" for call in calls),
                "signed": sum(call["signoff_state"] == "已签收" for call in calls),
            }
        return items, total

    def _verification_lifecycle(self, entry: dict[str, Any]) -> dict[str, Any]:
        calls = store.list_calls(self.MODULE, int(entry["id"]))
        pending = [call for call in calls if call["signoff_state"] != "已签收"]
        return {
            "核验状态": entry.get("核验状态") or "未核验",
            "main_status": entry.get("status", ""),
            "station_code": entry.get("station_code") or extract_station_code(entry.get("源名称", "")),
            "call_summary": {
                "total": len(calls),
                "pending_signoff": len(pending),
                "signed": len(calls) - len(pending),
            },
            "pending_calls": [self._call_brief(call) for call in pending],
        }

    @staticmethod
    def _call_brief(call: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": call["id"],
            "callee": call["callee"],
            "phone": call["phone"],
            "called_at": call["called_at"],
            "signoff_state": call["signoff_state"],
            "signoff_receipt": call["signoff_receipt"],
        }

    def recover_submission(self, key: str, *, name: str | None = None) -> dict[str, Any]:
        snapshot = super().recover_submission(key, name=name)
        entry = snapshot.get("entry")
        if entry is not None:
            calls = store.list_calls(self.MODULE, int(entry["id"]))
            snapshot["calls"] = calls
            snapshot["call_summary"] = {
                "total": len(calls),
                "pending_signoff": sum(call["signoff_state"] != "已签收" for call in calls),
                "signed": sum(call["signoff_state"] == "已签收" for call in calls),
            }
            snapshot["verification"] = self._verification_lifecycle(entry)
        else:
            snapshot["calls"] = []
            snapshot["call_summary"] = {"total": 0, "pending_signoff": 0, "signed": 0}
        return snapshot

    # ------------------------------------------------------------------
    # 动作扩展：移交待核验 / 北门签收
    # ------------------------------------------------------------------

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action == "移交待核验":
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            entry["status"] = "待确认"
            entry["pending"] = True
            entry["abnormal"] = False
            entry["核验状态"] = "待核验"
            entry["核验移交时间"] = now_iso()
            return entry, f"信息源编号 {entry_id}（{entry.get('源名称', '')}）已移交核验岗，状态：待核验"

        if action == "北门签收":
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            calls = store.list_calls(self.MODULE, entry_id)
            pending = [call for call in calls if call["signoff_state"] != "已签收"]
            if not pending:
                entry["核验状态"] = entry.get("核验状态") or "已核验"
                return entry, f"信息源编号 {entry_id} 没有待签收的北门通话，无需补签收"
            latest = pending[-1]
            signed = store.sign_call(latest["id"])
            entry["核验状态"] = "已签收"
            entry["签收状态"] = "已签收"
            entry["status"] = "已确认"
            entry["pending"] = False
            return entry, (
                f"北门通话 C{latest['id']} 的签收回执已补登（{signed['signoff_receipt']}），"
                f"受理号 {entry_id} 生命周期闭合"
            )

        return super()._run_action(entry_id, action)

    # ------------------------------------------------------------------
    # 北门联络通话与签收
    # ------------------------------------------------------------------

    def list_calls(self, entry_id: int) -> list[dict[str, Any]]:
        return store.list_calls(self.MODULE, entry_id)

    def log_call(
        self,
        entry_id: int,
        payload: dict[str, Any],
        *,
        call_key: str | None = None,
    ) -> tuple[dict[str, Any] | None, str, dict[str, Any]]:
        """登记一通北门联络电话。

        幂等层级：
        1. 显式 ``call_key`` / 幂等头 → 同一通话令牌只建档一次，回放原记录；
        2. 同一受理笔下存在同联络对象/电话的“待签收”通话且未要求强制新登 →
           回放那通电话，提示先补签收，避免因数据库里已有编号而重复致电；
        3. 否则新建通话台账，状态为待签收。
        """
        with store.edit(self.MODULE):
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档", {"replayed": False}

            token = normalize_key(call_key or payload.get("call_key"))
            if token:
                existing = store.find_call_by_key(self.MODULE, token)
                if existing is not None:
                    if existing["source_id"] != entry_id:
                        return None, f"通话令牌 {token} 已属于另一笔信息源 {existing['source_id']}", {
                            "replayed": False, "conflict": True}
                    return existing, (
                        f"通话 {existing['id']} 已登记，重复请求按首次记录返回"
                    ), {"replayed": True, "deduplicated": True}

            phone = str(payload.get("phone") or "").strip()
            callee = str(payload.get("callee") or "北门联络处").strip() or "北门联络处"
            purpose = str(payload.get("purpose") or "").strip() or (
                f"核验信息源「{entry.get('源名称', '')}」（编号 {entry_id}）"
            )
            force_new = bool(payload.get("force_new"))

            if not force_new:
                for call in store.list_calls(self.MODULE, entry_id):
                    same_target = call["callee"] == callee and (not phone or call["phone"] == phone)
                    if call["signoff_state"] != "已签收" and same_target:
                        return call, (
                            f"受理编号 {entry_id} 下已有一通待签收的北门通话（记录 C{call['id']}）；"
                            "请核对该通电话并补签收，未重复登记/拨打"
                        ), {"replayed": True, "deduplicated": True}

            station = entry.get("station_code") or extract_station_code(entry.get("源名称", ""))
            acceptance_no = str(entry.get("acceptance_key") or f"SRC-{entry_id:04d}")
            call_id = store.insert_call({
                "module": self.MODULE,
                "source_id": entry_id,
                "acceptance_no": acceptance_no,
                "station_code": station,
                "callee": callee,
                "phone": phone,
                "purpose": purpose,
                "call_key": token,
                "called_at": str(payload.get("called_at") or "").strip() or now_iso(),
                "call_state": str(payload.get("call_state") or "已接通"),
                "signoff_state": "待签收",
                "note": str(payload.get("note") or ""),
                "created_at": now_iso(),
            })
            call = store.get_call(call_id)
            entry["station_code"] = station or entry.get("station_code", "")
            if entry.get("核验状态") in (None, "", "未核验"):
                entry["核验状态"] = "待核验"
            entry["签收状态"] = "待签收"
            return call, f"北门联络通话已登记（记录 C{call_id}），对应受理编号 {entry_id}，当前欠一次签收", {
                "replayed": False, "deduplicated": False}

    def sign_call(
        self, call_id: int, receipt: str | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            call = store.get_call(call_id)
            if call is None or call.get("module") != self.MODULE:
                return None, f"北门通话 {call_id} 不存在"
            if call["signoff_state"] == "已签收":
                return call, f"通话 C{call_id} 已签收（回执 {call['signoff_receipt']}），无需重复签收"
            signed = store.sign_call(call_id, (receipt or "").strip())
            entry = store.find(self.MODULE, int(call["source_id"]))
            if entry is not None:
                remaining = [
                    c for c in store.list_calls(self.MODULE, int(entry["id"]))
                    if c["signoff_state"] != "已签收"
                ]
                entry["签收状态"] = "已签收" if not remaining else "待签收"
                if not remaining:
                    entry["核验状态"] = "已签收"
                    entry["status"] = "已确认"
                    entry["pending"] = False
            return signed, f"通话 C{call_id} 签收完成，回执编号 {signed['signoff_receipt']}"

    def reconcile(self, *, key: str | None = None, entry_id: int | None = None) -> dict[str, Any]:
        """恢复后的总核对：令牌/编号 → 同一笔写入 → 核验状态 → 通话与欠签收。"""
        if key:
            snapshot = self.recover_submission(key)
            entry = snapshot.get("entry")
        elif entry_id is not None:
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return {"ok": False, "state": "未受理", "entry": None}
            snapshot = self.recover_submission(entry.get("acceptance_key") or "")
            # 直接按 id 核对时，令牌快照可能为空，仍以该 entry 为准补齐。
            if not snapshot.get("entry"):
                calls = store.list_calls(self.MODULE, int(entry["id"]))
                snapshot = {
                    "module": self.MODULE,
                    "key": entry.get("acceptance_key", ""),
                    "state": "已受理",
                    "classification": "已受理",
                    "accepted": True,
                    "entry": entry,
                    "receipt": self.receipt_for(entry),
                    "attempts": [],
                    "same_name_others": self._same_name_others(entry),
                    "calls": calls,
                    "call_summary": {
                        "total": len(calls),
                        "pending_signoff": sum(c["signoff_state"] != "已签收" for c in calls),
                        "signed": sum(c["signoff_state"] == "已签收" for c in calls),
                    },
                    "verification": self._verification_lifecycle(entry),
                }
        else:
            return {"ok": False, "state": "缺少核对凭据", "entry": None}
        snapshot["ok"] = True
        snapshot["reconcile"] = {
            "acceptance_id": (snapshot.get("entry") or {}).get("id"),
            "station_code": (snapshot.get("entry") or {}).get("station_code", ""),
            "pending_signoff": snapshot.get("call_summary", {}).get("pending_signoff", 0),
            "next_action": (
                "补签收" if snapshot.get("call_summary", {}).get("pending_signoff") else "无需操作"
            ),
        }
        return snapshot
