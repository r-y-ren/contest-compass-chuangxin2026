"""build_track_scalars 占位（域三十三 R142）——实现期以构造对判别用例承载：
单向扫谱→sweep_range 大/reversals 少；折返扫谱→reversals 多；
非二维/空谱→ValueError。"""
import pytest

from src.shared.build_track_scalars import build_track_scalars


@pytest.mark.skip(reason="unimplemented:fn:build_track_scalars——域三十三 R142 桩占位")
def test_build_track_scalars_placeholder() -> None:
    build_track_scalars(__import__("numpy").zeros((129, 8)))
