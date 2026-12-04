"""运营分析仪表盘工具。

用当前用户身份检索运营分析数据源，并把校验通过的方案应用到当前仪表盘。

说明：本模块 docstring 仅供 parse_tools_yml 入库与界面展示；
给大模型的调用约束写在各 @tool(description=...) 中，运行时从代码加载。
"""

import asyncio
import os
from concurrent.futures import ThreadPoolExecutor

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from apps.core.logger import opspilot_logger as logger
from apps.opspilot.metis.llm.tools.rpc_identity import resolve_rpc_user_info
from apps.opspilot.services.skill_channel_tool_organization import OrganizationChoiceRequired
from apps.rpc.base import AppClient, RpcClient

CONSTRUCTOR_PARAMS = []
_PROPOSAL_SCHEMA_HINT = (
    'proposal 必须是 schemaVersion 为 "1.0" 的对象。'
    "组件放在 layout，每项用 valueConfig.chartType 和 valueConfig.dataSource；"
    "dataSource 只能填 search_data_sources 返回的数字 id。"
    "single 和 gauge 没有 scalarCalc 时，selectedFields 必须填写该数据源 fields 里的一个 name，不能为空。"
    "pie 的 dimensionField 与 valueField 成对。table 和 eventTable 用 tableConfig.columns 写列，不要用 selectedFields。"
    "禁止使用 title、panels、chart_type、data_source_id。"
    "按这个结构改完再调用一次，不要原样重试。"
)
_SEARCH_HINT = (
    "一张盘要混用不同数据源。概览源最多两个 single 或 gauge，其余组件必须改用目录里 pie、topN、line、table 的其他 dataSource，不要把同一个源的每个数字都做成卡片。"
    "dataSource 只能填 candidates[].id，字段只能填 fields[].name，禁止编造数字或字段名。"
    "组件 name 用 fields[].title 的中文，description 用 fields[].description，不要把英文字段名当成标题。"
    "chartType 必须属于该数据源的 chart_type。一张盘要混用目录里实际支持的 single、gauge、line、bar、pie、table、topN，不要全部做成 single。"
    "single 和 gauge 没有 scalarCalc 时 selectedFields 必须包含一个字段，不能为空。pie 的 dimensionField 与 valueField 成对。table 用 tableConfig.columns。"
    "layout 是扁平数组，禁止 row、children。filters 不写就保留筛选定义，写 [] 也不清空，不能用 removed 删除定义。"
    "filterValues 写 null、空字符串或空数组才清空当前选中值。groups 不写就保留分组。"
    "画布固定 24 列。同一行 w 之和不得超过 24，且每个组件 x+w 不超过 24。已写好的坐标能放进 24 列就原样保留，不要再乘 2。"
    "一行 N 个时 w 为 24//N，不能整除时把余数分给靠前的组件。没写坐标的新组件按一行三个、每个宽 8 排列。用户说几列就按几列排。"
    "没有特别要求时，single 和 gauge 的 h 用 3，line、bar、pie、topN、table 的 h 用 4。用户指定某个组件高度时，按该数字写 h。"
    "按这份目录调用一次 prepare_dashboard_proposal，页面会写入画布。"
    "不要反复检索，不要只写文字，不要让用户手工添加。"
)
_INPUT_CONTROL_HINT = (
    "参数控件可以是下拉 control=select，或单选 control=radio。自由文本不要写 optionsSource。单选不要写 multiple。"
    "选项可以是检索到的动态源 {type:dynamic, sourceId, valueField, labelField}。sourceId 必须来自检索结果，两个字段必须是该源 fields[].name。"
    "也可以是自定义选项 {type:static, staticItems:[{label, value}, ...]}。不用检索，也不要写 sourceId。"
    "自定义选项至少一项，每项 label 和 value 都要填，选项值不能重复。"
    "选项查询要带上游时，在 optionsSource.queryParams 写 {参数名: {ref: 其它参数name}}，整值引用，禁止把 $name$ 和字面量拼成一个字符串。"
    "改选项源时若不写 queryParams，会留下画布上的旧上游。要清空上游，写 queryParams: {}。"
    "组件上的字符串下拉或单选可写 componentSwitch: true，一张卡最多一个。不支持的图不要写。"
    "不写 componentSwitch 会保留画布上的开关，关掉写 componentSwitch: false。"
    "筛选参数可以配下拉、单选和自定义选项，但不能开组件内切换。"
)
_OPTION_SOURCE_HINT = ("参数要不要从列表里选，由你根据参数别名、说明和 optionSources 的名称、说明决定。服务端不会替你选列表。") + _INPUT_CONTROL_HINT
_DATASOURCE_MISS_HINT = (
    "这些 dataSource 不存在。不要改试 1、2、10、20、100、200 或其他未列出的数字。"
    "只能使用 sources 里的 id，selectedFields 只能填该条 fields 里的名字。"
    "layout 必须是扁平组件数组，禁止 row 和 children。按 sources 改完再调用一次。"
)
_PROPOSAL_APPLIED_HINT = "方案已校验通过，已返回当前画布的应用动作。不要再次调用 prepare_dashboard_proposal。" "本轮搭盘步骤已完成，用组件和数据源名称简短说明结果，不要写数据源数字 id；画布草稿由用户点击保存后持久化。"
_CATALOG_HINT = (
    "这是数据源目录咨询。根据 candidates 的 name、desc、chart_type、fields、params 直接回答。"
    "回答和推荐都只用名称，禁止写 id=数字。推荐要写成「优先用受控监控指标趋势」，不要写「优先用 id=54」。"
    "上文出现过的数字 id 也不要再写。chart_type 为空表示该源只提供选项、不出图。"
    "不要调用 prepare_dashboard_proposal，不要改当前画布。"
)
_CATALOG_EMPTY_HINT = "目录里没有符合这个问题的数据源。直接告诉用户没有，不要调用 prepare_dashboard_proposal，也不要改画布。"
_PROPOSAL_PENDING_HINT = (
    "方案未应用。根据 pending 中的 index 定位 layout 组件并修正，禁止原样重试。"
    "datasource_not_found：使用本轮检索候选的数字 id；已有候选时不要让用户提供数据源。"
    "required_param：在 valueConfig.dataSourceParams 中补齐对应 name 的 value；"
    "只能使用已知值或声明的默认值，确实缺少业务参数时再向用户询问该参数。"
)


