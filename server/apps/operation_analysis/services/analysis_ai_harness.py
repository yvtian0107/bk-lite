"""运营分析 AI 的本轮约定。

意图决定允许的工具，方案结构在进入业务逻辑前校验，失败原因映射固定后续动作。
语义对照和采样温度只记在本轮结果里，不单独决定能不能写入。
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from apps.core.logger import operation_analysis_logger as logger

TOOL_SAMPLING_TEMPERATURE = 0.2
TURN_CACHE_TTL = 12 * 60 * 60

INTENTS = ("read_only", "clarify", "catalog", "build", "revise", "add_datasource", "unsupported")
REVIEW_STATES = ("checked", "unchecked", "advisory", "not_requested")

DASHBOARD_PREPARE_TOOL = "prepare_dashboard_proposal"
SCREEN_PREPARE_TOOL = "prepare_screen_proposal"
SEARCH_TOOL = "search_data_sources"
ORIGIN_TOOL = "resolve_dashboard_data_origin"
CHOICE_TOOL = "request_user_choice"
CANVAS_WRITE_TOOLS = frozenset({DASHBOARD_PREPARE_TOOL, SCREEN_PREPARE_TOOL})
ANALYSIS_TOOLS = CANVAS_WRITE_TOOLS | {SEARCH_TOOL, ORIGIN_TOOL}

DASHBOARD_GRID_CONTRACT = "画布 24 列，同一行宽度之和不得超过 24。"
SCREEN_GEOMETRY_CONTRACT = "位置和大小是画布像素 x、y、w、h。"
INTENT_TOOL_RULE = "检索之后是否调用方案工具由本轮意图决定：只有搭建或修改已有内容才调用方案工具；" "询问、只看目录、数据源还没保存、以及不支持的能力都不要调用。" "不要为了补方案去掉 request_user_choice。"

DASHBOARD_TOP_LEVEL = frozenset(
    {
        "schemaVersion",
        "layout",
        "filters",
        "filterValues",
        "groups",
        "otherConfig",
        "refreshInterval",
        "name",
        "description",
    }
)
SCREEN_TOP_LEVEL = frozenset(
    {
        "schemaVersion",
        "screenId",
        "items",
        "viewport",
        "decorations",
        "filters",
        "filterValues",
        "groups",
    }
)
FORBIDDEN_TOP_LEVEL = frozenset(
    {
        "title",
        "panels",
        "chart_type",
        "data_source_id",
        "data_source",
        "rows",
        "children",
        "widgets",
        "row",
    }
)
DASHBOARD_LOCKED_MODES = frozenset({"share", "homepage", "playback", "render"})
SCREEN_LOCKED_MODES = frozenset({"share", "playback"})

# 失败、跳过、待处理。对照未跑成和采样未改温度另记在 review / temperature，不挡写入。
REASON_ACTIONS = {
    "write_scope": "retry",
    "intent_blocked": "stop",
    "rpc_failed": "stop",
    "dashboard_missing": "stop",
    "dashboard_target": "stop",
    "schema": "retry",
    "layout": "retry",
    "items": "retry",
    "filter": "retry",
    "group": "retry",
    "chart_type": "retry",
    "chart_type_mismatch": "retry",
    "unknown_field": "retry",
    "incomplete_widget": "retry",
    "same_source_composed": "retry",
    "icon_key": "retry",
    "param_option": "retry",
    "data_variable": "retry",
    "canvas_target": "retry",
    "screen_target": "stop",
    "pending": "ask_user",
    "awaiting_choice": "ask_user",
    "instruction_unclear": "ask_user",
    "param_value_rejected": "ask_user",
    "dashboard_locked": "stop",
    "screen_locked": "stop",
    "screen_missing": "stop",
    "instruction_gap": "retry",
    "radar-required": "skip",
    "card-title-required": "skip",
    "card-leading-required": "skip",
    "query-failed": "skip",
    "no-overlap": "skip",
    "filter-remove-ignored": "skip",
    "filter-unmatched": "skip",
    "dashboard-no-auto-scroll": "skip",
    "screen-chart-unsupported": "skip",
    "screen-scroll-unsupported": "skip",
    "screen-no-groups": "skip",
    "screen-target-unknown": "skip",
    "screen-viewport-invalid": "skip",
    "screen-chrome-invalid": "skip",
    "screen-widget-rejected": "skip",
    "overlay-series-conflict": "skip",
    "query-concat": "skip",
    "query-self": "skip",
    "query-missing": "skip",
    "query-type": "skip",
    "query-ambiguous": "skip",
    "query-cycle": "skip",
    "query-depth": "skip",
    "query-invalid": "skip",
    "options-source-invalid": "skip",
    "static-options-invalid": "skip",
    "component-switch-unsupported": "skip",
    "component-switch-extra": "skip",
    "component-switch-control": "skip",
    "group-unmatched": "skip",
}

_NOTICES = {
    "write_scope": "方案超出了本轮授权或与明确要求不符。只提交点名组件和字段，按要求修正后再试。",
    "intent_blocked": "本轮没有授权修改画布。不要调用方案工具。",
    "rpc_failed": "校验服务未返回有效结果。请稍后重新发起操作。",
    "dashboard_missing": "当前没有可定位的仪表盘，请打开目标仪表盘。",
    "dashboard_target": "方案目标与当前仪表盘不一致，未发送。",
    "schema": "方案结构不对。按列出的字段改完再提交，不要原样重试。",
    "layout": "组件要放在 layout 数组里。不要用 row 或 children 包一层。",
    "items": "大屏组件要放在 items 数组里，不要写 layout。",
    "filter": "filters 必须是对象数组。",
    "group": "groups 必须是对象数组。不改分组时不要写 groups。",
    "chart_type": "组件缺少合法的图表类型。补上 valueConfig.chartType，或只改已有组件的标题和尺寸。",
    "chart_type_mismatch": "图表类型不在该数据源允许的类型里。改成允许的类型后再提交。",
    "unknown_field": "字段不在该数据源的 fields 里。改成列出的字段名后再提交。",
    "incomplete_widget": "组件缺必填字段。按提示补上后再提交这一项。",
    "same_source_composed": "这两路是同一个数据源，不能做成合成图。改成折线或柱状，另一种形状写进 overlayFields。",
    "icon_key": "图标不在图标库里。没点名具体图标时写 cc-default，点了名字就用库里的 id。",
    "param_option": "参数值不在该参数自己的选项里。用列出的 value 重写后再提交。",
    "data_variable": "数据变量不合法。dataSourceId 用检索到的数字 id，valueField 用该源字段。",
    "canvas_target": "编号对不上当前画布，没有写入。用画布上的编号重写点名的组件。",
    "screen_target": "这份方案不是当前打开的大屏，没有写入。",
    "pending": "还有必填项没写上，向用户询问缺的那几项。",
    "awaiting_choice": "指定的来源有多条对得上。先列出名称和查询，等用户选定，选定前不要写入画布。",
    "instruction_unclear": "这句话有多种解法。先问清要哪一种，不要猜。",
    "param_value_rejected": "用户说的值不在可选项里。向用户说明，并把可选项列出来。",
    "dashboard_locked": "分享页、首页、轮播和订阅渲染不能改这张仪表盘。",
    "screen_locked": "分享页和轮播播放不能改这张大屏。",
    "screen_missing": "当前没有打开的大屏，方案没有写入。",
    "instruction_gap": "方案和原话还有差。按差的字段改完再提交。",
    "unchecked": "这次没有核对方案是否覆盖原话。",
    "advisory": "语义对照仅供参考，请核对可能遗漏的配置。",
    "prepared": "方案已生成，等待页面应用。以页面反馈为准，不要声称已修改或保存。",
    "applied": "页面已将方案应用到编辑态，尚未确认保存。",
    "partial": "页面只应用了部分改动，请根据当前画布检查遗漏。",
    "noop": "页面反馈画布没有发生变化。",
    "refused": "这次没有写入画布。",
}

_DATASOURCE_OBJECT_RE = re.compile(r"(?:新增|新建|添加|另建|单独建|再建|建一条|建一个).{0,24}(?:数据源|连接)")
_UNSUPPORTED_ANALYSIS_RE = re.compile(r"网络拓扑|架构图|导出|另存|(?:做|生成).{0,6}(?:一份|一张)?报表|报表(?:配置|生成|搭建)")
_VAGUE_EDIT_RE = re.compile(r"^(?:请|帮我|麻烦)?(?:把)?(?:那个|这个|它|这边|那里)?(?:图表|组件|图)?(?:再)?(?:改一下|调整一下|弄一下|处理一下|改改|看看)(?:吧|啊|呀|就行|就可以了)?$")
_QUESTION_RE = re.compile(r"怎么|如何|多少|几个|哪些|什么|为什么|能否|是否|[?？]|(?:吗|呢)[。！!]*$|只(?:想)?(?:看|问|告诉|解释|查询)|^(?:请)?(?:查看|查询|介绍|解释|告诉我)")
_NEGATED_RE = re.compile(r"(?:不要|不想|无需|禁止|不用|先别|别|不允许|不[改动删])[^，,。；;！!？?\n]*")
_CANVAS_RE = re.compile(r"仪表盘|大屏|看板|图表|组件|画布|数据源|搭盘")
_CANVAS_EDIT_RE = re.compile(r"图例|叠加|分组|高度|宽度|列宽|背景|滚动|标题|筛选|小数|阈值|单位|换算|颜色|主题|换掉|替换|右轴")
_ENVELOPE_ITEM_RE = ("children", "row", "panels")


def analysis_instruction(message: str) -> str:
    from apps.operation_analysis.services.dashboard_proposal_service import user_utterance

    return user_utterance(message).partition("## 大屏编辑状态")[0].partition("## 大屏组件编号")[0].strip()


def classify_analysis_turn(message: str) -> str:
    """只根据用户原话判断本轮允许的操作，页面数据不授予写权限。"""
    from apps.operation_analysis.services.dashboard_proposal_service import classify_dashboard_request, is_datasource_catalog_question

    utterance = analysis_instruction(message)
    if not utterance:
        return "none"
    positive = _NEGATED_RE.sub("", utterance).strip("，,。；;！! \n")
    if not positive:
        return "read_only"
    if is_datasource_catalog_question(positive):
        return "catalog"
    if _QUESTION_RE.search(positive):
        return "read_only"
    if _UNSUPPORTED_ANALYSIS_RE.search(positive):
        return "unsupported"
    if _DATASOURCE_OBJECT_RE.search(positive):
        return "add_datasource"
    if _VAGUE_EDIT_RE.fullmatch(positive):
        return "clarify"
    kind = classify_dashboard_request(positive)
    if kind in {"build", "extend"}:
        return "build"
    if kind != "none" or _CANVAS_EDIT_RE.search(positive):
        return "revise"
    return "read_only" if positive != utterance and _NEGATED_RE.search(utterance) else "none"


def is_analysis_task(message: str, available_names: set[str], extra: dict) -> bool:
    """在混合工具集里，仅凭注册了工具不能改变其他任务的模型参数或注入历史。"""
    if not available_names & ANALYSIS_TOOLS:
        return False
    text = analysis_instruction(message)
    if _CANVAS_RE.search(text):
        return True
    on_canvas = any(isinstance(extra.get(key), dict) for key in ("dashboard_canvas", "screen_canvas"))
    return on_canvas and bool(_CANVAS_EDIT_RE.search(text) or _VAGUE_EDIT_RE.fullmatch(text))


def follow_up_for_reason(reason: str) -> str:
    return REASON_ACTIONS.get(str(reason or ""), "retry")


def notice_for(reason: str) -> str:
    if follow_up_for_reason(reason) == "skip":
        return "方案已跳过部分配置，请查看跳过原因。"
    return _NOTICES.get(str(reason or ""), "请检查失败原因后再继续。")


def _actor_material(actor: dict | None) -> tuple[str, str]:
    identity = actor if isinstance(actor, dict) else {}
    user = str(identity.get("user") or identity.get("username") or "")
    team = str(identity.get("team") if identity.get("team") is not None else identity.get("team_id") or "")
    return user, team


def _turn_cache_key(conversation_key: str, actor: dict | None) -> str:
    user, team = _actor_material(actor)
    material = "\0".join((str(conversation_key or ""), user, team))
    return f"operation_analysis:analysis_turn:{hashlib.sha256(material.encode()).hexdigest()}"


def remember_analysis_turn(conversation_key: str, actor: dict | None, record: dict) -> None:
    if not str(conversation_key or "").strip() or not isinstance(record, dict):
        return
    from django.core.cache import cache

    try:
        cache.set(_turn_cache_key(conversation_key, actor), record, TURN_CACHE_TTL)
    except Exception as exc:
        logger.warning(
            "event=analysis_turn_store_failed correlation_id=%s failed_stage=cache error_type=%s",
            _turn_cache_key(conversation_key, actor).rsplit(":", 1)[-1][:16],
            type(exc).__name__,
        )


def recall_analysis_turn(conversation_key: str, actor: dict | None) -> dict | None:
    if not str(conversation_key or "").strip():
        return None
    from django.core.cache import cache

    try:
        value = cache.get(_turn_cache_key(conversation_key, actor))
    except Exception as exc:
        logger.warning(
            "event=analysis_turn_load_failed correlation_id=%s failed_stage=cache error_type=%s",
            _turn_cache_key(conversation_key, actor).rsplit(":", 1)[-1][:16],
            type(exc).__name__,
        )
        return None
    return value if isinstance(value, dict) else None


def prior_turn_text(record: dict | None, *, canvas: dict | None = None, surface: str | None = None) -> str:
    if not record or (surface and surface != record.get("surface")):
        return ""
    if record.get("targetId") is not None:
        if not canvas or str(canvas.get(f"{surface}Id")) != str(record["targetId"]):
            return ""
    if record.get("outcome") == "prepared":
        receipt = (canvas or {}).get("lastWrite")
        if isinstance(receipt, dict) and record.get("proposalId") and receipt.get("proposalId") == record["proposalId"]:
            outcome = receipt.get("outcome")
            if outcome in ("applied", "partial", "noop", "refused"):
                record = {**record, "outcome": outcome, "notice": _NOTICES[outcome]}
    return "上一轮结构化结果：\n" + json.dumps(record, ensure_ascii=False)


def validate_proposal_envelope(proposal: Any, surface: str) -> dict | None:
    """非法顶层键和非法信封在进入 RPC 前拒绝，并指出可改的字段。"""
    if surface not in {"dashboard", "screen"}:
        return _schema_error(["surface"], "只能校验仪表盘或大屏方案。")
    if not isinstance(proposal, dict):
        return _schema_error(["proposal"], "proposal 必须是对象。")
    allowed = DASHBOARD_TOP_LEVEL if surface == "dashboard" else SCREEN_TOP_LEVEL
    illegal = [key for key in proposal.keys() if key not in allowed or key in FORBIDDEN_TOP_LEVEL]
    if surface == "dashboard" and "items" in proposal and "layout" not in proposal:
        illegal.append("items")
    if surface == "screen" and "layout" in proposal and "items" not in proposal:
        illegal.append("layout")
    if proposal.get("schemaVersion") != "1.0":
        illegal.insert(0, "schemaVersion")
    illegal = list(dict.fromkeys(illegal))
    if illegal:
        names = "、".join(illegal)
        if surface == "dashboard":
            hint = f'改这些字段后再提交：{names}。schemaVersion 必须是 "1.0"。仪表盘用 layout，不要用 title、panels、row 或 children。'
        else:
            hint = f'改这些字段后再提交：{names}。schemaVersion 必须是 "1.0"。大屏组件放在 items，位置用像素。不要写 layout。'
        return _schema_error(illegal, hint)
    items_key = "layout" if surface == "dashboard" else "items"
    raw_items = proposal.get(items_key)
    if items_key in proposal and not isinstance(raw_items, list):
        return _schema_error([items_key], f"{items_key} 必须是数组。")
    if isinstance(raw_items, list):
        for item in raw_items:
            if not isinstance(item, dict):
                return _schema_error([items_key], f"{items_key} 中的组件必须是对象。")
            found = [key for key in _ENVELOPE_ITEM_RE if key in item]
            if "type" in item and (not isinstance(item["type"], str) or item["type"] in ("row", "container")):
                found.append("type")
            if found:
                return _schema_error(
                    found,
                    "不要用 row、children 或 panels 包组件。仪表盘把组件直接放进 layout，大屏放进 items。",
                )
    return None


def _schema_error(fields: list[str], hint: str) -> dict:
    return {
        "ok": False,
        "reason": "schema",
        "action": "retry",
        "fields": fields,
        "pending": [{"fields": fields, "hint": hint}],
        "hint": hint,
    }


def analysis_sampling_plan(model_name: str, vendor_type: str = "") -> tuple[str, float | None]:
    """网关已知会拒绝温度时不改温度。其余工具调用轮次用固定低温。"""
    from apps.opspilot.metis.llm.common.llm_client_factory import _is_fixed_unit_temperature_model

    if _is_fixed_unit_temperature_model(model_name, vendor_type):
        return "unchanged", None
    return "lowered", TOOL_SAMPLING_TEMPERATURE


def is_temperature_rejection(exc: BaseException) -> bool:
    text = str(exc or "").casefold()
    if "temperature" not in text:
        return False
    return any(token in text for token in ("unsupported", "unknown parameter", "not supported", "invalid", "unrecognized", "400"))


async def ainvoke_with_sampling(primary, messages, config, *, fallback, state: dict):
    """先按计划的温度调用。网关拒绝该参数时，不带自定义温度再试一次。"""
    if "fallback_client" in state:
        return await state["fallback_client"].ainvoke(messages, config=config)
    try:
        return await primary.ainvoke(messages, config=config)
    except Exception as exc:
        if state.get("temperature") == "unchanged" or fallback is None or not is_temperature_rejection(exc):
            raise
        state["temperature"] = "unchanged"
        client = fallback() if callable(fallback) else fallback
        state["fallback_client"] = client
        return await client.ainvoke(messages, config=config)


def _entry(reason: str, **extra) -> dict:
    item = {"reason": reason, "action": follow_up_for_reason(reason)}
    item.update(extra)
    return item


def build_turn_record(
    *,
    intent: str,
    surface: str,
    outcome: str,
    review: str = "checked",
    temperature: str | None = None,
    reasons: list | None = None,
    skips: list | None = None,
    fields: list | None = None,
    advisory: list | None = None,
) -> dict:
    entries = []
    for reason in reasons or []:
        if isinstance(reason, dict):
            code = str(reason.get("reason") or "")
            if not code:
                continue
            extra = {key: value for key, value in reason.items() if key not in {"reason", "action"}}
            entries.append(_entry(code, **extra))
        elif reason:
            entries.append(_entry(str(reason)))
    for skip in skips or []:
        if not isinstance(skip, dict):
            continue
        code = str(skip.get("reason") or "")
        if not code:
            continue
        entries.append(
            _entry(
                code,
                **{key: skip.get(key) for key in ("i", "name") if skip.get(key) not in (None, "")},
            )
        )
    if fields:
        error = next((item for item in entries if item["reason"] == "schema"), None)
        if error is not None:
            error["fields"] = list(fields)
    notices = ["本轮没有改画布。" if outcome == "noted" else _NOTICES[outcome]]
    seen = set()
    for item in entries:
        text = notice_for(item["reason"])
        if text not in seen:
            seen.add(text)
            notices.append(text)
    if review == "unchecked":
        notices.append(_NOTICES["unchecked"])
    elif review == "advisory":
        notices.append(_NOTICES["advisory"])
        quotes = [str(item) for item in advisory or [] if str(item or "").strip()]
        if quotes:
            notices.append("对照提示这些原话片段还没看到对应字段：" + "；".join(quotes) + "。")
    record = {
        "intent": intent if intent in INTENTS else "clarify",
        "surface": surface,
        "outcome": outcome,
        "review": review if review in REVIEW_STATES else "unchecked",
        "entries": entries,
        "notice": "".join(notices),
    }
    if temperature in {"lowered", "unchanged"}:
        record["temperature"] = temperature
    return record


def _step_tools(steps) -> set[str]:
    return {tool for step in steps for tool in (step.tools or [])}


def _without_tools(plan, blocked: set[str]):
    steps = []
    for step in plan.steps:
        tools = [tool for tool in step.tools if tool not in blocked]
        if not tools:
            continue
        if tools != list(step.tools):
            steps.append(step.model_copy(update={"tools": tools}))
        else:
            steps.append(step)
    return steps


def gate_analysis_tool_plan(plan, *, message: str, available_names: set[str], screen_canvas: bool, max_steps: int, on_canvas: bool = False):
    """只收敛运营分析步骤。追问优先于写入，未授权当前画布工具时不切换画布。"""
    from apps.opspilot.metis.llm.agent.tool_execution_planner import _DASHBOARD_PREPARE_OBJECTIVE, _SCREEN_PREPARE_OBJECTIVE, ToolExecutionStep

    planned = _step_tools(plan.steps)
    if not available_names & ANALYSIS_TOOLS or (planned - {CHOICE_TOOL} and not planned & ANALYSIS_TOOLS):
        return plan
    intent = classify_analysis_turn(message)
    instruction = analysis_instruction(message)
    if not planned & ANALYSIS_TOOLS:
        mixed = available_names - ANALYSIS_TOOLS - {CHOICE_TOOL}
        if intent == "none" or (mixed and not (on_canvas or screen_canvas or _CANVAS_RE.search(instruction))):
            return plan

    def finish(steps):
        return plan.model_copy(update={"steps": steps[:max_steps]})

    if intent not in {"build", "revise"}:
        blocked = CANVAS_WRITE_TOOLS if intent == "add_datasource" else CANVAS_WRITE_TOOLS | {ORIGIN_TOOL}
        kept = _without_tools(plan, blocked)
        if intent == "catalog" and SEARCH_TOOL in available_names and SEARCH_TOOL not in planned:
            kept.insert(0, ToolExecutionStep(objective="检索当前组织可见的数据源目录", tools=[SEARCH_TOOL]))
        if intent in {"clarify", "none"} and CHOICE_TOOL in available_names and CHOICE_TOOL not in planned:
            kept = kept[: max_steps - 1] + [ToolExecutionStep(objective="问清要改哪一项、改成什么，不要直接写画布", tools=[CHOICE_TOOL])]
        return finish(kept)

    prepare_tool = SCREEN_PREPARE_TOOL if screen_canvas else DASHBOARD_PREPARE_TOOL
    objective = _SCREEN_PREPARE_OBJECTIVE if screen_canvas else _DASHBOARD_PREPARE_OBJECTIVE
    prepare = ToolExecutionStep(objective=objective, tools=[prepare_tool])
    # 已经说清的修改只走当前画布的方案工具。换数据源仍允许先检索。
    direct = intent == "revise" and "数据源" not in _NEGATED_RE.sub("", instruction)
    kept = _without_tools(plan, ANALYSIS_TOOLS if direct else CANVAS_WRITE_TOOLS)
    if prepare_tool in available_names and (direct or planned & (CANVAS_WRITE_TOOLS | {SEARCH_TOOL})):
        kept.append(prepare)
    return finish(kept)
