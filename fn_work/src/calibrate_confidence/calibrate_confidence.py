"""识别置信度校准入口（temperature scaling）——重写规约详见 fn_docs/responsibility.md 域三十七功能块。

〔新增·演进轮⑫ 2026-11-15（R164）：独立校准集（与训练/考卷 run_id+sha
双层零交，B86 抽签纪律沿）上最小化 NLL 求温度 T；T+校准元数据写模型文件
calibration 节（不入 weights 哈希——train_meta 旁路先例沿）；读数原文
落档。演进轮④"校准留远期"在册行的兑现。〕
"""
from __future__ import annotations

__all__ = ["calibrate_confidence"]


def calibrate_confidence(request: dict) -> dict:
    """置信度校准（NLL 最优温度 T）。

    输入: request（model_path/index_path/domain/cal_size 缺省等）
    输出: {'T': float, 'ece_before': float, 'ece_after': float,
        'cal_ids': list, 'model_path': str}（T 与元数据已写模型 calibration 节）
    错误: 校准集不足/模型缺→TrainError 如实拒
    """
    raise NotImplementedError("unimplemented:fn:calibrate_confidence")