def _caller(config: RunnableConfig | None):
    try:
        return resolve_rpc_user_info(config, "运营分析")
    except ValueError as exc:
        return exc


def _rpc():
    if os.getenv("IS_LOCAL_RPC", "0") == "1":
        return AppClient("apps.operation_analysis.nats.nats")
    return RpcClient()


def _run_dashboard_rpc(method: str, **kwargs):
    from apps.operation_analysis.nats.auth import sign_dashboard_request

    kwargs["_internal_auth"] = sign_dashboard_request(kwargs.get("team_id"), method, kwargs.get("user_info"))

    def _call():
        return _rpc().run(method, **kwargs)

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return _call()
    # RpcClient.run 内部是 asyncio.run。对话节点已经在事件循环里，直接调用会失败。
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(_call).result()


def _ok(data) -> dict:
    return {"success": True, "data": data}


def _fail(message: str) -> dict:
    return {"success": False, "error": message}


def _log_rpc_failure(method: str, exc: BaseException) -> None:
    """记录 RPC 失败。异常正文可能含响应，日志只留类型和原始调用栈。"""
    logger.error(
        "event=dashboard_tool_rpc_failed method=%s failed_stage=%s error_type=%s",
        method,
        "rpc",
        type(exc).__name__,
        exc_info=(RuntimeError, RuntimeError("dashboard tool rpc failed"), exc.__traceback__),
    )


