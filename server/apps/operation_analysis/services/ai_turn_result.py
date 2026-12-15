"""运营分析 AI 配置的本轮执行结果。

仪表盘和大屏共用同一份结果：实际写入、跳过、待确认，每项带原因和固定后续动作。
对话、页面和下一轮读到的是同一份结构，不再只靠一段提示。
"""

from __future__ import annotations

import hashlib
import json

from apps.core.logger import operation_analysis_logger as logger

SCHEMA_VERSION = "1.0"

TURN_STATUS_APPLIED = "applied"
TURN_STATUS_REJECTED = "rejected"

ACTION_ASK_USER = "ask_user"
ACTION_RETRY = "retry"
ACTION_SKIP = "skip"
ACTION_STOP = "stop"

ACTIONS = (ACTION_ASK_USER, ACTION_RETRY, ACTION_SKIP, ACTION_STOP)

# 每个失败原因只对应一个后续动作，避免同一原因这次重试、下次跳过。
REASON_ACTIONS: dict[str, str] = {
    # 缺少用户才能给的信息
    "required_param": ACTION_ASK_USER,
    "instruction_unclear": ACTION_ASK_USER,
    "awaiting_choice": ACTION_ASK_USER,
    "param_value_rejected": ACTION_ASK_USER,
    "missing_parameter": ACTION_ASK_USER,
    "instruction_gap": ACTION_RETRY,
    # 方案结构或字段写错：按 pending 里的修正字段重试
    "schema": ACTION_RETRY,
    "layout": ACTION_RETRY,
    "items": ACTION_RETRY,
    "chart_type": ACTION_RETRY,
    "chart_type_mismatch": ACTION_RETRY,
    "unknown_field": ACTION_RETRY,
    "incomplete_widget": ACTION_RETRY,
    "datasource_not_found": ACTION_RETRY,
    "icon_key": ACTION_RETRY,
    "param_option": ACTION_RETRY,
    "data_variable": ACTION_RETRY,
    "group": ACTION_RETRY,
    "filter": ACTION_RETRY,
    "same_source_composed": ACTION_RETRY,
    "pending": ACTION_RETRY,
    # 只跳过这一项，其余照常写入
    "dashboard-no-auto-scroll": ACTION_SKIP,
    "options-source-invalid": ACTION_SKIP,
    "static-options-invalid": ACTION_SKIP,
    "component-switch-unsupported": ACTION_SKIP,
    "component-switch-extra": ACTION_SKIP,
    "component-switch-control": ACTION_SKIP,
    "group-unmatched": ACTION_SKIP,
    "filter-remove-ignored": ACTION_SKIP,
    "filter-unmatched": ACTION_SKIP,
    "radar-required": ACTION_SKIP,
    "card-title-required": ACTION_SKIP,
    "card-leading-required": ACTION_SKIP,
    "overlay-series-conflict": ACTION_SKIP,
    "query-failed": ACTION_SKIP,
    "no-overlap": ACTION_SKIP,
    "screen-chart-unsupported": ACTION_SKIP,
    "screen-scroll-unsupported": ACTION_SKIP,
    "screen-no-groups": ACTION_SKIP,
    "screen-widget-rejected": ACTION_SKIP,
    "screen-viewport-invalid": ACTION_SKIP,
    "screen-chrome-invalid": ACTION_SKIP,
    "screen-target-unknown": ACTION_SKIP,
    # 整单停下：只读场景或方案不是这张画布
    "screen_locked": ACTION_STOP,
    "screen_missing": ACTION_STOP,
    "screen_target": ACTION_STOP,
    "canvas_target": ACTION_STOP,
}

_ACTION_DEFAULT = ACTION_STOP
_LEDGER_PREFIX = "operation_analysis:ai_canvas_turn_result"
_LEDGER_TTL = 12 * 60 * 60
_MAX_ROWS = 20


def action_for_reason(reason) -> str:
    """未知原因按停止处理，不猜成可以重试或跳过。"""
    return REASON_ACTIONS.get(str(reason or "")) or _ACTION_DEFAULT


