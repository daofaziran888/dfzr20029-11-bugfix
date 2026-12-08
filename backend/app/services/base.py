"""模块服务基类：共享查询、登记、动作和统计骨架，业务差异留在各模块文件。

登记恢复契约（跨页面断网恢复）：

- 每一张登记表单持有一个稳定的受理令牌（``idempotency_key``），由前端在打开表单时生成，
  失败重试、刷新/跨页面回到表单都沿用同一个令牌。
- 服务端以 ``(module, key)`` 为唯一受理凭证：第一次请求把记录写入清单并登记台账；
  同一令牌的并发/重试请求只回放第一次受理的那条记录（同一 id、同一编号），绝不新建。
- 恢复查询只认令牌，**不按名称匹配**；清单里恰好存在的同名记录会作为
  ``same_name_others`` 提示，标明那是另一笔，不能冒充本表单回执。
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from app.store import now_iso, store

_KEY_CLEAN = re.compile(r"[\s\x00-\x1f]+")


def normalize_key(key: Any) -> str:
    """归一化受理令牌：去空白、限长；空值返回空串（退回每次新建的经典行为）。"""
    if key is None:
        return ""
    text = str(key).strip()
    if not text:
        return ""
    text = _KEY_CLEAN.sub("-", text)
    return text[:160]


def fingerprint_values(values: dict[str, Any]) -> str:
    try:
        blob = json.dumps(values, ensure_ascii=False, sort_keys=True, default=str)
    except (TypeError, ValueError):
        blob = str(sorted((str(k), str(v)) for k, v in values.items()))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


class BaseModuleService:
    MODULE = ""
    ENTITY = ""
    LIST_FIELDS: list[str] = []
    REQUIRED_FIELDS: list[str] = []
    STATUS_ORDER: list[str] = []
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS: list[str] = []
    ACTION_HOLD = None

    def list_entries(
        self,
        *,
        filters: dict[str, str] | None = None,
        keyword: str | None = None,
        status: str | None = None,
        page: int = 1,
        size: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        rows = list(store.rows(self.MODULE))
        for field, expected in (filters or {}).items():
            if field in self.LIST_FIELDS:
                rows = [
                    row for row in rows
                    if expected.casefold() in str(row.get(field, "")).casefold()
                ]
        if keyword and self.LIST_FIELDS:
            field = self.LIST_FIELDS[0]
            rows = [row for row in rows if keyword.casefold() in str(row.get(field, "")).casefold()]
        if status:
            rows = [row for row in rows if row.get("status") == status]
        total = len(rows)
        start = (page - 1) * size
        return rows[start:start + size], total

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        return store.find(self.MODULE, entry_id)

    # ------------------------------------------------------------------
    # 登记 + 幂等恢复
    # ------------------------------------------------------------------

    def create_entry(
        self,
        values: dict[str, Any],
        *,
        idempotency_key: str | None = None,
    ) -> tuple[dict[str, Any] | None, list[str], dict[str, Any]]:
        with store.edit(self.MODULE):
            return self._create_entry(values, idempotency_key=idempotency_key)

    def _missing_fields(self, values: dict[str, Any]) -> list[str]:
        return [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]

    def _insert_row(self, values: dict[str, Any]) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update({field: values.get(field) for field in self.LIST_FIELDS})
        entry["status"] = self.STATUS_ORDER[0]
        entry["pending"] = True
        entry["abnormal"] = False
        self._decorate_new_entry(entry, values)
        rows.append(entry)
        return entry

    def _decorate_new_entry(self, entry: dict[str, Any], values: dict[str, Any]) -> None:
        """子类钩子：写入本次受理号的生命周期初始态（如 source 的核验状态）。"""

    def receipt_for(self, entry: dict[str, Any]) -> dict[str, Any]:
        """登记回执：编号直接取清单行 id，保证回执与清单回显的是同一笔写入。"""
        return {
            "module": self.MODULE,
            "entity": self.ENTITY,
            "entry_id": entry["id"],
            "编号": entry["id"],
            "message": f"{self.ENTITY}受理回执：编号 {entry['id']}",
            "fields": {field: entry.get(field, "") for field in self.LIST_FIELDS},
            "status": entry.get("status"),
        }

    def _name_field(self) -> str:
        return self.LIST_FIELDS[0] if self.LIST_FIELDS else ""

    def _same_name_others(
        self, entry: dict[str, Any] | None, *, name: str | None = None
    ) -> list[dict[str, Any]]:
        """按名称找“别人的同名记录”——仅作风险提示，绝不用于认领本次回执。"""
        name_field = self._name_field()
        wanted = name if name is not None else (str(entry.get(name_field, "")) if entry else "")
        wanted = str(wanted or "").strip()
        if not name_field or not wanted:
            return []
        result = []
        for row in store.rows(self.MODULE):
            if entry is not None and row.get("id") == entry.get("id"):
                continue
            if str(row.get(name_field, "") or "").strip() == wanted:
                result.append({
                    "id": row.get("id"),
                    "name": row.get(name_field, ""),
                    "status": row.get("status", ""),
                    "owner": row.get("负责人", "") or row.get("创建人", "") or row.get("登记人", ""),
                    "acceptance_key": row.get("acceptance_key", ""),
                })
        return result

    def _verification_lifecycle(self, entry: dict[str, Any]) -> dict[str, Any]:
        return {
            "核验状态": entry.get("核验状态") or "未核验",
            "main_status": entry.get("status", ""),
        }

    def recover_submission(
        self, key: str, *, name: str | None = None
    ) -> dict[str, Any]:
        """按受理令牌核对受理结果。

        返回三态之一的快照：``未受理``（令牌无台账）/ ``已受理``（令牌指向唯一记录）。
        同名他笔通过 ``same_name_others`` 单独列出，调用方不得把它们当作本回执。
        """
        token = normalize_key(key)
        base: dict[str, Any] = {
            "module": self.MODULE,
            "key": token,
            "state": "未受理",
            "classification": "未受理",
            "accepted": False,
            "entry": None,
            "receipt": None,
            "attempts": [],
            "same_name_others": self._same_name_others(None, name=name),
            "verification": None,
        }
        if not token:
            return base
        record = store.get_submission(self.MODULE, token)
        if record is None or record.get("entry_id") is None:
            return base
        entry = store.find(self.MODULE, int(record["entry_id"]))
        if entry is None:
            base["state"] = "受理记录缺失"
            base["classification"] = "受理记录缺失"
            base["attempts"] = record.get("attempts", [])
            return base
        attempts = record.get("attempts", [])
        return {
            "module": self.MODULE,
            "key": token,
            "state": "已受理",
            "classification": "已受理",
            "accepted": True,
            "entry": entry,
            "receipt": self.receipt_for(entry),
            "attempts": attempts,
            "trail": attempts,
            "same_name_others": self._same_name_others(entry, name=name),
            "verification": self._verification_lifecycle(entry),
        }

    def _create_entry(
        self,
        values: dict[str, Any],
        *,
        idempotency_key: str | None = None,
    ) -> tuple[dict[str, Any] | None, list[str], dict[str, Any]]:
        missing = self._missing_fields(values)
        if missing:
            return None, missing, {
                "state": None,
                "classification": "校验未通过",
                "replayed": False,
                "key": normalize_key(idempotency_key),
                "message": f"缺少必填字段：{'、'.join(missing)}",
                "receipt": None,
                "attempts": [],
                "recovery": None,
            }

        token = normalize_key(idempotency_key)

        # 同一表单令牌已有首次受理：只回放第一次的记录，并发/重试都不再建单。
        if token:
            prior = store.get_submission(self.MODULE, token)
            if prior is not None and prior.get("entry_id") is not None:
                original = store.find(self.MODULE, int(prior["entry_id"]))
                if original is not None:
                    at = now_iso()
                    attempts = list(prior.get("attempts") or [])
                    attempts.append({
                        "seq": len(attempts) + 1,
                        "at": at,
                        "outcome": "replayed",
                        "result": "已受理",
                        "entry_id": original["id"],
                        "note": "重试请求命中同一受理令牌，回放首次受理回执",
                    })
                    store.put_submission({
                        **prior,
                        "attempts": attempts,
                        "updated_at": at,
                        "state": "已受理",
                    })
                    snapshot = self.recover_submission(token)
                    return original, [], {
                        "state": "已受理",
                        "classification": "已受理（回执补发）",
                        "replayed": True,
                        "is_new_submission": False,
                        "key": token,
                        "attempts": attempts,
                        "message": (
                            f"本表单此前已受理，编号 {original['id']}；"
                            "本次为重试，已返回首次受理结果，未生成新记录"
                        ),
                        "receipt": self.receipt_for(original),
                        "recovery": snapshot,
                    }

        # 首次受理：清单写入与台账在同一个事务里提交。
        entry = self._insert_row(values)
        at = now_iso()
        attempts = [{
            "seq": 1,
            "at": at,
            "outcome": "accepted",
            "result": "已受理",
            "entry_id": entry["id"],
            "note": "首次受理成功并写入信息源清单",
        }]
        if token:
            entry["acceptance_key"] = token
            store.put_submission({
                "module": self.MODULE,
                "key": token,
                "entry_id": entry["id"],
                "fingerprint": fingerprint_values(values),
                "state": "已受理",
                "created_at": at,
                "updated_at": at,
                "attempts": attempts,
            })
        snapshot = self.recover_submission(token) if token else None
        return entry, [], {
            "state": "已受理",
            "classification": "新的一笔",
            "replayed": False,
            "is_new_submission": True,
            "key": token or None,
            "attempts": attempts,
            "message": f"{self.ENTITY}已登记，受理编号 {entry['id']}",
            "receipt": self.receipt_for(entry),
            "recovery": snapshot,
        }

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            return self._run_action(entry_id, action)

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        hold = self.ACTION_HOLD
        if hold and action == hold['action']:
            field = hold['match_field']
            if not entry.get(field):
                return None, f"缺少{field}，无法核验"
            if any(row.get(field) == entry[field] and row['status'] == hold['source_status']
                   for row in store.rows(hold['source'])):
                return None, hold['message']
        entry["status"] = target
        entry["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        return entry, f"{self.ENTITY}已{action}"

    def domain_snapshot(self) -> dict[str, Any]:
        """返回本模块的状态统计与业务对象，供其他模块读取。"""
        rows = store.rows(self.MODULE)
        by_status = {
            status: sum(1 for row in rows if row.get("status") == status)
            for status in self.STATUS_ORDER
        }
        return {
            "module": self.MODULE,
            "entity": self.ENTITY,
            "artifact": f"{self.ENTITY}状态记录",
            "count": len(rows),
            "by_status": by_status,
            "abnormal": sum(1 for row in rows if row.get("abnormal")),
        }