def _reject_non_object_list(value, message: str):
    if not isinstance(value, list) or not value or any(not isinstance(item, dict) for item in value):
        return _fail(message)
    return None


def _public_field(field) -> dict | None:
    if isinstance(field, str) and field:
        return {"name": field}
    if not isinstance(field, dict) or not field.get("name"):
        return None
    item = {"name": str(field["name"])}
    title = str(field.get("title") or "").strip()
    description = str(field.get("description") or field.get("desc") or "").strip()
    if title and title != item["name"]:
        item["title"] = title
    if description and description not in {item["name"], item.get("title")}:
        item["description"] = description
    if field.get("type"):
        item["type"] = field["type"]
    return item


def _public_candidate(candidate: dict, *, include_id: bool = True) -> dict:
    fields = []
    for field in candidate.get("fields") or []:
        public = _public_field(field)
        if public:
            fields.append(public)
    item = {
        "name": candidate.get("name") or "",
        "chart_type": list(candidate.get("chart_type") or []),
        "fields": fields,
    }
    if include_id:
        item["id"] = candidate.get("id")
    tags = [str(tag) for tag in (candidate.get("tags") or []) if tag not in (None, "")]
    if tags:
        item["tags"] = tags
    desc = str(candidate.get("desc") or "").strip()
    if desc:
        item["desc"] = desc
    params = []
    for param in candidate.get("params") or []:
        if not isinstance(param, dict) or not param.get("name"):
            continue
        public = {
            "name": str(param["name"]),
            "alias": str(param.get("alias_name") or param.get("alias") or param["name"]),
            "type": str(param.get("type") or "string"),
            "filterType": str(param.get("filterType") or "params"),
        }
        if param.get("default") not in (None, ""):
            public["default"] = param.get("default")
        params.append(public)
    if params:
        item["params"] = params
    return item


def _public_search_result(result: dict, *, catalog: bool = False) -> dict:
    raw = [item for item in (result.get("candidates") or []) if isinstance(item, dict) and item.get("id") is not None]
    public = [_public_candidate(item, include_id=not catalog) for item in raw]
    ids = ",".join(str(item.get("id")) for item in public)
    data = {"candidates": public, **({"catalog": True} if catalog else {})}
    option_sources = []
    if not catalog:
        option_sources = [
            _public_candidate(item) for item in (result.get("optionSources") or []) if isinstance(item, dict) and item.get("id") is not None
        ]
        if option_sources:
            data["optionSources"] = option_sources
    payload = _ok(data)
    if catalog:
        hint = _CATALOG_HINT
    else:
        hint = f"调用 prepare_dashboard_proposal 时 dataSource 必须填这些数字 id，不能填名称：{ids}。" + _SEARCH_HINT + "画布写入后，回复用户只用数据源名称。" if ids else _SEARCH_HINT
        if option_sources:
            hint += _OPTION_SOURCE_HINT
    payload["_next_step_hint"] = hint
    return payload


def _flatten_layout(proposal: dict) -> dict:
    layout = proposal.get("layout")
    if not isinstance(layout, list):
        return proposal
    flat: list = []

    def visit(items):
        for item in items:
            if not isinstance(item, dict):
                flat.append(item)
                continue
            children = item.get("children")
            config = item.get("valueConfig") if isinstance(item.get("valueConfig"), dict) else {}
            if isinstance(children, list) and children and not config.get("chartType") and not config.get("sceneWidgetType"):
                visit(children)
                continue
            flat.append(item)

    visit(layout)
    if flat == layout:
        return proposal
    return {**proposal, "layout": flat}


def _names(values) -> str:
    return ",".join(str(item) for item in values or [] if item not in (None, ""))


