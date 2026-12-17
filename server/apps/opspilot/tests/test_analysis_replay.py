"""固定画布回放不同候选计划和工具入参。仅替换模型输出和 RPC 传输。"""

import pytest

from apps.operation_analysis.services import dashboard_proposal_service, screen_proposal_service
from apps.opspilot.metis.llm.agent.tool_execution_planner import ToolExecutionPlanner
from apps.opspilot.metis.llm.tools import ops_analysis_dashboard as tools

DASH = "prepare_dashboard_proposal"
SCREEN = "prepare_screen_proposal"
SEARCH = "search_data_sources"
TOOLKIT = [tools.prepare_dashboard_proposal, tools.prepare_screen_proposal, tools.search_data_sources]


@pytest.mark.parametrize("screen", [False, True])
@pytest.mark.parametrize("candidate", [[], [DASH], [SCREEN], [SEARCH], [SEARCH, SCREEN, DASH]])
def test_title_plan_has_one_destination(candidate, screen):
    payload = {"steps": [{"objective": "调整标题", "tools": [name]} for name in candidate]}
    plan = ToolExecutionPlanner(None)._normalize(payload, TOOLKIT, user_message="把 CPU 的标题改为负载", screen_canvas=screen)
    assert [step.tools for step in plan.steps] == [[SCREEN if screen else DASH]]


@pytest.mark.parametrize("message", ["不要改标题，只告诉我当前标题是什么", "当前仪表盘有几个组件？", "大屏背景怎么改？先别动", "不要创建仪表盘", "帮我导出这张仪表盘"])
def test_read_or_negation_never_adds_write(message):
    payload = {"steps": [{"objective": "查看", "tools": [SEARCH, DASH, SCREEN]}]}
    plan = ToolExecutionPlanner(None)._normalize(payload, TOOLKIT, user_message=message)
    assert {name for step in plan.steps for name in step.tools}.isdisjoint({DASH, SCREEN})


@pytest.fixture(params=["dashboard", "screen"])
def surface(request, monkeypatch):
    def local_rpc(method, **kwargs):
        service = dashboard_proposal_service if method == DASH else screen_proposal_service
        return getattr(service, method)(kwargs["proposal"], [], canvas=kwargs["canvas"], utterance=kwargs["utterance"])

    monkeypatch.setattr(tools, "_run_dashboard_rpc", local_rpc)
    return request.param


def run_proposal(surface, message, changes, *, mode="edit"):
    dashboard = surface == "dashboard"
    key, label = ("i", "name") if dashboard else ("id", "title")
    items = [{key: ident, "name": name, "kind": "widget", "chartType": "line"} for ident, name in [("a", "CPU"), ("b", "内存")]]
    canvas = {surface + "Id": 12, "mode": mode, "widgets" if dashboard else "items": items}
    config = {
        "configurable": {
            "caller_identity": {"username": "tester", "team_id": 7, "domain": "default", "include_children": False},
            "user_message": message,
            "extra_config": {surface + "_canvas": canvas},
        }
    }
    delta = [{key: ident, **{label if field == "title" else field: value for field, value in change.items()}} for ident, change in changes]
    proposal = {"schemaVersion": "1.0", "layout" if dashboard else "items": delta}
    tool = tools.prepare_dashboard_proposal if dashboard else tools.prepare_screen_proposal
    return tool.func(proposal, config=config)["data"]


@pytest.mark.parametrize("message", ["那个改一下", "新增一个 MySQL 数据源", "做一张网络拓扑", "只告诉我当前标题是什么", "不要修改标题"])
def test_direct_write_requires_edit_intent(surface, message):
    data = run_proposal(surface, message, [("a", {"title": "负载"})])
    assert "pageAction" not in data
    assert data["turn"]["outcome"] == "refused"


@pytest.mark.parametrize(
    "changes",
    [
        [("b", {"removed": True})],
        [("b", {"title": "负载"})],
        [("a", {"title": "负载", "h": 9})],
        [("a", {"title": "负载"}), ("b", {"removed": True})],
    ],
)
def test_title_change_cannot_change_other_fields_or_components(surface, changes):
    data = run_proposal(surface, "把 CPU 的标题改为负载", changes)
    assert "pageAction" not in data
    assert data["turn"]["outcome"] == "refused"


def test_explicit_height_mismatch_is_refused(surface):
    data = run_proposal(surface, "把 CPU 的高度改为20", [("a", {"h": 10})])
    assert "pageAction" not in data


def test_valid_delta_waits_for_matching_page(surface):
    data = run_proposal(surface, "把 CPU 的标题改为负载", [("a", {"title": "负载"})])
    assert str(data["pageAction"]["value"][surface + "Id"]) == "12"
    assert data["turn"]["outcome"] == "prepared"
    assert data["turn"]["proposalId"]
    assert "已写入" not in data["turn"]["notice"]


def test_read_only_canvas_refuses_valid_delta(surface):
    data = run_proposal(surface, "把 CPU 的标题改为负载", [("a", {"title": "负载"})], mode="share")
    assert data["reason"] == surface + "_locked"
    assert "pageAction" not in data
