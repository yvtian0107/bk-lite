"""运营分析 AI 配置的本轮意图与工具许可。

仪表盘和大屏共用这份约定：先定这一轮意图，再决定允许哪些工具。
正则只用来判断意图，不再只影响事后核对。
"""

from __future__ import annotations

import re

INTENT_CLARIFY = "clarify"
INTENT_CATALOG = "catalog"
INTENT_BUILD = "build"
INTENT_REVISE = "revise"
INTENT_ADD_DATASOURCE = "add_datasource"
INTENT_UNSUPPORTED = "unsupported"

INTENTS = (
    INTENT_CLARIFY,
    INTENT_CATALOG,
    INTENT_BUILD,
    INTENT_REVISE,
    INTENT_ADD_DATASOURCE,
    INTENT_UNSUPPORTED,
)

SEARCH_TOOL = "search_data_sources"
DASHBOARD_PREPARE_TOOL = "prepare_dashboard_proposal"
SCREEN_PREPARE_TOOL = "prepare_screen_proposal"
ORIGIN_TOOL = "resolve_dashboard_data_origin"
ASK_TOOL = "request_user_choice"

PREPARE_TOOLS = frozenset({DASHBOARD_PREPARE_TOOL, SCREEN_PREPARE_TOOL})

_ASK_OR_SEARCH = (ASK_TOOL, SEARCH_TOOL)
_CANVAS_WRITE = (SEARCH_TOOL, ORIGIN_TOOL, ASK_TOOL, DASHBOARD_PREPARE_TOOL, SCREEN_PREPARE_TOOL)

ALLOWED_TOOLS: dict[str, tuple[str, ...]] = {
    INTENT_CLARIFY: _ASK_OR_SEARCH,
    INTENT_CATALOG: (SEARCH_TOOL,),
    INTENT_BUILD: _CANVAS_WRITE,
    INTENT_REVISE: _CANVAS_WRITE,
    INTENT_ADD_DATASOURCE: (ORIGIN_TOOL, SEARCH_TOOL, ASK_TOOL),
    INTENT_UNSUPPORTED: (),
}

# 会写画布的意图（搭建、修改）在检索后必须出方案。
# 目录咨询、意图不清和新增数据源都不补方案，也不因此去掉向用户提问。
_INTENTS_REQUIRING_PREPARE_AFTER_SEARCH = frozenset({INTENT_BUILD, INTENT_REVISE})

_UNSUPPORTED_SURFACE_RE = re.compile(r"网络拓扑|关联拓扑|架构图|架构卡片|报表|report|导出|另存", re.I)
_CREATE_ACTION_RE = re.compile(r"搭建|搭一个|搭盘|做一个|搞一个|建一个|生成一个|新建|创建|新增|增加|添加|加上|再加|补充|加一张|加个|加一个")
_CANVAS_NOUN_RE = re.compile(r"仪表盘|看板|大屏|画布|盘")
_WIDGET_NOUN_RE = re.compile(r"图表|组件|卡片|折线|柱状|饼图|雷达|表格|排行|单值|多值|时间线|图")
_BUILD_GOAL_RE = re.compile(
    r"top\s*\d*|趋势|变化|走势|时间序列|分布|占比|比例|构成|明细|列表|清单|详情|" r"排行|排名|榜单|统计|计数|总数|数量|总量|概览|总览|概况|关系|依赖",
    re.I,
)
_EDIT_VERB_RE = re.compile(
    r"改成|改为|换成|换掉|替换|调整|调成|调大|调小|设成|设为|设置|" r"挪到|移到|移动|删除|删掉|去掉|移除|开启|关闭|打开|收起|隐藏|" r"排成|并排|交换|每行|一行|宽度|高度|标题|改名|重命名|布局|位置|尺寸|保留"
)
_TARGET_HINT_RE = re.compile(
    r"组件|图表|卡片|表格|列表|趋势|饼图|柱状|折线|单值|排行|指标|分组|" r"背景|主题|筛选|大屏|仪表盘|看板|画布|颜色|字体|列|" r"图例|坐标|轴|小数|单位|阈值|排序|叠加|字段|参数|列宽|行高|尺寸|" r"这个|那个|这些|那些|它|选中"
)


def _datasource_creation(message: str) -> bool:
    from apps.operation_analysis.services.dashboard_datasource_acquisition import _DATASOURCE_OBJECT_RE

    return bool(_DATASOURCE_OBJECT_RE.search(message))


def classify_turn_intent(message: str) -> str:
    """按用户这句话决定本轮意图。认不出具体要做什么时返回 clarify，交给用户澄清。"""
    from apps.operation_analysis.services.dashboard_proposal_service import is_datasource_catalog_question, user_utterance

    utterance = user_utterance(message)
    text = " ".join(str(utterance or "").split())
    if not text:
        return INTENT_CLARIFY
    if _UNSUPPORTED_SURFACE_RE.search(text):
        return INTENT_UNSUPPORTED
    if is_datasource_catalog_question(text):
        return INTENT_CATALOG
    if _datasource_creation(text):
        return INTENT_ADD_DATASOURCE
    creates_canvas = bool(_CREATE_ACTION_RE.search(text) and _CANVAS_NOUN_RE.search(text))
    adds_widget = bool(_CREATE_ACTION_RE.search(text) and _WIDGET_NOUN_RE.search(text))
    adds_goal = bool(_CREATE_ACTION_RE.search(text) and re.search(r"一[个张项]", text) and _BUILD_GOAL_RE.search(text))
    if _BUILD_GOAL_RE.search(text) and re.search(r"搭|建|做|生成|加", text) and _CREATE_ACTION_RE.search(text):
        return INTENT_BUILD
    if creates_canvas or adds_widget or adds_goal:
        return INTENT_BUILD
    if _EDIT_VERB_RE.search(text) and _TARGET_HINT_RE.search(text):
        return INTENT_REVISE
    return INTENT_CLARIFY


def allowed_tools_for_intent(intent: str) -> frozenset[str]:
    """本轮允许的工具。不认识的意图按询问处理，不放开写入。"""
    if intent not in ALLOWED_TOOLS:
        return frozenset(ALLOWED_TOOLS[INTENT_CLARIFY])
    return frozenset(ALLOWED_TOOLS[intent])


def intent_requires_prepare(intent: str) -> bool:
    """检索之后是否必须出方案。只有搭建为真。"""
    return intent in _INTENTS_REQUIRING_PREPARE_AFTER_SEARCH


def intent_allows_canvas_write(intent: str) -> bool:
    return bool(allowed_tools_for_intent(intent) & PREPARE_TOOLS)


def intent_prompt_line(intent: str) -> str:
    """给规划器和模型的一句话说明。两套画布共用同一份措辞。"""
    return {
        INTENT_CLARIFY: "本轮意图不清。只向用户问清要做什么，不要生成方案，也不要改画布。",
        INTENT_CATALOG: "本轮只是看数据源目录。只检索并按名称回答，不要生成方案。",
        INTENT_BUILD: "本轮是搭建。检索后必须生成方案，检索到的来源有多种解法时先让用户选。",
        INTENT_REVISE: "本轮是修改已有内容。只改用户点名的组件和字段，不强制在检索后出方案。",
        INTENT_ADD_DATASOURCE: "本轮是新增数据源。先核对并保存数据源，保存成功后才生成方案。",
        INTENT_UNSUPPORTED: "本轮要求的能力不在 AI 配置范围内。直接说明不支持，不要改画布。",
    }.get(intent) or ""
