"""build_joint_feature 占位（域三十三 R142）——实现期用例承载：
拼接次序确定+轨迹段归一化域+NaN/inf 拒收+向量长度=谱长+轨迹键数。"""
import pytest

from src.shared.build_joint_feature import build_joint_feature


@pytest.mark.skip(reason="unimplemented:fn:build_joint_feature——域三十三 R142 桩占位")
def test_build_joint_feature_placeholder() -> None:
    import numpy as np

    build_joint_feature(np.zeros(129), np.zeros((129, 8)))
