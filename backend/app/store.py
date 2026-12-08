"""Durable module records; a write transaction holds its snapshot through validation.

除各模块的 JSON 记录外，这里还持有两张恢复流程台账：

- ``submissions``：同一表单的受理令牌（idempotency key）→ 首次受理写入的记录。
  并发重试只认第一次受理，后续请求全部回放首次回执，并留下请求轨迹。
- ``contact_calls``：北门联络通话与签收台账，按本次受理号（source 行 id）关联，
  保证“那通电话归哪笔、是否还欠签收”可核对，且不会因为库里有编号就重复致电。
"""

from contextlib import closing, contextmanager
from contextvars import ContextVar
import json
import os
from pathlib import Path
import sqlite3
from typing import Any, Iterator

from app.seed import SEED_ROWS


def now_iso() -> str:
    """统一的本地时间戳（秒精度），台账轨迹与界面展示共用。"""
    from datetime import datetime

    return datetime.now().isoformat(timespec="seconds")


class Store:
    def __init__(self):
        self.path = Path(os.environ.get("WORKBENCH_DB", "runtime/workbench.sqlite3"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.active = ContextVar("workbench_transaction", default=None)
        with closing(self.connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS modules (name TEXT PRIMARY KEY, records TEXT NOT NULL)"
            )
            db.executemany(
                "INSERT OR IGNORE INTO modules VALUES (?,?)",
                [
                    (name, json.dumps(rows, ensure_ascii=False))
                    for name, rows in SEED_ROWS.items()
                ],
            )
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS submissions (
                    module TEXT NOT NULL,
                    key TEXT NOT NULL,
                    entry_id INTEGER,
                    fingerprint TEXT NOT NULL DEFAULT '',
                    state TEXT NOT NULL DEFAULT '已受理',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    attempts TEXT NOT NULL DEFAULT '[]',
                    PRIMARY KEY (module, key)
                )
                """
            )
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS contact_calls (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    module TEXT NOT NULL DEFAULT 'source',
                    source_id INTEGER NOT NULL,
                    acceptance_no TEXT NOT NULL DEFAULT '',
                    station_code TEXT NOT NULL DEFAULT '',
                    callee TEXT NOT NULL DEFAULT '',
                    phone TEXT NOT NULL DEFAULT '',
                    purpose TEXT NOT NULL DEFAULT '',
                    call_key TEXT NOT NULL DEFAULT '',
                    called_at TEXT NOT NULL DEFAULT '',
                    call_state TEXT NOT NULL DEFAULT '已接通',
                    signoff_state TEXT NOT NULL DEFAULT '待签收',
                    signoff_receipt TEXT NOT NULL DEFAULT '',
                    signed_at TEXT NOT NULL DEFAULT '',
                    note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                )
                """
            )
            # 同一通话令牌只允许建档一次；空令牌（未提供）不参与唯一约束。
            db.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_contact_calls_key "
                "ON contact_calls(module, call_key) WHERE call_key <> ''"
            )

    def connect(self):
        return sqlite3.connect(self.path, timeout=10)

    @contextmanager
    def edit(self, module):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            records = self.read(db, module)
            token = self.active.set((db, module, records))
            try:
                yield
                db.execute(
                    "UPDATE modules SET records=? WHERE name=?",
                    (json.dumps(records, ensure_ascii=False), module),
                )
            finally:
                self.active.reset(token)

    @contextmanager
    def ledger_db(self) -> Iterator[sqlite3.Connection]:
        """台账写入连接：若正处在 ``edit`` 事务内则复用同一连接，保证与清单写入同提交。"""
        active = self.active.get()
        if active is not None:
            yield active[0]
            return
        with closing(self.connect()) as db, db:
            yield db

    @staticmethod
    def read(db, module):
        row = db.execute(
            "SELECT records FROM modules WHERE name=?", (module,)
        ).fetchone()
        return json.loads(row[0]) if row else []

    def module_names(self):
        return sorted(SEED_ROWS)

    def rows(self, module):
        active = self.active.get()
        if active:
            db, current, records = active
            return records if module == current else self.read(db, module)
        with closing(self.connect()) as db:
            return self.read(db, module)

    def find(self, module, entry_id):
        return next((row for row in self.rows(module) if row["id"] == entry_id), None)

    # ------------------------------------------------------------------
    # 受理令牌台账（幂等恢复）
    # ------------------------------------------------------------------

    @staticmethod
    def _submission_row(row: sqlite3.Row | tuple[Any, ...]) -> dict[str, Any]:
        return {
            "module": row[0],
            "key": row[1],
            "entry_id": row[2],
            "fingerprint": row[3],
            "state": row[4],
            "created_at": row[5],
            "updated_at": row[6],
            "attempts": json.loads(row[7] or "[]"),
        }

    def get_submission(self, module: str, key: str) -> dict[str, Any] | None:
        with self.ledger_db() as db:
            row = db.execute(
                "SELECT module, key, entry_id, fingerprint, state, created_at, updated_at, attempts "
                "FROM submissions WHERE module=? AND key=?",
                (module, key),
            ).fetchone()
        return self._submission_row(row) if row else None

    def put_submission(self, submission: dict[str, Any]) -> None:
        with self.ledger_db() as db:
            db.execute(
                """
                INSERT INTO submissions
                    (module, key, entry_id, fingerprint, state, created_at, updated_at, attempts)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(module, key) DO UPDATE SET
                    entry_id = excluded.entry_id,
                    fingerprint = excluded.fingerprint,
                    state = excluded.state,
                    updated_at = excluded.updated_at,
                    attempts = excluded.attempts
                """,
                (
                    submission["module"],
                    submission["key"],
                    submission.get("entry_id"),
                    submission.get("fingerprint", ""),
                    submission.get("state", "已受理"),
                    submission.get("created_at", now_iso()),
                    submission.get("updated_at", now_iso()),
                    json.dumps(submission.get("attempts", []), ensure_ascii=False),
                ),
            )

    # ------------------------------------------------------------------
    # 北门联络通话 / 签收台账
    # ------------------------------------------------------------------

    @staticmethod
    def _call_row(row: tuple[Any, ...]) -> dict[str, Any]:
        return {
            "id": row[0],
            "module": row[1],
            "source_id": row[2],
            "acceptance_no": row[3],
            "station_code": row[4],
            "callee": row[5],
            "phone": row[6],
            "purpose": row[7],
            "call_key": row[8],
            "called_at": row[9],
            "call_state": row[10],
            "signoff_state": row[11],
            "signoff_receipt": row[12],
            "signed_at": row[13],
            "note": row[14],
            "created_at": row[15],
        }

    _CALL_COLUMNS = (
        "id, module, source_id, acceptance_no, station_code, callee, phone, purpose, "
        "call_key, called_at, call_state, signoff_state, signoff_receipt, signed_at, note, created_at"
    )

    def list_calls(
        self, module: str = "source", source_id: int | None = None
    ) -> list[dict[str, Any]]:
        sql = f"SELECT {self._CALL_COLUMNS} FROM contact_calls WHERE module=?"
        params: list[Any] = [module]
        if source_id is not None:
            sql += " AND source_id=?"
            params.append(source_id)
        sql += " ORDER BY id ASC"
        with self.ledger_db() as db:
            rows = db.execute(sql, params).fetchall()
        return [self._call_row(row) for row in rows]

    def get_call(self, call_id: int) -> dict[str, Any] | None:
        with self.ledger_db() as db:
            row = db.execute(
                f"SELECT {self._CALL_COLUMNS} FROM contact_calls WHERE id=?", (call_id,)
            ).fetchone()
        return self._call_row(row) if row else None

    def find_call_by_key(self, module: str, call_key: str) -> dict[str, Any] | None:
        if not call_key:
            return None
        with self.ledger_db() as db:
            row = db.execute(
                f"SELECT {self._CALL_COLUMNS} FROM contact_calls WHERE module=? AND call_key=?",
                (module, call_key),
            ).fetchone()
        return self._call_row(row) if row else None

    def insert_call(self, call: dict[str, Any]) -> int:
        with self.ledger_db() as db:
            cur = db.execute(
                """
                INSERT INTO contact_calls (
                    module, source_id, acceptance_no, station_code, callee, phone, purpose,
                    call_key, called_at, call_state, signoff_state, signoff_receipt,
                    signed_at, note, created_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    call.get("module", "source"),
                    int(call["source_id"]),
                    call.get("acceptance_no", ""),
                    call.get("station_code", ""),
                    call.get("callee", ""),
                    call.get("phone", ""),
                    call.get("purpose", ""),
                    call.get("call_key", ""),
                    call.get("called_at", ""),
                    call.get("call_state", "已接通"),
                    call.get("signoff_state", "待签收"),
                    call.get("signoff_receipt", ""),
                    call.get("signed_at", ""),
                    call.get("note", ""),
                    call.get("created_at", now_iso()),
                ),
            )
            return int(cur.lastrowid)

    def sign_call(self, call_id: int, receipt: str = "") -> dict[str, Any] | None:
        with self.ledger_db() as db:
            row = db.execute(
                "SELECT id FROM contact_calls WHERE id=?", (call_id,)
            ).fetchone()
            if row is None:
                return None
            db.execute(
                "UPDATE contact_calls SET signoff_state='已签收', signoff_receipt=?, signed_at=? WHERE id=?",
                (receipt or f"SIG-{call_id}-{now_iso().replace('-', '').replace(':', '')}", now_iso(), call_id),
            )
        return self.get_call(call_id)

    def overview(self):
        with closing(self.connect()) as db:
            modules = []
            for key, encoded in db.execute(
                "SELECT name, records FROM modules ORDER BY name"
            ):
                rows = json.loads(encoded)
                modules.append(
                    dict(
                        name=key,
                        created=len(rows),
                        pending=sum(bool(r.get("pending")) for r in rows),
                        abnormal=sum(bool(r.get("abnormal")) for r in rows),
                    )
                )
        cards = [{"label": "业务模块", "value": len(modules)}]
        for field, label in [
            ("created", "记录总数"),
            ("pending", "待处理"),
            ("abnormal", "异常量"),
        ]:
            cards.append({"label": label, "value": sum(row[field] for row in modules)})
        return {"cards": cards, "modules": modules}


store = Store()
