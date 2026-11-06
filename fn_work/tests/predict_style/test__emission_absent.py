"""_emission_absent 占位（域三十三 R141）——实现期以正负用例承载：
全底噪合成 feats→True（拒识）/含发射段 feats→False（不误拒）；
a 级复核锚=B71 sweep 条 runs/20261029-182148 拒识。"""
import pytest

from src.predict_style._emission_absent import _emission_absent


@pytest.mark.skip(reason="unimplemented:fn:_emission_absent——域三十三 R141 桩占位")
def test_emission_absent_placeholder() -> None:
    _emission_absent({}, nfft=256)
