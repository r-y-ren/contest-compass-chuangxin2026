"""仪表页"链路质量"卡片静态区块——重写规约详见 fn_docs/responsibility.md 域三十六功能块。

〔新增·演进轮⑫ 2026-11-15（R159）：档位-PER 关联呈现的页面层——R70
calibration_area 先例三件套（静态区块模块+serve_console instruments.html
追加挂载+mount_console_extensions 端点注册）；实测 PER 时间线+按
power_step 档位分段曲线；无实测数据如实空态不冒充。〕
"""
from __future__ import annotations

__all__ = ["build_link_quality_area"]


def build_link_quality_area() -> str:
    """仪表页链路质量卡片 HTML 区块（静态模板）。

    输入: 无 / 输出: str（含 section 锚点+内联 style/script 的区块模板，
    原生 fetch /api/link_quality——不依赖页面 Vue 实例）/ 错误: 无（纯模板）。
    """
    raise NotImplementedError("unimplemented:fn:build_link_quality_area")
