"""infer_style_entry 单测（R67）：已知样式样本→正确标签+真值双源对照+hit 判定；
模型缺失提示态不阻塞（R32 口径）；端点合约（POST /api/ai/infer——缺省模型
回落）+页区静态资产。用例名统一 ``test_ai_infer_view_`` 前缀（`pytest -k
ai_infer_view` 发现——R67 核验命令真身：已知样式样本→正确标签上页）。

被测实现口径见 src/infer_style_entry/infer_style_entry.py 模块 docstring
（source 三选一/真值双源/提示态行契约）。
"""
import json
import os

import numpy as np
import pytest

try:  # 端点合约用——fastapi 缺库环境整组端点用例 skip
    from fastapi.testclient import TestClient

    from src.serve_console.create_console_app import create_console_app

    _HAS_FASTAPI = True
except ImportError:  # pragma: no cover - 环境相关
    _HAS_FASTAPI = False

from src.index_dataset.index_dataset import index_dataset
from src.infer_style_entry import infer_style_entry as infer_module
from src.infer_style_entry.infer_area import build_infer_area
from src.infer_style_entry.infer_style_entry import infer_style_entry
from src.predict_style.predict_style import SEVEN_STYLE_LABELS

needs_fastapi = pytest.mark.skipif(
    not _HAS_FASTAPI, reason="环境缺 fastapi/httpx——TestClient 不可用"
)

#: 本批实现的规则分类器模型（cnn_dummy——labels 七类缺省域）。
_DUMMY_MODEL = {"kind": "cnn_dummy", "labels": list(SEVEN_STYLE_LABELS)}


def _tone_iq(n=4096):
    """0.1fs 单音（predict_style dummy 分类器判定 tone 的已知样本）。"""
    return np.exp(1j * 2.0 * np.pi * 0.1 * np.arange(n)).astype(np.complex64)


