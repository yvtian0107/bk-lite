"""本轮意图决定允许的工具，检索后是否出方案跟意图走。"""

from apps.opspilot.metis.llm.agent.tool_execution_planner import ToolExecutionPlan, ToolExecutionStep, apply_canvas_intent_gate

_NAMES = {"search_data_sources", "prepare_dashboard_proposal", "prepare_screen_proposal", "resolve_dashboard_data_origin", "request_user_choice"}


def _plan(*steps):
    return ToolExecutionPlan(goal="改画布", steps=[ToolExecutionStep(objective=f"步骤{index}", tools=list(tools)) for index, tools in enumerate(steps)])


def _tools(plan):
    return [step.tools for step in plan.steps]


def test_catalog_question_never_gets_a_write_tool():
    gated = apply_canvas_intent_gate(
        _plan(["search_data_sources", "prepare_dashboard_proposal", "request_user_choice"]),
        _NAMES,
        max_steps=4,
        user_message="现在有哪些能监控接口流量的数据源",
    )
    assert _tools(gated) == [["search_data_sources"]]


def test_unclear_intent_asks_instead_of_preparing():
    gated = apply_canvas_intent_gate(
        _plan(["search_data_sources", "prepare_dashboard_proposal"]),
        _NAMES,
        max_steps=4,
        user_message="那个改一下",
    )
    assert _tools(gated) == [["search_data_sources"]]


def test_revise_keeps_asking_and_adds_prepare_only_after_search():
    only_search = apply_canvas_intent_gate(
        _plan(["search_data_sources"]),
        _NAMES,
        max_steps=4,
        user_message="把告警趋势的标题改成工单趋势",
    )
    assert _tools(only_search) == [["search_data_sources"], ["prepare_dashboard_proposal"]]
    no_search = apply_canvas_intent_gate(
        _plan(["request_user_choice"]),
        _NAMES,
        max_steps=4,
        user_message="把告警趋势的标题改成工单趋势",
    )
    assert _tools(no_search) == [["request_user_choice"]]


def test_revise_keeps_the_prepare_and_the_question_the_planner_chose():
    gated = apply_canvas_intent_gate(
        _plan(["search_data_sources", "request_user_choice"], ["prepare_dashboard_proposal"]),
        _NAMES,
        max_steps=4,
        user_message="把告警趋势的标题改成工单趋势",
    )
    assert _tools(gated) == [["search_data_sources", "request_user_choice"], ["prepare_dashboard_proposal"]]


def test_build_appends_prepare_and_keeps_the_user_question():
    gated = apply_canvas_intent_gate(
        _plan(["search_data_sources", "request_user_choice"]),
        _NAMES,
        max_steps=4,
        user_message="帮我搭建一个 CMDB 数据概览的仪表盘",
    )
    assert _tools(gated) == [["search_data_sources", "request_user_choice"], ["prepare_dashboard_proposal"]]
    assert gated.steps[-1].objective.startswith("只改用户这句话点名的配置")


def test_add_datasource_does_not_prepare_before_the_source_is_saved():
    gated = apply_canvas_intent_gate(
        _plan(["search_data_sources", "prepare_dashboard_proposal"]),
        _NAMES,
        max_steps=4,
        user_message="新增一个 mysql 数据源",
    )
    assert _tools(gated) == [["search_data_sources"]]
    assert all("prepare_dashboard_proposal" not in tools for tools in _tools(gated))


def test_screen_canvas_uses_the_screen_prepare_tool():
    gated = apply_canvas_intent_gate(
        _plan(["search_data_sources"], ["prepare_dashboard_proposal"]),
        _NAMES,
        max_steps=4,
        user_message="帮我在这张大屏上搭建一个告警趋势",
        screen_canvas=True,
    )
    assert _tools(gated) == [["search_data_sources"], ["prepare_screen_proposal"]]


def test_plans_without_canvas_tools_are_left_alone():
    plan = _plan(["cmdb_search_instances"])
    gated = apply_canvas_intent_gate(plan, {"cmdb_search_instances"}, max_steps=4, user_message="查一下主机")
    assert _tools(gated) == [["cmdb_search_instances"]]


def test_the_planner_prompt_states_the_intent_and_the_allowed_canvas_tools():
    from langchain_core.tools import tool

    from apps.opspilot.metis.llm.agent.tool_execution_planner import ToolExecutionPlanner

    @tool
    def search_data_sources(requirements: list[dict]) -> dict:
        """检索数据源。"""
        return {}

    @tool
    def prepare_dashboard_proposal(proposal: dict) -> dict:
        """应用仪表盘方案。"""
        return {}

    planner = ToolExecutionPlanner(llm=None)
    catalog_turn = planner._task_prompt(
        "现在有哪些能监控接口流量的数据源",
        "无",
        "无",
        [search_data_sources, prepare_dashboard_proposal],
    )
    assert "本轮意图：catalog" in catalog_turn
    assert "不要生成方案" in catalog_turn
    assert "不要求出方案" in catalog_turn

    build_turn = planner._task_prompt(
        "帮我搭建一个 CMDB 数据概览的仪表盘",
        "无",
        "无",
        [search_data_sources, prepare_dashboard_proposal],
    )
    assert "本轮意图：build" in build_turn
    assert "必须出方案" in build_turn

    unrelated = planner._task_prompt("查一下主机", "无", "无", [search_data_sources])
    assert "本轮意图" not in unrelated