def _row(item, entry_id, name, reason, *, action=None, detail=None) -> dict:
    row = {
        "i": entry_id if isinstance(entry_id, str) and entry_id else None,
        "name": name if isinstance(name, str) and name else None,
        "reason": str(reason or ""),
        "action": action or action_for_reason(reason),
    }
    if detail not in (None, ""):
        row["detail"] = str(detail)[:200]
    return row


def _skips(skipped) -> list[dict]:
    rows = []
    for item in skipped or []:
        if not isinstance(item, dict):
            continue
        reason = item.get("reason")
        rows.append(
            _row(
                item,
                item.get("i") or item.get("id"),
                item.get("name"),
                reason,
                detail=item.get("detail") or "、".join(str(part) for part in item.get("missing") or [] if part),
            )
        )
        if len(rows) >= _MAX_ROWS:
            break
    return rows


def _pendings(pending) -> list[dict]:
    rows = []
    for item in pending or []:
        if not isinstance(item, dict):
            continue
        reason = item.get("reason") or ("instruction_unclear" if item.get("missing") else "pending")
        rows.append(
            _row(
                item,
                item.get("i") or item.get("id"),
                item.get("name"),
                reason,
                detail=item.get("index") if item.get("index") is not None else None,
            )
        )
        if len(rows) >= _MAX_ROWS:
            break
    return rows


def _written_dashboard(proposal: dict) -> list[dict]:
    rows = []
    for item in proposal.get("layout") or []:
        if not isinstance(item, dict) or item.get("removed") is True:
            continue
        if item.get("itemType") == "group" or item.get("type") == "group":
            continue
        rows.append({"i": item.get("i") if isinstance(item.get("i"), str) else None, "name": item.get("name")})
        if len(rows) >= _MAX_ROWS:
            break
    return rows


def _written_screen(proposal: dict) -> list[dict]:
    rows = []
    for item in proposal.get("items") or []:
        if not isinstance(item, dict) or item.get("removed") is True:
            continue
        rows.append({"i": item.get("id") if isinstance(item.get("id"), str) else None, "name": item.get("title") or item.get("name")})
        if len(rows) >= _MAX_ROWS:
            break
    return rows


def build_turn_result(
    *,
    surface: str,
    result: dict | None,
    proposal: dict | None = None,
    coverage: str = "not_run",
    advisories=None,
    sampling: dict | None = None,
) -> dict:
    """把一次画布写入的结果收成同一份结构。surface 为 dashboard 或 screen。"""
    payload = result if isinstance(result, dict) else {}
    applied = payload.get("ok") is True and isinstance(proposal, dict)
    written = []
    if applied:
        written = _written_screen(proposal) if surface == "screen" else _written_dashboard(proposal)
    turn = {
        "schemaVersion": SCHEMA_VERSION,
        "surface": surface,
        "status": TURN_STATUS_APPLIED if applied else TURN_STATUS_REJECTED,
        "written": written,
        "skipped": _skips(payload.get("skipped")),
        "pending": [] if applied else _pendings(payload.get("pending")),
        "coverage": coverage,
    }
    if not applied and not turn["pending"] and payload.get("reason"):
        turn["pending"] = [_row(None, None, None, payload.get("reason"))]
    if advisories:
        turn["advisories"] = [
            _row(
                None,
                None,
                None,
                (item.get("reason") if isinstance(item, dict) else None) or "instruction_gap",
                action=(item.get("action") if isinstance(item, dict) else None),
                detail=(item.get("detail") if isinstance(item, dict) else item),
            )
            for item in list(advisories)[:_MAX_ROWS]
        ]
    if isinstance(sampling, dict):
        turn["sampling"] = {
            "temperature": sampling.get("temperature"),
            "applied": sampling.get("applied") is True,
        }
    return turn


