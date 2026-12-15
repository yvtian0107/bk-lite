"""本轮意图决定允许的工具。仪表盘和大屏共用这份约定。"""

import pytest

from apps.operation_analysis.services.ai_turn_intent import (
    ASK_TOOL,
    DASHBOARD_PREPARE_TOOL,
    INTENT_ADD_DATASOURCE,
    INTENT_BUILD,
    INTENT_CATALOG,
    INTENT_CLARIFY,
    INTENT_REVISE,
    INTENT_UNSUPPORTED,
    ORIGIN_TOOL,
    SCREEN_PREPARE_TOOL,
    SEARCH_TOOL,
    allowed_tools_for_intent,
    classify_turn_intent,
    intent_allows_canvas_write,
    intent_requires_prepare,
)


@pytest.mark.parametrize(
    ("utterance", "intent"),
    [
        ("现在有哪些能监控接口流量的数据源", INTENT_CATALOG),
        ("帮我列出所有数据源", INTENT_CATALOG),
        ("帮我搭建一个 CMDB 数据概览的仪表盘", INTENT_BUILD),
        ("在这张大屏上加一张告警趋势", INTENT_BUILD),
        ("把告警趋势的标题改成工单趋势", INTENT_REVISE),
        ("打开图例", INTENT_REVISE),
        ("把背景改成蓝色", INTENT_REVISE),
        ("把那个改大一点", INTENT_CLARIFY),
        ("新增一个 mysql 数据源", INTENT_ADD_DATASOURCE),
        ("嗯", INTENT_CLARIFY),
        ("那个", INTENT_CLARIFY),
        ("今天天气怎么样", INTENT_CLARIFY),
        ("帮我做个网络拓扑的 AI 配置", INTENT_UNSUPPORTED),
    ],
)
def test_turn_intent_is_decided_before_tools(utterance, intent):
    assert classify_turn_intent(utterance) == intent


def test_catalog_question_is_read_only_and_unclear_asks():
    assert allowed_tools_for_intent(INTENT_CATALOG) == frozenset({SEARCH_TOOL})
    assert intent_allows_canvas_write(INTENT_CATALOG) is False
    assert intent_allows_canvas_write(INTENT_CLARIFY) is False
    assert intent_requires_prepare(INTENT_CLARIFY) is False
    assert ASK_TOOL in allowed_tools_for_intent(INTENT_CLARIFY)
    assert intent_allows_canvas_write(INTENT_UNSUPPORTED) is False
    assert allowed_tools_for_intent(INTENT_UNSUPPORTED) == frozenset()


def test_only_canvas_write_intents_prepare_after_search():
    assert intent_requires_prepare(INTENT_BUILD) is True
    assert intent_requires_prepare(INTENT_REVISE) is True
    for intent in (INTENT_CATALOG, INTENT_CLARIFY, INTENT_ADD_DATASOURCE, INTENT_UNSUPPORTED):
        assert intent_requires_prepare(intent) is False


def test_revise_can_write_but_datasource_creation_cannot_prepare_first():
    revise = allowed_tools_for_intent(INTENT_REVISE)
    assert {DASHBOARD_PREPARE_TOOL, SCREEN_PREPARE_TOOL} <= revise
    assert intent_allows_canvas_write(INTENT_REVISE) is True
    create = allowed_tools_for_intent(INTENT_ADD_DATASOURCE)
    assert ORIGIN_TOOL in create
    assert DASHBOARD_PREPARE_TOOL not in create
    assert SCREEN_PREPARE_TOOL not in create


def test_unknown_intent_never_opens_a_write():
    assert allowed_tools_for_intent("something-else") == allowed_tools_for_intent(INTENT_CLARIFY)
    assert intent_allows_canvas_write("something-else") is False
