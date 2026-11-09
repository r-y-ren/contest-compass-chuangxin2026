"""resolve_domain_model 单测（B84·域三十五 R151/R152 实现转正）：两形 backend
映射各向/None 与未知串→undetermined/undetermined 路径=真机域缺省/models_dir
注入与缺省锚两形态/跨域校验正例（sim→b210 正典、b210→sim 正典、undetermined→
sim 正典均 ValueError）与负例（无关 tmp 路径、同域正典文件一律放行）。"""
from __future__ import annotations

from pathlib import Path

import pytest

from src.shared.resolve_domain_model import resolve_domain_model
from src.shared.resolve_models_dir import resolve_models_dir


def test_sim_backend_two_forms_map_to_sim_domain_file(tmp_path):
    """两形归一向①：'SimBackend' 与 'sim' → ('sim', style_classifier_sim.json)。"""
    for backend in ("SimBackend", "sim"):
        domain, path = resolve_domain_model(backend, models_dir=tmp_path)
        assert domain == "sim"
        assert path == Path(tmp_path) / "style_classifier_sim.json"


def test_b210_backend_two_forms_map_to_b210_domain_file(tmp_path):
    """两形归一向②：'B210Backend' 与 'b210' → ('b210', style_classifier.json)。"""
    for backend in ("B210Backend", "b210"):
        domain, path = resolve_domain_model(backend, models_dir=tmp_path)
        assert domain == "b210"
        assert path == Path(tmp_path) / "style_classifier.json"


def test_none_backend_undetermined_with_b210_default_file(tmp_path):
    """None → undetermined，路径=真机域缺省文件（note 语义归调用方）。"""
    domain, path = resolve_domain_model(None, models_dir=tmp_path)
    assert domain == "undetermined"
    assert path == Path(tmp_path) / "style_classifier.json"


def test_unknown_backend_string_undetermined_no_raise(tmp_path):
    """未知串（非两形任一）→ undetermined 不抛，路径同真机域缺省。"""
    domain, path = resolve_domain_model("HackRFBackend", models_dir=tmp_path)
    assert domain == "undetermined"
    assert path == Path(tmp_path) / "style_classifier.json"


def test_default_anchor_global_models_dir_cwd_independent(tmp_path, monkeypatch):
    """缺省锚形态：不传 models_dir → resolve_models_dir() 仓库根锚（cwd 无关
    ——换无关 cwd 实跑同值，路径恒绝对）。"""
    expected = resolve_models_dir() / "style_classifier_sim.json"
    monkeypatch.chdir(tmp_path)  # 与仓库根无关的 cwd：锚定不随 cwd 漂移
    domain, path = resolve_domain_model("SimBackend")
    assert domain == "sim"
    assert path == expected
    assert path.is_absolute()


def test_cross_domain_target_rejected_for_sim_backend(tmp_path):
    """跨域校验正例①：sim backend + 另一域（b210）正典模型文件 → ValueError
    （消息含两域名与路径）。"""
    with pytest.raises(ValueError) as excinfo:
        resolve_domain_model(
            "SimBackend",
            models_dir=tmp_path,
            target_path=str(tmp_path / "style_classifier.json"),
        )
    msg = str(excinfo.value)
    assert "sim" in msg and "b210" in msg
    assert "style_classifier.json" in msg  # 指名路径


def test_cross_domain_target_rejected_for_b210_backend(tmp_path):
    """跨域校验正例②：b210 backend + sim 正典模型文件 → ValueError（对称向）。"""
    with pytest.raises(ValueError) as excinfo:
        resolve_domain_model(
            "B210Backend",
            models_dir=tmp_path,
            target_path=str(tmp_path / "style_classifier_sim.json"),
        )
    assert "sim" in str(excinfo.value) and "b210" in str(excinfo.value)


def test_cross_domain_target_rejected_for_undetermined_backend(tmp_path):
    """跨域校验正例③：undetermined（None）生效缺省真机域 → sim 正典文件同样
    拒绝（无域语境不得覆写 sim 域模型；真机域自身文件放行见负例②）。"""
    with pytest.raises(ValueError):
        resolve_domain_model(
            None, models_dir=tmp_path, target_path=str(tmp_path / "style_classifier_sim.json")
        )


def test_unrelated_target_path_always_allowed(tmp_path):
    """跨域校验负例①（窄校验硬约束）：无关 tmp 路径——同文件名不同目录、
    /tmp 测试产物、合法相对路径——一律放行（不抛，正常返回）。"""
    domain, path = resolve_domain_model(
        "SimBackend",
        models_dir=tmp_path,
        target_path=str(tmp_path / "out" / "style_classifier.json"),  # 同名不同目录
    )
    assert domain == "sim" and path == Path(tmp_path) / "style_classifier_sim.json"
    domain2, _ = resolve_domain_model(
        "SimBackend", models_dir=tmp_path, target_path="/tmp/b84-unrelated-model.json"
    )
    assert domain2 == "sim"
    domain3, _ = resolve_domain_model(
        "sim", models_dir=tmp_path, target_path="fn_work/models/elsewhere.json"
    )  # 合法相对路径（解析后非任一域正典）放行
    assert domain3 == "sim"


def test_same_domain_canonical_target_allowed(tmp_path):
    """跨域校验负例②：本域正典文件放行（域内覆写合法——显式重训本域模型）；
    target_path 传 str 与 Path 两形同口径；undetermined+真机域文件亦放行。"""
    domain, _ = resolve_domain_model(
        "SimBackend",
        models_dir=tmp_path,
        target_path=str(tmp_path / "style_classifier_sim.json"),
    )
    assert domain == "sim"
    domain2, _ = resolve_domain_model(
        "b210", models_dir=tmp_path, target_path=tmp_path / "style_classifier.json"
    )
    assert domain2 == "b210"
    domain3, path3 = resolve_domain_model(
        None, models_dir=tmp_path, target_path=str(tmp_path / "style_classifier.json")
    )
    assert domain3 == "undetermined"  # undetermined 缺省即真机域文件：同域非跨域
    assert path3 == Path(tmp_path) / "style_classifier.json"