def reason_rows(turn: dict) -> list[dict]:
    """所有需要说明的条目：跳过、待确认和对照提示。"""
    if not isinstance(turn, dict):
        return []
    return [*(turn.get("skipped") or []), *(turn.get("pending") or []), *(turn.get("advisories") or [])]


def _ledger_key(conversation_key: str, user_info) -> str:
    identity = user_info if isinstance(user_info, dict) else {}
    user = str(identity.get("user") or identity.get("username") or "")
    team = str(identity.get("team") or "")
    material = "\0".join((str(conversation_key or ""), user, team))
    return f"{_LEDGER_PREFIX}:{hashlib.sha256(material.encode()).hexdigest()}"


def remember_turn_result(conversation_key: str, user_info, turn: dict) -> None:
    """记下本轮结果给下一轮。没有会话键时不写缓存。"""
    if not isinstance(turn, dict) or turn.get("schemaVersion") != SCHEMA_VERSION:
        return
    if not str(conversation_key or "").strip():
        return
    from django.core.cache import cache

    try:
        cache.set(_ledger_key(conversation_key, user_info), json.loads(json.dumps(turn, ensure_ascii=False)), _LEDGER_TTL)
    except Exception as exc:
        logger.error(
            "event=ai_canvas_turn_result_store_failed failed_stage=cache error_type=%s",
            type(exc).__name__,
        )


def recall_turn_result(conversation_key: str, user_info) -> dict | None:
    if not str(conversation_key or "").strip():
        return None
    from django.core.cache import cache

    try:
        value = cache.get(_ledger_key(conversation_key, user_info))
    except Exception as exc:
        logger.error(
            "event=ai_canvas_turn_result_load_failed failed_stage=cache error_type=%s",
            type(exc).__name__,
        )
        return None
    return value if isinstance(value, dict) and value.get("schemaVersion") == SCHEMA_VERSION else None


def _names(values) -> str:
    return ",".join(str(value) for value in values or [] if value not in (None, ""))


def render_previous_turn_result(turn: dict | None) -> str:
    """上一轮结构化结果压成一行行文字，给规划和下一轮模型读。空结果返回空串。"""
    if not isinstance(turn, dict) or turn.get("schemaVersion") != SCHEMA_VERSION:
        return ""
    surface = "大屏" if turn.get("surface") == "screen" else "仪表盘"
    lines = [f"上一轮{surface} AI 配置结果：{turn.get('status') or ''}"]
    written = [item.get("name") or item.get("i") for item in turn.get("written") or [] if isinstance(item, dict)]
    if written:
        lines.append(f"已写入：{_names(written)}")
    elif turn.get("status") == TURN_STATUS_APPLIED:
        lines.append("已写入：无组件改动")
    for item in turn.get("skipped") or []:
        if isinstance(item, dict):
            label = item.get("name") or item.get("i") or "这一项"
            lines.append(f"已跳过：{label} 原因 {item.get('reason')} 后续动作 {item.get('action')}")
    for item in turn.get("pending") or []:
        if isinstance(item, dict):
            label = item.get("name") or item.get("i") or "整份方案"
            detail = f" 补充 {item['detail']}" if item.get("detail") not in (None, "") else ""
            lines.append(f"未写入待处理：{label} 原因 {item.get('reason')} 后续动作 {item.get('action')}{detail}")
    for item in turn.get("advisories") or []:
        if isinstance(item, dict):
            lines.append(f"对照提示：{item.get('detail') or item.get('reason')} 后续动作 {item.get('action')}")
    if turn.get("coverage") == "unchecked":
        lines.append("上一轮的语义对照没有跑成，那次没有核对；不要把没有核对说成已经核对。")
    sampling = turn.get("sampling")
    if isinstance(sampling, dict) and sampling.get("applied") is False:
        lines.append("当前网关不支持自定义温度，本轮没有改温度；这不能代替确定性校验。")
    return "\n".join(line for line in lines if line)


def next_turn_context(conversation_key: str, user_info) -> str:
    return render_previous_turn_result(recall_turn_result(conversation_key, user_info))
