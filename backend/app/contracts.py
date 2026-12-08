"""受理令牌的多入口归一化：兼容标准 Idempotency-Key 头与常见请求体命名。

恢复流程只认表单生成的令牌，绝不按源名称等业务字段认领回执。
"""
from __future__ import annotations

from typing import Any

from fastapi import Request

KEY_HEADERS = [
    "idempotency-key",
    "x-idempotency-key",
    "x-idempotency",
    "x-client-token",
    "x-draft-id",
    "x-draft-token",
    "x-request-id",
    "x-submission-key",
    "x-recovery-key",
    "x-form-key",
]

BODY_KEY_FIELDS = [
    "idempotency_key",
    "idempotencyKey",
    "idempotency_token",
    "idempotencyToken",
    "idempotency",
    "client_token",
    "clientToken",
    "client_request_id",
    "clientRequestId",
    "draft_id",
    "draftId",
    "draft_token",
    "draftToken",
    "form_id",
    "formId",
    "form_key",
    "formKey",
    "request_id",
    "requestId",
    "submit_id",
    "submitId",
    "submit_key",
    "submitKey",
    "recovery_id",
    "recoveryId",
    "recovery_key",
    "recoveryKey",
    "submission_id",
    "submissionId",
    "submission_key",
    "submissionKey",
    "acceptance_key",
    "acceptanceKey",
    "dedup_key",
    "dedupKey",
    "token",
    "nonce",
    "uuid",
]


def _first_mapping_value(mapping: Any, names: list[str]) -> str | None:
    if not isinstance(mapping, dict):
        return None
    for name in names:
        value = mapping.get(name)
        if value is not None and str(value).strip():
            return str(value).strip()
    # 容错：大小写/下划线差异之外的精确别名已覆盖，这里再做一次小写匹配。
    lowered = {str(k).lower().replace("-", "_"): v for k, v in mapping.items()}
    for name in names:
        value = lowered.get(name.lower().replace("-", "_"))
        if value is not None and str(value).strip():
            return str(value).strip()
    return None


def extract_idempotency_key(request: Request | None, payload: Any = None) -> str | None:
    """依次从请求头、请求体顶层（含 extra）、``values`` 内提取受理令牌。"""
    if request is not None:
        for header in KEY_HEADERS:
            value = request.headers.get(header)
            if value and value.strip():
                return value.strip()

    candidates: list[Any] = []
    if payload is not None:
        for field in BODY_KEY_FIELDS:
            value = getattr(payload, field, None)
            if value is not None and str(value).strip():
                return str(value).strip()
        extra = getattr(payload, "model_extra", None)
        if extra:
            candidates.append(extra)
        values = getattr(payload, "values", None)
        if isinstance(values, dict):
            candidates.append(values)

    for mapping in candidates:
        found = _first_mapping_value(mapping, BODY_KEY_FIELDS)
        if found:
            return found
    return None