def _unknown_field_hint(result: dict) -> str:
    lines = []
    for item in result.get("pending") or []:
        if not isinstance(item, dict):
            continue
        allowed = _names(item.get("allowedFields"))
        rejected = _names(item.get("fields"))
        if allowed:
            lines.append(f"组件 {item.get('index')} 不能用 {rejected}，只能用 {allowed}")
    if not lines:
        return "字段名不存在。selectedFields 只能填 pending.allowedFields，不要自造中文别名，也不要改 dataSource。"
    return "字段名不存在。" + "；".join(lines) + "。selectedFields 改成这些英文名字再调用一次，不要自造 CI数量 这类别名。"


def _model_failure(result: dict) -> dict:
    slim = {key: result[key] for key in ("ok", "reason", "pending", "sources") if key in result}
    return slim or result


@tool(
    description=(
        "检索当前组织可用于搭建运营分析仪表盘的数据源。"
        "返回的 candidates[].id 是唯一合法的 dataSource，fields[].name 是唯一合法字段名，禁止编造。"
        "组件标题用 fields[].title，说明用 fields[].description。"
        "chart_type 是该数据源允许的图表。一张盘要混用目录里实际支持的类型，不要全部做成 single。"
        "概览源最多两个 single 或 gauge，其余改用 pie、topN、line、table 的其他数据源。"
        "用户在问有哪些数据源时，检索后直接用名称和说明回答，不要写出数据源数字 id，也不要调用 prepare_dashboard_proposal。"
        "optionSources 是不出图的列表。参数是否用某条列表做下拉，由你按语义决定，并写入 inputConfig.optionsSource.sourceId。"
        "用户要求搭建或修改仪表盘时，检索后的下一步才调用 prepare_dashboard_proposal，不要只回复文字，也不要让用户手工添加。"
    )
)
def search_data_sources(requirements: list[dict], config: RunnableConfig) -> dict:
    caller = _caller(config)
    if isinstance(caller, ValueError):
        return _fail(str(caller))
    from apps.operation_analysis.services.dashboard_proposal_service import is_datasource_catalog_question
    from apps.opspilot.metis.llm.tools.search_terms import user_message_from_config

    utterance = user_message_from_config(config)
    catalog = is_datasource_catalog_question(utterance)
    if catalog:
        requirements = [{"text": utterance, "purpose": "catalog"}]
    else:
        invalid = _reject_non_object_list(requirements, "requirements 必须是非空对象数组")
        if invalid:
            return invalid
    try:
        result = _run_dashboard_rpc(
            "search_dashboard_data_sources",
            requirements=requirements,
            team_id=caller["team"],
            user_info=caller,
        )
    except OrganizationChoiceRequired:
        raise
    except Exception as exc:
        _log_rpc_failure("search_dashboard_data_sources", exc)
        return _fail(str(exc))
    if not isinstance(result, dict):
        return _fail("运营分析返回了无效的检索结果")
    if result.get("candidates"):
        # 执行上下文只保留结果开头。目录必须完整落在这个窗口里，否则模型会改去猜 id。
        return _public_search_result(result, catalog=catalog)
    if catalog:
        payload = _ok({"candidates": [], "catalog": True})
        payload["_next_step_hint"] = _CATALOG_EMPTY_HINT
        return payload
    return _ok(result)


