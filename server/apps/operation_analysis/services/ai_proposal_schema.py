"""运营分析 AI 配置的方案结构。

仪表盘和大屏共用一份结构定义：入参在调用前按它校验，工具说明和 tools.yml
目录展示也从它取字段名和列数，避免出现「目录写 12 列、运行时写 24 列」这种漂移。
"""

from __future__ import annotations

SCHEMA_VERSION = "1.0"

SURFACE_DASHBOARD = "dashboard"
SURFACE_SCREEN = "screen"

DASHBOARD_PROPOSAL_SCHEMA = {
    "surface": SURFACE_DASHBOARD,
    "body": "layout",
    "gridColumns": 24,
    "required": ("schemaVersion", "layout"),
    "fields": {
        "schemaVersion": 'schemaVersion 固定为 "1.0"。',
        "layout": "layout 是扁平组件数组，禁止 row、children。",
        "filters": "filters 不写就保留定义，写 [] 也不清空。",
        "filterValues": "filterValues 是当前选中的筛选项值。",
        "groups": "groups 不写就保留分组和入组关系。",
        "refreshInterval": "refreshInterval 只能是 0、60000、300000、600000。",
        "otherConfig": "otherConfig.dataVariables 可写数据变量。",
    },
    "tolerated": (),
}

SCREEN_PROPOSAL_SCHEMA = {
    "surface": SURFACE_SCREEN,
    "body": "items",
    "required": ("schemaVersion", "items"),
    "fields": {
        "schemaVersion": 'schemaVersion 固定为 "1.0"。',
        "items": "组件放在 items，位置是画布像素 x、y、w、h，可写 zIndex。不要写 layout。",
        "viewport": "viewport 可写设计尺寸、背景、主题和适配方式。",
        "decorations": "decorations 可写标题和时钟开关。",
        "filters": "filters 不写就保留定义，写 [] 也不清空。",
        "filterValues": "filterValues 是当前选中的筛选项值。",
    },
    # 大屏不写分组。写上了不整份拒绝，按既有规则去掉并提示。
    "tolerated": ("groups",),
}

_SCHEMAS = {SURFACE_DASHBOARD: DASHBOARD_PROPOSAL_SCHEMA, SURFACE_SCREEN: SCREEN_PROPOSAL_SCHEMA}


def proposal_schema(surface: str) -> dict:
    return _SCHEMAS.get(str(surface or ""), DASHBOARD_PROPOSAL_SCHEMA)


def grid_columns(surface: str = SURFACE_DASHBOARD) -> int | None:
    """仪表盘网格列数。大屏用像素，没有列数。"""
    return proposal_schema(surface).get("gridColumns")


def schema_field_hint(surface: str) -> str:
    """给工具说明用：这份结构的字段和列数。"""
    schema = proposal_schema(surface)
    parts = [schema["fields"][key] for key in schema["fields"]]
    columns = schema.get("gridColumns")
    if columns:
        parts.append(f"画布固定 {columns} 列。")
    return "".join(parts)


def validate_proposal_structure(proposal, surface: str) -> dict:
    """调用前按同一份结构校验方案入参。

    只看外层信封：版本、必需的组件数组和顶层键。组件细节仍由确定性校验负责。
    不认识的顶层键按 schema 拒绝，并把允许的键交回给模型。
    """
    schema = proposal_schema(surface)
    body_key = schema["body"]
    if not isinstance(proposal, dict):
        return {"ok": False, "reason": "schema", "pending": []}
    if proposal.get("schemaVersion") != SCHEMA_VERSION:
        return {"ok": False, "reason": "schema", "pending": []}
    allowed = set(schema["fields"]) | set(schema["tolerated"])
    unknown = sorted(key for key in proposal if key not in allowed)
    if unknown:
        return {"ok": False, "reason": "schema", "pending": [{"fields": unknown, "allowedFields": sorted(allowed)}]}
    if body_key not in proposal:
        return {"ok": False, "reason": "schema", "pending": []}
    if not isinstance(proposal.get(body_key), list):
        return {"ok": False, "reason": body_key, "pending": []}
    return {"ok": True, "reason": None, "pending": []}
