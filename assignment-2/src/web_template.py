"""网页模板兼容层。

历史背景：网页模板最早写死在本模块（一个写死的 FlowBoard 研发任务看板），
后来重构为"规格驱动"的渲染器 ``web_render.py``：业务内容来自设计规格的
``web_app``，骨架统一。本模块保留 ``WEB_*`` 常量，供旧测试/代码兼容引用
——它们等于"默认规格"渲染出来的结果；真实链路请走
``acceptance.template_for(filename, spec)``，它会把本轮规格传进渲染器。
"""

from __future__ import annotations

from web_render import (
    DEFAULT_APP,
    STYLES_CSS,
    build_model,
    render_app_js,
    render_index_html,
    render_test,
    render_web,
)

# 默认规格（即 DEFAULT_APP，无显式 web_app 时）下渲染出的网页，保持旧引用可用。
_DEFAULT_SPEC: dict = {}
_DEFAULT_MODEL = build_model(_DEFAULT_SPEC)

WEB_INDEX_HTML = render_index_html(_DEFAULT_MODEL)
WEB_STYLES_CSS = STYLES_CSS
WEB_APP_JS = render_app_js(_DEFAULT_MODEL)
WEB_TEST = render_test(_DEFAULT_MODEL)

__all__ = [
    "DEFAULT_APP", "STYLES_CSS", "build_model", "render_web",
    "render_index_html", "render_app_js", "render_test",
    "WEB_INDEX_HTML", "WEB_STYLES_CSS", "WEB_APP_JS", "WEB_TEST",
]