def _applied_with_skips_hint(skipped) -> str:
    reasons = {item.get("reason") for item in skipped if isinstance(item, dict)}
    noted = {
        "dashboard-no-auto-scroll",
        "options-source-invalid",
        "static-options-invalid",
        "component-switch-unsupported",
        "component-switch-extra",
        "component-switch-control",
    }
    parts = []
    if reasons - noted:
        parts.append("部分组件因缺必填没有放进将要应用的方案，原因在 skipped，页面也会提示。" "其余已经返回页面应用动作。不要把被跳过的组件原样再提交。")
    if "dashboard-no-auto-scroll" in reasons:
        parts.append("仪表盘没有自动滚动。autoScroll 和 scrollSeconds 已去掉，组件其余配置已写入。" "用户若点名要自动滚动，告诉他要到大屏画布里使用，不要再写这两项。")
    if "options-source-invalid" in reasons:
        parts.append("选项源不在检索结果里，或 valueField、labelField 不是该源字段。" "这次的 optionsSource 已去掉，control 等其它 inputConfig 仍写入。不要再提交这个无效来源。")
    if "static-options-invalid" in reasons:
        parts.append("自定义选项为空、缺 label 或 value，或选项值重复。" "这次的 optionsSource 已去掉，其它 inputConfig 仍写入。不要再交这份选项。")
    if reasons & {"component-switch-unsupported", "component-switch-extra", "component-switch-control"}:
        parts.append("组件内切换没有写上。这种图不能用、控件不是下拉或单选，或筛选参数不能开。" "其它配置已写入。不写 componentSwitch 会保留画布上的开关，关掉要写 false。")
    return "".join(parts)


