"""相对增益标定入口（自发自收档间差值）——重写规约详见 fn_docs/responsibility.md 域三十八功能块。

〔新增·演进轮⑫ 2026-11-15（R166）：run_leakage_calibration 三同构（入口/
表格式/看板）——B210 自发自收逐档（六档阶梯）采接收功率，档间差值落
calibrations/relative_gain.json（kind='relative_gain'，如实标"非绝对
dBm——档间差值口径"）；CLI 入口（缺省 b210 真发射——发射逐次授权，
--backend sim 演练形态沿 R100 安全提示口径）。〕
"""
from __future__ import annotations

__all__ = ["run_relative_gain_calibration"]


def run_relative_gain_calibration(request: dict) -> dict:
    """相对增益标定（六档档间差值表）。

    输入: request（dwell_s 等可选——档位序列沿阶梯缺省；backend 缺省 b210）
    输出: {'out_path': str, 'steps': int, 'deltas_db': list}（表已落盘）
    错误: 标定轮异常→如实拒（finally 停发射兜底沿 R100）
    """
    raise NotImplementedError("unimplemented:fn:run_relative_gain_calibration")
