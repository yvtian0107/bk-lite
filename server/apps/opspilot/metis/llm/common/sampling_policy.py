"""工具调用相关模型请求的采样策略。

画布配置这类工具调用请求用更低且确定的温度。网关拒绝自定义温度时保持请求可用，
并把「本轮没有改温度」记进结果，不能用降温度代替确定性校验。
"""

from __future__ import annotations

CANVAS_CALL_TEMPERATURE = 0.2

_TEMPERATURE_NEEDLES = ("temperature",)
_REJECTION_NEEDLES = (
    "not supported",
    "unsupported",
    "does not support",
    "invalid",
    "unknown parameter",
    "unrecognized",
    "400",
)


def is_temperature_rejection(exc) -> bool:
    """只有明确指向 temperature 的 4xx 才算网关拒绝这个字段。"""
    text = str(exc or "").casefold()
    if not any(needle in text for needle in _TEMPERATURE_NEEDLES):
        return False
    return any(needle in text for needle in _REJECTION_NEEDLES)


def plan_canvas_sampling(request, *, canvas_tools: bool) -> dict:
    """为这轮请求定温度。返回的 request 只在允许时才改。

    结果同时写进 extra_config.canvas_sampling，工具和本轮结果能读到这次实际用的温度。
    """
    from apps.opspilot.metis.llm.common.llm_client_factory import INTERNAL_SAMPLING_TEMPERATURE_KEY as KEY
    from apps.opspilot.metis.llm.common.llm_client_factory import resolve_gateway_temperature

    copy = getattr(request, "model_copy", None)
    extra = dict(getattr(request, "extra_config", None) or {})
    if not canvas_tools:
        return {"request": request, "requested": None, "temperature": getattr(request, "temperature", None), "applied": False}
    resolved = resolve_gateway_temperature(
        getattr(request, "model", ""),
        CANVAS_CALL_TEMPERATURE,
        getattr(request, "vendor_type", ""),
    )
    evidence = {
        "requested": CANVAS_CALL_TEMPERATURE,
        "temperature": resolved,
        "applied": resolved is not None,
    }
    extra["canvas_sampling"] = dict(evidence)
    if resolved is None:
        updated = copy(update={"extra_config": extra}) if callable(copy) else request
        return {"request": updated, **evidence}
    extra[KEY] = resolved
    lowered = copy(update={"temperature": resolved, "extra_config": extra}) if callable(copy) else request
    return {"request": lowered, **evidence}


def without_temperature(request):
    """重建用的请求：去掉自定义温度，网关拒绝时仍能调用。"""
    from apps.opspilot.metis.llm.common.llm_client_factory import INTERNAL_SAMPLING_TEMPERATURE_KEY as KEY

    copy = getattr(request, "model_copy", None)
    if not callable(copy):
        return request
    extra = dict(getattr(request, "extra_config", None) or {})
    extra.pop(KEY, None)
    return copy(update={"temperature": None, "extra_config": extra})


def render_sampling_note(sampling) -> str:
    """给模型和用户看的采样说明。没有降温度时明确写出来。"""
    if not isinstance(sampling, dict) or not sampling.get("requested"):
        return ""
    if sampling.get("applied") is True:
        return ""
    return "当前网关不支持自定义温度，本轮没有改温度；降温度不能替代确定性校验。"