@tool(
    description=(
        "校验并应用运营分析仪表盘方案。通过后页面直接写入当前画布，不要再次调用。"
        'proposal.schemaVersion 固定为 "1.0"。layout 是扁平组件数组，禁止 row、children。'
        "dataSource 只能填 search_data_sources 返回的数字 id，字段只能填该数据源 fields 里的 name。"
        "chartType 必须属于该数据源的 chart_type。composedLineBar 例外：它不要求数据源声明这个类型，sources 恰好两路，每路只能是 line 或 bar，并带上该路 dataSource 和完整字段映射，不能嵌套合成图。"
        "方案没写到的已有组件都留下，包括普通数据卡和合成图。拆开合成图时用原组件 i 写成一张折线或柱状，再写另一张。删除任何组件都写 removed:true，不能靠省略来删除。"
        "合成图任一路查询失败或两类目没有交集时，只跳过这一张并提示，其余照常写入。部分重叠和单位不同直接写入，不弹确认。"
        "single、gauge 没有 scalarCalc 时 selectedFields 必须有一个字段。scalarCalc.method 可以是 count、avg、max、min、sum、latest，latest 还要 timeField。"
        "single 可写 descriptionField 和 singleStyle（showIcon、iconKey、iconPosition 为 left 或 right、iconSize、align）。"
        "gauge 可写 gaugeMin、gaugeMax、gaugeShape（semicircle 或 circle）。同时写了最小和最大时，最大必须大于最小。"
        "line、bar 写 dimensionField，数值用 valueField 或 valueFields。seriesField 不能和两个及以上 valueFields 同时写。"
        "柱状，以及写了 overlayFields 的折线，可写 displayLimit、sortByValue、stackBars。折线和柱状都可写 referenceLines。"
        "line 或 bar 可在同一次查询叠加另一种形状，这不是新的 chartType，数据源也不必声明叠加类型。"
        "overlayFields 是叠加数值，可与主数值重复，不能是类目列。只有一列时才能写 overlaySeriesField，多列再写系列会冲突。"
        "没有主类目和主数值时不能只写叠加。overlayRightAxis 为 true 才写 overlayUnit、overlayUnitId、overlayConversionFactor、overlayDecimalPlaces。"
        "这 7 个键不写就保留，写了就覆盖。overlayRightAxis 写 false 会关掉已有右轴并去掉右轴单位。清空只写 overlayFields:[]。"
        "改成两列及以上叠加时，必须同时把 overlaySeriesField 写成空字符串来清掉系列。"
        "不写这个键不会删掉画布上的旧系列，合并会被拦住，叠加不会更新。"
        "已叠加的图不要改成 composedLineBar，sources 里不要写 overlay 键。"
        "pie 的 dimensionField 与 valueField 成对，或 pieScalarFields 至少两项。可写 displayLimit、sortByValue，以及 unit、decimalPlaces、conversionFactor。"
        "table、eventTable 用 tableConfig.columns，字段是 key、title、visible、order、width。"
        "table 还可写 cellType、valueMappings、cellThresholdColors。eventTable 不要写单元格样式。"
        "列按 key 更新，没写到的原列保留。新 key 是新增列。删除列写 removed:true。可写 tableConfig.filterFields。不要把 table 的列写成 selectedFields。"
        "topN 写 topNLabelField、topNValueField，可写 displayLimit。不要写 topNScalarFields、barMode、barMax。"
        "这三项写了也会被去掉，不会因此失败，也不单独警告。"
        "仪表盘没有自动滚动，不要写 autoScroll 或 scrollSeconds。"
        "用户点名要自动滚动时，告诉他要到大屏画布里使用。写了会被去掉，其余配置仍写入。"
        "multiValue 写 multiValueLabelField、multiValueValueField。"
        "eventTimeline 的 timeField 和 titleField 必填，description、category、status、link 可选，sortOrder 为 asc 或 desc，缺省 desc。"
        "radar 写 indicators，或同时写 arrayNameField 与 arrayValueField，可写 min、max。"
        "新建雷达必须带上指标或成对的数组字段。缺了就不写入这张，其余照常写入。改已有雷达时省略这些键表示保留。"
        "显式写成空指标则这张保持原样并提示。不要因为一张缺项让整份方案失败。"
        "cardList 的 titleField 必填，可写 leading、descriptionField、badgeField、trailingPrimaryField、trailingSecondaryField、layout。"
        "新建卡片必须写 titleField。前导 type 为 field 时 field 也不能空。缺了就不写入这张。"
        "改已有卡片时省略 titleField 表示保留。显式写成空标题或空前导字段则保持原样并提示。"
        "nodeGraph 的 identityMode 为 ip 或 service。source、target、value 必填，service 还要 targetPort。"
        "topologyMap 只写数据源、查询参数、filterBindings 和标题链接，没有字段角色。"
        "interaction、singleStyle、scalarCalc、filterBindings 写了就覆盖，不写就保留。名称和说明可写，标题可以插入筛选变量。"
        "图表类型和数据源都不变时，没写的键留在画布上，即使改了字段角色或 descriptionField。换图表类型或换数据源才整份替换。"
        "画布 24 列，同一行宽度之和不得超过 24。没写坐标的新组件每个宽 8。已有坐标能放进 24 列就原样保留。"
        "没有特别要求时，single 和 gauge 的 h 用 3，其余图表 h 用 4。用户指定高度时按该数字写 h。"
        "filters 不写就保留定义，写 [] 也不清空。可改已有项的 enabled、name、defaultValue、order、inputConfig，没写到的定义留下。"
        "removed 不能删除筛选定义。新增定义的 key 必须是画布组件数据源上真实存在的参数，不能自造对不上的筛选项。"
        "filterValues 是当前选中的值，不写就保留。某条 id 写 null、空字符串或空数组才清空该条当前值，不要靠改 defaultValue 假装清空。"
        "filterBindings 写了就覆盖，不写就保留。组件是否跟随某条全局筛选看 filterBindings。"
        "groups 不写就保留分组和入组关系。新建或改名写入 groups 的 i 和 name。解散一组写 removed:true。组件 groupId 写了才入组，null 才移出。"
        "refreshInterval 只能是 0、60000、300000、600000，不写则保持原值。"
        "otherConfig.dataVariables 可写数据变量，字段是 id、name、dataSourceId、valueField、params、filterBindings、paramInputs。"
        "写了会替换整份变量列表。不写 otherConfig 则保留已有变量。不要写 timeSelector。"
        "dashboard_id 用 current。用户要求搭建时必须调用本工具，不能只输出文字方案。"
    )
    + _INPUT_CONTROL_HINT
)
def prepare_dashboard_proposal(
    proposal: dict,
    dashboard_id: str = "current",
    config: RunnableConfig = None,
) -> dict:
    caller = _caller(config)
    if isinstance(caller, ValueError):
        return _fail(str(caller))
    from apps.operation_analysis.services.dashboard_proposal_service import is_datasource_catalog_question
    from apps.opspilot.metis.llm.tools.search_terms import user_message_from_config

    if is_datasource_catalog_question(user_message_from_config(config)):
        return _fail("当前问题是在查询数据源目录。根据检索候选直接回答名称、说明、图表和参数，不要生成或应用仪表盘方案。")
    if not isinstance(proposal, dict):
        return _fail("proposal 必须是对象")
    proposal = _flatten_layout(proposal)
    target_dashboard_id = str(dashboard_id or "current")
    try:
        result = _run_dashboard_rpc(
            "prepare_dashboard_proposal",
            proposal=proposal,
            team_id=caller["team"],
            user_info=caller,
        )
    except OrganizationChoiceRequired:
        raise
    except Exception as exc:
        _log_rpc_failure("prepare_dashboard_proposal", exc)
        return _fail(str(exc))
    if not isinstance(result, dict):
        return _fail("运营分析返回了无效的校验结果")

    prepared = result.get("proposal")
    if result.get("ok") is True and isinstance(prepared, dict):
        value = {"dashboardId": target_dashboard_id, "proposal": prepared}
        if result.get("skipped"):
            value["skips"] = result["skipped"]
        result = {
            **result,
            "pageAction": {"name": "dashboard_config_apply", "value": value},
        }
    hint = None
    if result.get("reason") in {"schema", "layout"}:
        hint = _PROPOSAL_SCHEMA_HINT
    elif result.get("reason") == "pending" and any(
        isinstance(item, dict) and item.get("reason") == "datasource_not_found" for item in (result.get("pending") or [])
    ):
        hint = _DATASOURCE_MISS_HINT
    elif result.get("reason") == "pending":
        hint = _PROPOSAL_PENDING_HINT
    elif result.get("reason") == "chart_type_mismatch":
        hint = "chartType 不在 pending.allowedChartTypes 里。改成允许的类型，字段只用 pending.fields，不要换一个没列出的 id。"
    elif result.get("reason") == "unknown_field":
        hint = _unknown_field_hint(result)
    elif result.get("reason") == "chart_type":
        hint = _PROPOSAL_SCHEMA_HINT + "layout 每一项都要有 valueConfig.chartType，不要用 row 或 children 包一层。"
    elif result.get("reason") == "incomplete_widget":
        hint = "组件字段不符合编辑器要求。按 pending.missing 补字段。single 和 gauge 不能提交空的 selectedFields，除非写了 scalarCalc。合成图 sources 必须是两路 line 或 bar。"
    elif result.get("reason") == "data_variable":
        hint = "dataVariables 不合法。dataSourceId 必须是检索到的数字 id，valueField 必须是该源字段。不改变量时不要写 otherConfig。"
    elif result.get("reason") == "group":
        hint = "groups 必须是对象数组。不改分组时不要写 groups。"
    elif result.get("ok") is False:
        hint = "方案未应用。根据 reason 和 pending 修正对应组件后再调用，禁止原样重试，也不要换成未检索到的 id。"
    elif result.get("ok") is True and result.get("skipped") and isinstance(result.get("pageAction"), dict):
        hint = _applied_with_skips_hint(result.get("skipped"))
    elif result.get("ok") is True and isinstance(result.get("pageAction"), dict):
        hint = _PROPOSAL_APPLIED_HINT
    data = result if result.get("ok") is True else _model_failure(result)
    # 成功结果保留完整 pageAction 给页面。失败结果去掉回显的 proposal，把 sources 留在截断窗口里。
    return {"_next_step_hint": hint, **_ok(data)} if hint else _ok(data)


__all__ = [
    "CONSTRUCTOR_PARAMS",
    "search_data_sources",
    "prepare_dashboard_proposal",
]