def _make_run(runs_root, run_id, style="tone", *, with_annotation=True, with_copy=True):
    """造带 SigMF 真值对的运行目录（jam:style 标注+场景副本可选）并登记索引。"""
    rec_dir = os.path.join(runs_root, run_id, "recordings")
    os.makedirs(rec_dir, exist_ok=True)
    iq = _tone_iq()
    np.asarray(iq, dtype=np.complex64).tofile(os.path.join(rec_dir, "rec.sigmf-data"))
    annotations = []
    if with_annotation:
        annotations.append(
            {
                "core:sample_start": 0,
                "core:sample_count": int(iq.size),
                "jam:style": style,  # SigMF 真值标注（标准答案源①）
            }
        )
    meta = {
        "global": {
            "core:sample_rate": 1e6,
            "core:datatype": "cf32_le",
            "core:num_samples": int(iq.size),
        },
        "captures": [{"core:sample_start": 0}],
        "annotations": annotations,
    }
    with open(os.path.join(rec_dir, "rec.sigmf-meta"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh)
    if with_copy:
        import yaml

        with open(os.path.join(runs_root, run_id, "scenario.yaml"), "w") as fh:
            yaml.safe_dump(
                {
                    "style": style,  # 场景副本（标准答案源②）
                    "fs": 1.0e6,
                    "freq_hz": 2.4e9,
                    "power_dbm": -10.0,
                    "duration_s": 0.005,
                    "backend": "sim",
                    "bands": [[2400.0, 2483.5]],
                    "shielded_box": True,
                    "dut_scope": "self_built",
                },
                fh,
            )
    index_dataset(
        "register",
        record={
            "run_id": run_id,
            "path": rec_dir,
            "style": style,
            "freq_mhz": 2400.0,
            "date": run_id[:8],
            "backend": "sim",
        },
        index_path=os.path.join(runs_root, "dataset-index.json"),
        runs_root=runs_root,
    )
    return os.path.join(rec_dir, "rec.sigmf-meta")


def _src(runs_root, **over):
    """run_id 路的 source 底座：索引落点传输键显式注入（不触碰真实目录）。"""
    source = {
        "index_path": os.path.join(runs_root, "dataset-index.json"),
        "runs_root": runs_root,
    }
    source.update(over)
    return source


def _patch_global_models(monkeypatch, tmp_path, with_model=False, sim_model=False):
    """R107→B84 R152：全局模型目录锚隔离——infer 模块 resolve_models_dir 打向
    tmp（真 fn_work/models 不被触碰）；with_model=True 预置真机域
    style_classifier.json、sim_model=True 预置 sim 域 style_classifier_sim.json
    （缺省回落按条目 backend 推域消费对应域文件——B84 R152）。返回全局目录路径。"""
    global_models = tmp_path / "global-models"
    global_models.mkdir(exist_ok=True)
    if with_model:
        with open(
            global_models / "style_classifier.json", "w", encoding="utf-8"
        ) as fh:
            json.dump(_DUMMY_MODEL, fh)
    if sim_model:
        with open(
            global_models / "style_classifier_sim.json", "w", encoding="utf-8"
        ) as fh:
            json.dump(_DUMMY_MODEL, fh)
    monkeypatch.setattr(
        infer_module, "resolve_models_dir", lambda repo_root=None: global_models
    )
    return global_models


# ---- 纯函数：已知样式样本→正确标签+真值对照（R67 验收真身） ----


def test_ai_infer_view_known_sample_correct_label_and_hit(tmp_path):
    """① 已知样式样本（0.1fs 单音）→label='tone'+置信度+SigMF 标注真值对照
    hit=True（识别行字段：model_version/features/iq_source 齐备）。"""
    runs_root = str(tmp_path / "runs")
    meta = _make_run(runs_root, "20260101-000000", style="tone")
    row = infer_style_entry(
        _src(runs_root, run_id="20260101-000000", model=_DUMMY_MODEL, nfft=256)
    )
    assert row["status"] == "ok" and row["recognized"] is True
    assert row["label"] == "tone"  # 已知样式样本→正确标签
    assert 0.0 < row["confidence"] <= 1.0
    assert row["truth"] == {"source": "sigmf_annotation", "style": "tone"}
    assert row["hit"] is True  # 对照标准答案命中
    assert row["model_version"].startswith("cnn_dummy")
    assert meta in row["iq_source"]  # 来源摘要指明消费的 SigMF
    assert "domain" not in row  # 显式 model 路不推域（B84 R152：只开缺省回落路）


def test_ai_infer_view_model_missing_hint_not_blocking(tmp_path, monkeypatch):
    """② 模型缺失（R32 口径）→no_model 提示态行（非报错）：note 附「先训练」
    指引，真值对照照常（hit=None 不判定）——全局锚打向空 tmp（确定性：run
    自带与全局两处皆无）。"""
    runs_root = str(tmp_path / "runs")
    _make_run(runs_root, "20260101-000000", style="tone")
    _patch_global_models(monkeypatch, tmp_path)  # 空全局目录
    row = infer_style_entry(_src(runs_root, run_id="20260101-000000"))  # model 缺省 None
    assert row["status"] == "no_model" and row["recognized"] is False
    assert "发起训练" in row["note"] and "不阻塞" in row["note"]  # 「先训练」指引
    assert row["truth"] == {"source": "sigmf_annotation", "style": "tone"}
    assert row["hit"] is None


def _spy_model_choice(monkeypatch):
    """捕获 predict_style 实际收到的 model 参数（识别照常真跑——不改结果）。"""
    captured: dict = {}
    real_predict = infer_module.predict_style

    def _spy(meta_path, model=None, nfft=256):
        captured["model"] = model
        return real_predict(meta_path, model=model, nfft=nfft)

    monkeypatch.setattr(infer_module, "predict_style", _spy)
    return captured


def test_ai_infer_view_global_model_fallback(tmp_path, monkeypatch):
    """②b R107 回落真身（B84 R152 按域口径改写）：'model' 未显式给出且 run 无
    自带 models/ → 全局**域模型文件**——sim 条目（索引 backend='sim'）经
    resolve_domain_model 推域回落 style_classifier_sim.json（隔离锚 tmp 预置
    sim 域文件）；识别行 ok+domain='sim' 透传。"""
    runs_root = str(tmp_path / "runs")
    _make_run(runs_root, "20260101-000000", style="tone")
    global_models = _patch_global_models(monkeypatch, tmp_path, sim_model=True)
    captured = _spy_model_choice(monkeypatch)
    row = infer_style_entry(_src(runs_root, run_id="20260101-000000"))
    assert row["status"] == "ok" and row["recognized"] is True
    assert row["label"] == "tone"  # 全局 sim 域模型消费（非 no_model 提示态）
    assert captured["model"] == os.path.join(
        str(global_models), "style_classifier_sim.json"
    )  # 回落对象=按条目域解析的全局落点（B84 R152）
    assert row["domain"] == "sim"  # 结果行域透传
    assert row["hit"] is True


def test_ai_infer_view_sim_entry_not_fed_b210_model(tmp_path, monkeypatch):
    """②d B84 R152 域隔离真身：sim 条目缺省回落只认 sim 域文件——真机域
    style_classifier.json 单独在位不消费（sim 判别不退化到真机模型，域三十
    五题源），no_model 提示态+domain='sim' 如实。"""
    runs_root = str(tmp_path / "runs")
    _make_run(runs_root, "20260101-000000", style="tone")
    _patch_global_models(monkeypatch, tmp_path, with_model=True)  # 仅真机域文件
    captured = _spy_model_choice(monkeypatch)
    row = infer_style_entry(_src(runs_root, run_id="20260101-000000"))
    assert row["status"] == "no_model" and row["recognized"] is False
    assert captured["model"] is None  # 未误消费真机域文件（回落两处皆无）
    assert row["domain"] == "sim"  # 域语境仍如实透传


def test_ai_infer_view_sigmf_path_direct_undetermined_domain(tmp_path, monkeypatch):
    """②e B84 R152 快速通道口径：sigmf_path 直给路无索引 backend 语境 →
    domain='undetermined'+真机域缺省回落（真机域文件在位即用——SigMF global
    jam:backend 重读透出归 B85 predict_style _from_sigmf，本批留注）。"""
    runs_root = str(tmp_path / "runs")
    meta = _make_run(runs_root, "20260101-000000", style="tone")
    _patch_global_models(monkeypatch, tmp_path, with_model=True)
    captured = _spy_model_choice(monkeypatch)
    row = infer_style_entry({"sigmf_path": meta})
    assert row["status"] == "ok" and row["recognized"] is True
    assert captured["model"].endswith("style_classifier.json")  # 真机域缺省
    assert row["domain"] == "undetermined"  # 无语境如实未定


def test_ai_infer_view_run_local_model_preferred_over_global(tmp_path, monkeypatch):
    """②c run 自带模型仍优先（R107）：run_dir/models/ 与全局（双域文件）都在位
    → 消费 run 自带文件（回落序 run → 全局，不因全局在位而绕开 run 落点）。"""
    runs_root = str(tmp_path / "runs")
    _make_run(runs_root, "20260101-000000", style="tone")
    run_models = os.path.join(runs_root, "20260101-000000", "models")
    os.makedirs(run_models)
    run_model = {"kind": "cnn_dummy", "labels": list(SEVEN_STYLE_LABELS)}
    with open(os.path.join(run_models, "style_classifier.json"), "w", encoding="utf-8") as fh:
        json.dump(run_model, fh)
    _patch_global_models(monkeypatch, tmp_path, with_model=True, sim_model=True)
    captured = _spy_model_choice(monkeypatch)
    row = infer_style_entry(_src(runs_root, run_id="20260101-000000"))
    assert row["status"] == "ok" and row["recognized"] is True
    assert captured["model"] == os.path.join(
        run_models, "style_classifier.json"
    )  # run 自带优先
    assert row["label"] == "tone" and row["hit"] is True


def test_ai_infer_view_scenario_copy_truth_fallback(tmp_path):
    """③ 真值源②：SigMF 无 jam:style 标注→场景副本 scenario.yaml 真值
    （source='scenario_copy'）——双源按序回落。"""
    runs_root = str(tmp_path / "runs")
    _make_run(runs_root, "20260102-000000", style="tone", with_annotation=False)
    row = infer_style_entry(
        _src(runs_root, run_id="20260102-000000", model=_DUMMY_MODEL)
    )
    assert row["status"] == "ok"
    assert row["truth"] == {"source": "scenario_copy", "style": "tone"}
    assert row["hit"] is True


def test_ai_infer_view_no_truth_hit_none(tmp_path):
    """④ 真值双源皆缺→truth.style=None 如实标注（不虚构）——hit=None。"""
    runs_root = str(tmp_path / "runs")
    _make_run(runs_root, "20260103-000000", with_annotation=False, with_copy=False)
    row = infer_style_entry(
        _src(runs_root, run_id="20260103-000000", model=_DUMMY_MODEL)
    )
    assert row["status"] == "ok" and row["label"] == "tone"
    assert row["truth"] == {"source": None, "style": None}
    assert row["hit"] is None


def test_ai_infer_view_truth_disagrees_hit_false(tmp_path):
    """⑤ 真值与识别不一致（标注 style='chirp' 的单音录音）→hit=False 如实
    （对照语义不粉饰）。"""
    runs_root = str(tmp_path / "runs")
    _make_run(runs_root, "20260104-000000", style="chirp")  # 标注与实际样式不符
    row = infer_style_entry(
        _src(runs_root, run_id="20260104-000000", model=_DUMMY_MODEL)
    )
    assert row["label"] == "tone"  # 识别按 IQ 实际特征
    assert row["truth"]["style"] == "chirp"
    assert row["hit"] is False


def test_ai_infer_view_sigmf_path_and_query_sources(tmp_path):
    """⑥ 源三选一：sigmf_path 直给与 query 检索两路均定位同一录音并识别。"""
    runs_root = str(tmp_path / "runs")
    meta = _make_run(runs_root, "20260105-000000", style="tone")
    row = infer_style_entry({"sigmf_path": meta, "model": _DUMMY_MODEL})
    assert row["status"] == "ok" and row["hit"] is True
    row = infer_style_entry(
        _src(runs_root, query={"style": "tone"}, model=_DUMMY_MODEL)
    )
    assert row["status"] == "ok" and row["label"] == "tone"


def test_ai_infer_view_unknown_run_status_row(tmp_path):
    """⑦ 条目不在库→no_iq 提示态行（原因注进 note），不抛不 500。"""
    runs_root = str(tmp_path / "runs")
    _make_run(runs_root, "20260106-000000", style="tone")
    row = infer_style_entry(
        _src(runs_root, run_id="19700101-000000", model=_DUMMY_MODEL)
    )
    assert row["status"] == "no_iq" and row["recognized"] is False
    assert "不在库" in row["note"]
    assert row["hit"] is None


def test_ai_infer_view_short_iq_status_kept(tmp_path):
    """⑧ 样本过短（< nfft）→predict_style 的 short_iq 行原样（R32 跳段口径）。"""
    runs_root = str(tmp_path / "runs")
    rec_dir = os.path.join(runs_root, "20260107-000000", "recordings")
    os.makedirs(rec_dir)
    np.zeros(8, dtype=np.complex64).tofile(os.path.join(rec_dir, "rec.sigmf-data"))
    with open(os.path.join(rec_dir, "rec.sigmf-meta"), "w", encoding="utf-8") as fh:
        json.dump(
            {
                "global": {
                    "core:sample_rate": 1e6,
                    "core:datatype": "cf32_le",
                    "core:num_samples": 8,
                },
                "captures": [{"core:sample_start": 0}],
                "annotations": [
                    {"core:sample_start": 0, "core:sample_count": 8, "jam:style": "tone"}
                ],
            },
            fh,
        )
    row = infer_style_entry(
        {
            "sigmf_path": os.path.join(rec_dir, "rec.sigmf-meta"),
            "model": _DUMMY_MODEL,
        }
    )
    assert row["status"] == "short_iq" and row["recognized"] is False
    assert "不足" in row["note"]
    assert row["truth"]["style"] == "tone"  # 真值对照独立于推理成败
    assert row["hit"] is None


def test_ai_infer_view_bad_source_shape_value_error(tmp_path):
    """⑨ 源形状错 ValueError：source 非 dict/三选一全缺/sigmf_path 空/nfft 非 int。"""
    with pytest.raises(ValueError, match="source 必须为 dict"):
        infer_style_entry("run_id=x")
    with pytest.raises(ValueError, match="三选一"):
        infer_style_entry({"model": _DUMMY_MODEL})
    with pytest.raises(ValueError, match="sigmf_path"):
        infer_style_entry({"sigmf_path": "  "})
    with pytest.raises(ValueError, match="nfft"):
        infer_style_entry({"sigmf_path": "x.sigmf-meta", "nfft": "wide"})


# ---- 端点合约：POST /api/ai/infer（缺省模型回落——R107 全局锚） ----


def _client(tmp_path, monkeypatch, with_model=True):
    """装配真 app+合成运行目录；R107 缺省模型回落对象=全局 fn_work/models
    （resolve_models_dir 隔离锚 tmp——with_model=True 时预置双域文件（真机+
    sim，条目 backend='sim' 消费 sim 域），真目录不触碰）。"""
    runs_root = str(tmp_path / "runs")
    _make_run(runs_root, "20260101-000000", style="tone")
    _patch_global_models(
        monkeypatch, tmp_path, with_model=with_model, sim_model=with_model
    )
    deps = {
        "runner": lambda scenario: {},
        "stop_flag": {"flag": False},
        "scenario_dir": str(tmp_path),
        "report_root": runs_root,
        "static_pages": {},
    }
    return TestClient(create_console_app(deps))


@needs_fastapi
def test_ai_infer_view_endpoint_default_model_and_hit(tmp_path, monkeypatch):
    """⑩ 端点：POST /api/ai/infer {'run_id'}→200 识别行——缺省模型回落
    （R107→B84 R152：run 自带→全局域模型文件——sim 条目回落 sim 域文件，
    隔离锚预置在位即用）+真值对照 hit=True+domain='sim' 透传上页。"""
    client = _client(tmp_path, monkeypatch)
    resp = client.post("/api/ai/infer", json={"run_id": "20260101-000000"})
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["status"] == "ok" and payload["label"] == "tone"
    assert payload["truth"] == {"source": "sigmf_annotation", "style": "tone"}
    assert payload["hit"] is True
    assert payload["domain"] == "sim"  # 域透传（B84 R152——AI 页带则显示消费）


@needs_fastapi
def test_ai_infer_view_endpoint_no_model_hint_state(tmp_path, monkeypatch):
    """⑪ 端点模型缺失（全局锚 tmp 无文件）→200 no_model 提示态（不阻塞——
    非 500/400），note 含「先训练」指引。"""
    client = _client(tmp_path, monkeypatch, with_model=False)
    resp = client.post("/api/ai/infer", json={"run_id": "20260101-000000"})
    assert resp.status_code == 200  # 提示态非报错（R67/R32 口径）
    payload = resp.json()
    assert payload["status"] == "no_model"
    assert "发起训练" in payload["note"]  # 「先训练」指引


@needs_fastapi
def test_ai_infer_view_endpoint_bad_shape_400(tmp_path, monkeypatch):
    """⑫ 端点形状错→400：source 缺三选一键 field='source'；body 非 JSON
    field='body'。"""
    client = _client(tmp_path, monkeypatch)
    resp = client.post("/api/ai/infer", json={"model": "x.json"})
    assert resp.status_code == 400
    assert resp.json()["detail"]["field"] == "source"
    resp = client.post(
        "/api/ai/infer", content=b"not-json", headers={"Content-Type": "application/json"}
    )
    assert resp.status_code == 400 and resp.json()["detail"]["field"] == "body"


# ---- 页区静态资产（零外链红线+挂载点/端点接线） ----


def test_ai_infer_view_infer_area_zero_external_links_and_wiring():
    """⑬ infer 页区零外链（R56 断网全可用红线）+消费挂载点与端点接线；
    B84 R152：结果行 domain 带则显示（「域：」+三形态文案）接线。"""
    block = build_infer_area()
    assert "http://" not in block and "https://" not in block
    assert "'infer-panel'" in block  # 挂载点
    assert "'/api/ai/infer'" in block  # 推理数据源
    assert "'/api/ai/infer-upload'" in block  # 自定义上传推理端点
    assert "'/api/ai/local-sigmf'" in block  # 本机目录扫描端点
    assert "标准答案" in block and "命中" in block  # 真值对照要素
    assert "识别" in block  # 表单按钮
    assert "'域：' + domainText(data.domain)" in block  # 域透传展示（B84 R152）
    assert "undetermined: '未定'" in block and "b210: '真机'" in block  # 三形态


@needs_fastapi
def test_ai_infer_upload_without_truth_and_local_sigmf_scan(tmp_path, monkeypatch):
    """自定义无标签 SigMF 上传推理→ok 且 truth={None,None}、hit 缺失；本机扫描返回候选列表。"""
    import base64
    import math
    import struct

    client = _client(tmp_path, monkeypatch)
    # 构造 2048 点合成单音复基带信号（无 jam:style 标注、省略 core:num_samples 验证自动补全）
    raw_iq = b"".join(
        struct.pack("<2f", math.cos(0.2 * math.pi * i), math.sin(0.2 * math.pi * i))
        for i in range(2048)
    )
    meta = {
        "global": {"core:datatype": "cf32_le", "core:sample_rate": 1_000_000.0},
        "captures": [{"core:sample_start": 0, "core:frequency": 2_440_000_000.0}],
        "annotations": [],
    }
    resp = client.post(
        "/api/ai/infer-upload",
        json={
            "meta_name": "field_capture.sigmf-meta",
            "meta_text": json.dumps(meta),
            "data_base64": base64.b64encode(raw_iq).decode("ascii"),
        },
    )
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert payload["status"] == "ok"
    assert payload["truth"] == {"source": None, "style": None}
    assert payload.get("hit") is None
    assert payload["iq_source"] == "upload:field_capture.sigmf-meta"

    # 本机扫描（默认为 runs_root）
    scan = client.get("/api/ai/local-sigmf")
    assert scan.status_code == 200
    scan_data = scan.json()
    assert scan_data["count"] >= 1
    assert scan_data["items"][0]["path"].endswith(".sigmf-meta")
