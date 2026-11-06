"""发射段存在性判据纯函数——重写规约与签名意图详见 fn_docs/responsibility.md 域三十三功能块。

〔新增·演进轮⑨ 2026-11-06（R141）：真机识别修复——无发射段录音如实拒识，
不冒充七类之一。判据构成=门控维度（无有效 on 段）或能量维度（底噪级），
阈值常量沿 _DEGENERATE_* 同族量级实现定标；验收锚=a 级复核 B71 sweep 条
（runs/20261029-182148，0/350 块）拒识承载。〕
"""
from __future__ import annotations


def _emission_absent(feats: dict, nfft: int) -> bool:
    """_signal_features 产物 → 录音是否不存在可识别发射段（True=应拒识 no_signal）。

    - feats：13 键特征 dict（_signal_features 契约——缺键 KeyError 自然抛，
      层内契约输入防御不承诺，先例沿 _rule_decision）；
    - nfft：谱窗长（on 段有效性判据的窗长下限来源）；
    - 判据构成（改造点见责任文档）：门控维度（无有效 on 段：duty_on≈0 或
      门控全关）**或**能量维度（pwr_sum/spec_span 落底噪级）——具体阈值
      常量实现定标（沿 predict_style._DEGENERATE_* 同族量级）。
    """
    raise NotImplementedError("unimplemented:fn:_emission_absent")
