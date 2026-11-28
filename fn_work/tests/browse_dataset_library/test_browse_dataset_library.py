"""browse_dataset_library 单测（R63）：建库→卡片字段→过滤→未建索引提示+rebuild→
GET /api/dataset 与 POST /api/dataset/rebuild 端点合约+页区静态资产。

卡片契约（被测实现口径，详见 src/browse_dataset_library/browse_dataset_library.py
模块 docstring）：真值双源=索引条目+来源运行目录场景副本 scenario.yaml（真跑
运行的 result.json 常缺 style/freq 等卡片字段，副本补全）；样式过滤按卡片真值
判定，日期过滤经索引 date_range。
"""
import json
import os
import struct

import pytest

try:  # 端点合约用——fastapi 缺库环境整组端点用例 skip
    from fastapi.testclient import TestClient

    from src.serve_console.create_console_app import create_console_app

    _HAS_FASTAPI = True
except ImportError:  # pragma: no cover - 环境相关
    _HAS_FASTAPI = False

from src.browse_dataset_library.browse_dataset_library import (
    LEGACY_RECORDING_NOTE,
    UNKNOWN_LABEL,
    DateQueryError,
    _filter_replayable_cards,
    _mark_legacy_recording,
    browse_dataset_library,
    dataset_index_path,
)
from src.browse_dataset_library.dataset_area import build_dataset_area
from src.index_dataset.index_dataset import QueryError, index_dataset

needs_fastapi = pytest.mark.skipif(not _HAS_FASTAPI, reason="环境缺 fastapi")

#: 场景副本缺省内容（真值补全素材——声明齐全的规范化场景形状）。
_SCENARIO_BODY = """\
style: {style}
fs: 1.0e6
freq_hz: 2.4e9
power_dbm: {power_dbm}
duration_s: 0.005
backend: sim
bands:
  - [2400.0, 2483.5]
shielded_box: true
dut_scope: self_built
"""


def _make_run(
    runs_root,
    name,
    *,
    style="tone",
    power_dbm=-10.0,
    with_sigmf=True,
    with_scenario=True,
    result_extra=None,
):
    """在 runs_root 下造一个真运行目录（recordings SigMF 对+场景副本+result.json）。

    result.json 默认**不带** style/freq_mhz（真跑 finalize 口径——卡片真值须从
    场景副本补全）；result_extra 可显式补索引侧字段。
    """
    run_dir = os.path.join(str(runs_root), name)
    os.makedirs(os.path.join(run_dir, "recordings"))
    if with_scenario:
        with open(
            os.path.join(run_dir, "scenario.yaml"), "w", encoding="utf-8"
        ) as handle:
            handle.write(
                _SCENARIO_BODY.format(style=style, power_dbm=power_dbm)
            )
    if with_sigmf:
        stem = os.path.join(run_dir, "recordings", name)
        with open(stem + ".sigmf-meta", "w", encoding="utf-8") as handle:
            handle.write(json.dumps({"global": {"core:datatype": "cf32_le"}}))
        with open(stem + ".sigmf-data", "wb") as handle:
            handle.write(b"\x00" * 16)
    payload = {"status": "done", "backend": "sim"}
    if result_extra:
        payload.update(result_extra)
    with open(
        os.path.join(run_dir, "result.json"), "w", encoding="utf-8"
    ) as handle:
        json.dump(payload, handle)
    return run_dir


def _paths(tmp_path):
    """(index_path, runs_root) 测试落点（一律显式传，不触碰真实目录）。"""
    return (
        str(tmp_path / "dataset-index.json"),
        str(tmp_path / "runs"),
    )


# ---- 纯函数：未建索引→状态提示+重建入口（不报错拦页） ----


def test_browse_library_missing_index_status_hint_and_rebuild_flag(tmp_path):
    """索引文件不存在→missing 状态+hint 提示+rebuild_available=True，不抛。"""
    index_path, runs_root = _paths(tmp_path)
    out = browse_dataset_library(index_path=index_path, runs_root=runs_root)
    assert out["index_status"] == "missing"
    assert out["cards"] == [] and out["count"] == 0 and out["total"] == 0
    assert out["rebuild_available"] is True
    assert "重建" in out["hint"]  # 状态提示指向重建入口


def test_browse_library_missing_index_then_rebuild_flips_to_ready(tmp_path):
    """rebuild（index_dataset 口径）后同查询转 ready——状态提示→重建→浏览闭环。"""
    index_path, runs_root = _paths(tmp_path)
    os.makedirs(runs_root)
    _make_run(runs_root, "20260101-120000")
    index_dataset("rebuild", index_path=index_path, runs_root=runs_root)
    out = browse_dataset_library(index_path=index_path, runs_root=runs_root)
    assert out["index_status"] == "ready"
    assert out["count"] == 1 and out["total"] == 1
    assert out["rebuild_available"] is False and out["hint"] is None


# ---- 纯函数：卡片字段（真值双源：索引条目+场景副本） ----


def test_browse_library_card_fields_from_scenario_copy(tmp_path):
    """真跑运行（result.json 缺 style/freq）→卡片样式/功率/时长/频点从场景副本
    补全；批次/运行来源/日期取索引条目；SigMF 对在位→replayable=True。"""
    index_path, runs_root = _paths(tmp_path)
    os.makedirs(runs_root)
    run_dir = _make_run(
        runs_root,
        "20260102-080000",
        style="chirp",
        power_dbm=-20.0,
        result_extra={"date": "20260102", "batch_key": "batch-b"},
    )
    index_dataset(
        "rebuild", index_path=index_path, runs_root=runs_root
    )  # rebuild 条目：path=run_dir/recordings
    out = browse_dataset_library(index_path=index_path, runs_root=runs_root)
    card = out["cards"][0]
    assert card["style"] == "chirp"  # 副本真值（result.json 无 style）
    assert card["power_dbm"] == -20.0  # 副本功率
    assert card["duration_s"] == 0.005  # 副本时长
    assert card["freq_mhz"] == 2400.0  # 副本 freq_hz→MHz
    assert card["backend"] == "sim"  # 副本后端注册名（result.json 为类名口径）
    assert card["batch_key"] == "batch-b"  # 索引批次
    assert card["source_run"] == "20260102-080000" == card["run_id"]  # 运行来源
    assert card["date"] == "20260102"
    assert card["path"] == os.path.join(run_dir, "recordings")
    assert card["sigmf_path"] == os.path.join(
        run_dir, "recordings", "20260102-080000.sigmf-meta"
    )
    assert card["replayable"] is True  # meta+data 成对


def test_browse_library_card_falls_back_to_index_fields_without_copy(tmp_path):
    """副本缺失但 SigMF 对在位（登记型条目）→索引字段兜底+可回放，不虚构。"""
    index_path, runs_root = _paths(tmp_path)
    os.makedirs(runs_root)
    run_dir = _make_run(runs_root, "20260101-000000", with_scenario=False)
    # 非零 IQ（float 1.0 小端）——正常录音（避免落进旧口径能量判据）
    with open(
        os.path.join(run_dir, "recordings", "20260101-000000.sigmf-data"), "wb"
    ) as handle:
        handle.write(b"\x00\x00\x80\x3f" * 4)
    record = {
        "run_id": "20260101-000000",
        "path": os.path.join(run_dir, "recordings"),
        "style": "partial_band",
        "freq_mhz": 5800.0,
        "date": "20260101",
        "backend": "b210",
        "batch_key": None,
        "failed": False,
    }
    index_dataset("register", record=record, index_path=index_path)
    out = browse_dataset_library(index_path=index_path, runs_root=runs_root)
    card = out["cards"][0]
    assert card["style"] == "partial_band"  # 索引兜底
    assert card["freq_mhz"] == 5800.0
    assert card["power_dbm"] is None and card["duration_s"] is None  # 副本缺→不虚构
    assert card["sigmf_path"] is not None
    assert card["replayable"] is True  # SigMF 对成对且 data 非空
    assert card["note"] is None
    assert card["batch_key"] is None
    assert card["backend"] == "b210"


def test_browse_library_hides_non_replayable_entry_and_counts_footer(tmp_path):
    """R111：不可回放条目（recordings 路径不存在）→不出卡，hidden_count/页脚计数。"""
    index_path, runs_root = _paths(tmp_path)
    record = {
        "run_id": "20260101-000000",
        "path": "/data/nowhere/recordings",
        "style": "partial_band",
        "freq_mhz": 5800.0,
        "date": "20260101",
        "backend": "b210",
        "batch_key": None,
        "failed": False,
    }
    index_dataset("register", record=record, index_path=index_path)
    out = browse_dataset_library(index_path=index_path, runs_root=runs_root)
    assert out["cards"] == [] and out["count"] == 0
    assert out["matched"] == 1 and out["total"] == 1
    assert out["hidden_count"] == 1
    assert out["footer"] == "另有 1 条无录音记录未列出"


def test_browse_library_card_unknown_style_when_both_sources_lack(tmp_path):
    """索引与副本均无有效 style→'未知'占位（明示不可考，不虚构）。"""
    index_path, runs_root = _paths(tmp_path)
    os.makedirs(runs_root)
    _make_run(runs_root, "20260103-000000", with_scenario=False)
    # register 必填非空 style——直接手写索引文件模拟「rebuild 条目缺 style」形状
    os.makedirs(os.path.dirname(index_path), exist_ok=True)
    with open(index_path, "w", encoding="utf-8") as handle:
        json.dump(
            {
                "version": 1,
                "entries": [
                    {
                        "run_id": "20260103-000000",
                        "path": os.path.join(
                            str(runs_root), "20260103-000000", "recordings"
                        ),
                        "style": None,  # 缺失口径（list 读路径不做必填校验）
                        "freq_mhz": None,
                        "date": "20260103",
                        "backend": "sim",
                    }
                ],
            },
            handle,
        )
    out = browse_dataset_library(index_path=index_path, runs_root=runs_root)
    assert out["cards"][0]["style"] == UNKNOWN_LABEL


# ---- R111：可回放过滤（SigMF 成对且 data 非空）+ 隐藏计数 ----

def _pair_entry(tmp_path, name="rec", data_bytes=b"\x00\x00\x80\x3f" * 4, meta=True):
    """合成一条 recordings 目录条目（可指定 meta/data 在位与 data 内容）。"""
    rec_dir = tmp_path / name / "recordings"
    rec_dir.mkdir(parents=True)
    if meta:
        (rec_dir / f"{name}.sigmf-meta").write_text("{}", encoding="utf-8")
    if data_bytes is not None:
        (rec_dir / f"{name}.sigmf-data").write_bytes(data_bytes)
    return {
        "run_id": name,
        "path": str(rec_dir),
        "style": "tone",
        "freq_mhz": 2400.0,
        "date": "20260201",
        "backend": "sim",
    }


def test_filter_replayable_cards_four_states(tmp_path):
    """R111 过滤器四态：成对非空→可回放；缺 data/空 data/缺 meta→隐藏计数。"""
    good = _pair_entry(tmp_path, "good")
    no_data = _pair_entry(tmp_path, "nodata", data_bytes=None)
    empty_data = _pair_entry(tmp_path, "emptydata", data_bytes=b"")
    no_meta = _pair_entry(tmp_path, "nometa", meta=False)
    # 目录不可读（路径不存在）同样按不可回放
    missing_dir = dict(good, run_id="missing", path=str(tmp_path / "nope"))
    replayable, hidden = _filter_replayable_cards(
        [good, no_data, empty_data, no_meta, missing_dir]
    )
    assert [entry["run_id"] for entry in replayable] == ["good"]
    assert hidden == 4
    assert _filter_replayable_cards([]) == ([], 0)
    assert _filter_replayable_cards(None) == ([], 0)  # 非可迭代不抛


# ---- R111：R88 前 noise-only 旧口径标注（保守判据） ----

def _legacy_entry(tmp_path, run_id="20261014-093000", data=None, meta=None, date=None):
    """旧口径夹具：默认 data 为近零 IQ（sim 底噪量级 1e-6）、meta 空对象。"""
    rec_dir = tmp_path / run_id / "recordings"
    rec_dir.mkdir(parents=True)
    (rec_dir / f"{run_id}.sigmf-meta").write_text(
        json.dumps(
            meta
            if meta is not None
            else {"global": {"core:datatype": "cf32_le"}}
        ),
        encoding="utf-8",
    )
    payload = data if data is not None else struct.pack("<4f", 0.0, 1e-6, -1e-6, 0.0)
    (rec_dir / f"{run_id}.sigmf-data").write_bytes(payload)
    return {
        "run_id": run_id,
        "path": str(rec_dir),
        "style": "tone",
        "freq_mhz": 2400.0,
        "date": date if date is not None else run_id[:8],
        "backend": "sim",
    }


def test_mark_legacy_recording_positive_pre_r88_noise_only(tmp_path):
    """R88 前（2026-10-15 及以前）+ 近零能量 → 标注旧口径（无发射段）。"""
    entry = _legacy_entry(tmp_path)
    assert _mark_legacy_recording(entry) == LEGACY_RECORDING_NOTE


def test_mark_legacy_recording_keeps_signal_recording_unmarked(tmp_path):
    """R88 前但数据能量含发射段（float 1.0）→ 不标注（宁缺勿滥）。"""
    entry = _legacy_entry(
        tmp_path, data=struct.pack("<4f", 0.5, -0.5, 0.5, -0.5)
    )
    assert _mark_legacy_recording(entry) is None


def test_mark_legacy_recording_post_r88_low_energy_unmarked(tmp_path):
    """R88 之后的低能量录音→不标旧口径（日期上界先于能量判据）。"""
    entry = _legacy_entry(tmp_path, run_id="20261016-093000")
    assert _mark_legacy_recording(entry) is None


def test_mark_legacy_recording_unknown_date_or_missing_meta_unmarked(tmp_path):
    """日期不可考/缺 meta→不标注。"""
    unknown = _legacy_entry(tmp_path, run_id="not-a-dated-run")
    unknown["date"] = "bad"
    assert _mark_legacy_recording(unknown) is None
    no_meta = _legacy_entry(tmp_path, run_id="20261014-100000")
    os.remove(os.path.join(no_meta["path"], "20261014-100000.sigmf-meta"))
    assert _mark_legacy_recording(no_meta) is None


def test_mark_legacy_recording_respects_explicit_metadata(tmp_path):
    """显式元数据优先：has_tx=True→不标；has_tx=False→标（即使能量非零）。"""
    signalled = _legacy_entry(
        tmp_path,
        run_id="20261014-110000",
        data=struct.pack("<4f", 1.0, 1.0, 1.0, 1.0),
        meta={"global": {"jam:has_tx": True}},
    )
    assert _mark_legacy_recording(signalled) is None
    declared = _legacy_entry(
        tmp_path,
        run_id="20261014-120000",
        data=struct.pack("<4f", 1.0, 1.0, 1.0, 1.0),
        meta={"global": {"jam:has_tx": False}},
    )
    assert _mark_legacy_recording(declared) == LEGACY_RECORDING_NOTE
    noise_kind = _legacy_entry(
        tmp_path,
        run_id="20261014-130000",
        data=struct.pack("<4f", 1.0, 1.0, 1.0, 1.0),
        meta={"global": {"jam:recording_kind": "noise_floor"}},
    )
    assert _mark_legacy_recording(noise_kind) == LEGACY_RECORDING_NOTE


def test_browse_library_178_cards_120_hidden_58_replayable(tmp_path):
    """R111 验收规模承载（等价比例夹具）：178 条索引中 120 条无录音→58 张
    可回放卡 + 页脚 120；卡片不含任何无录音记录。"""
    index_path, runs_root = _paths(tmp_path)
    os.makedirs(runs_root)
    for i in range(178):
        # 日期在 R88 之后：本轮只验收过滤/计数（旧口径标注由专测承载）
        name = f"20261101-{i:06d}"
        _make_run(runs_root, name, with_sigmf=(i < 58))
    index_dataset("rebuild", index_path=index_path, runs_root=runs_root)
    out = browse_dataset_library(index_path=index_path, runs_root=runs_root)
    assert out["total"] == 178 and out["matched"] == 178
    assert out["count"] == len(out["cards"]) == 58
    assert out["hidden_count"] == 120
    assert out["footer"] == "另有 120 条无录音记录未列出"
    assert all(card["replayable"] is True for card in out["cards"])
    assert all(card["note"] is None for card in out["cards"])  # 新口径不误标
    hidden_runs = {f"20261101-{i:06d}" for i in range(58, 178)}
    shown_runs = {card["run_id"] for card in out["cards"]}
    assert shown_runs.isdisjoint(hidden_runs)
    # 隐藏只来自无录音条目：58 张卡之外恰是 120 条
    assert len(shown_runs) + out["hidden_count"] == out["total"]


def test_browse_library_legacy_card_kept_with_note(tmp_path):
    """旧口径录音保留回放（可回放卡在列）且卡带 note 标注。"""
    index_path, runs_root = _paths(tmp_path)
    os.makedirs(runs_root)
    run_dir = _make_run(runs_root, "20261014-093000")
    data_path = os.path.join(
        run_dir, "recordings", "20261014-093000.sigmf-data"
    )
    with open(data_path, "wb") as handle:  # 近零能量（旧口径无发射段）
        handle.write(struct.pack("<4f", 0.0, 1e-6, -1e-6, 0.0))
    index_dataset("rebuild", index_path=index_path, runs_root=runs_root)
    out = browse_dataset_library(index_path=index_path, runs_root=runs_root)
    assert out["count"] == 1 and out["hidden_count"] == 0
    card = out["cards"][0]
    assert card["replayable"] is True
    assert card["note"] == LEGACY_RECORDING_NOTE  # 保留回放但提示


# ---- 纯函数：过滤（样式按卡片真值/日期经索引） ----


def test_browse_library_style_filter_matches_copy_truth(tmp_path):
    """样式过滤按卡片真值（副本补全后的 style）判定——rebuild 条目索引无 style
    也能命中；未知样式 0 卡。"""
    index_path, runs_root = _paths(tmp_path)
    os.makedirs(runs_root)
    _make_run(runs_root, "20260101-000000", style="tone")
    _make_run(runs_root, "20260102-000000", style="chirp")
    index_dataset("rebuild", index_path=index_path, runs_root=runs_root)
    hit = browse_dataset_library(
        {"style": "tone"}, index_path=index_path, runs_root=runs_root
    )
    assert hit["count"] == 1 and hit["cards"][0]["style"] == "tone"
    assert hit["total"] == 2  # 索引全量计数不受卡片级过滤影响
    miss = browse_dataset_library(
        {"style": "pulse"}, index_path=index_path, runs_root=runs_root
    )
    assert miss["count"] == 0 and miss["cards"] == []


def test_browse_library_date_filters_via_index(tmp_path):
    """日期过滤经索引 date_range（闭区间字典序）：命中区间/单边界开放/反序拒绝。"""
    index_path, runs_root = _paths(tmp_path)
    os.makedirs(runs_root)
    _make_run(runs_root, "20260101-000000")
    _make_run(runs_root, "20260102-000000")
    index_dataset("rebuild", index_path=index_path, runs_root=runs_root)
    both = browse_dataset_library(
        {"date_from": "20260101", "date_to": "20260102"},
        index_path=index_path,
        runs_root=runs_root,
    )
    assert both["count"] == 2
    later = browse_dataset_library(
        {"date_from": "20260102"},
        index_path=index_path,
        runs_root=runs_root,
    )
    assert later["count"] == 1
    assert later["cards"][0]["run_id"] == "20260102-000000"
    earlier = browse_dataset_library(
        {"date_to": "20260101"},
        index_path=index_path,
        runs_root=runs_root,
    )
    assert earlier["count"] == 1
    assert earlier["cards"][0]["run_id"] == "20260101-000000"
    with pytest.raises(QueryError):  # 反序区间→索引侧 QueryError 透传
        browse_dataset_library(
            {"date_from": "20260102", "date_to": "20260101"},
            index_path=index_path,
            runs_root=runs_root,
        )


def test_browse_library_date_shape_rejected_and_valid_kept(tmp_path):
    """日期形状非 8 位数字 YYYYMMDD → DateQueryError 指错字段（走查 M4：防静默错滤）；
    合法 '20260102' 照旧过滤正确。"""
    index_path, runs_root = _paths(tmp_path)
    os.makedirs(runs_root)
    _make_run(runs_root, "20260101-000000")
    _make_run(runs_root, "20260102-000000")
    index_dataset("rebuild", index_path=index_path, runs_root=runs_root)

    with pytest.raises(DateQueryError, match="date_from") as excinfo:
        browse_dataset_library(
            {"date_from": "2026-10-19"}, index_path=index_path, runs_root=runs_root
        )
    assert excinfo.value.field == "date_from"
    assert "2026-10-19" in str(excinfo.value)  # 收到的坏值上屏（可读指错）

    with pytest.raises(DateQueryError, match="date_to") as excinfo:
        browse_dataset_library(
            {"date_to": "2026-10-19"}, index_path=index_path, runs_root=runs_root
        )
    assert excinfo.value.field == "date_to"

    # 非法形状是 QueryError 子类（未知键/非 str 等既有错误口径不变）
    assert issubclass(DateQueryError, QueryError)

    # 合法 8 位数字行为不变：'20260102' 照旧过滤正确
    ok = browse_dataset_library(
        {"date_from": "20260102"}, index_path=index_path, runs_root=runs_root
    )
    assert ok["count"] == 1
    assert ok["cards"][0]["run_id"] == "20260102-000000"


def test_browse_library_style_and_date_combined(tmp_path):
    """样式+日期组合过滤（多条件 AND）。"""
    index_path, runs_root = _paths(tmp_path)
    os.makedirs(runs_root)
    _make_run(runs_root, "20260101-000000", style="tone")
    _make_run(runs_root, "20260102-000000", style="tone")
    _make_run(runs_root, "20260102-120000", style="chirp")
    index_dataset("rebuild", index_path=index_path, runs_root=runs_root)
    out = browse_dataset_library(
        {"style": "tone", "date_from": "20260102"},
        index_path=index_path,
        runs_root=runs_root,
    )
    assert out["count"] == 1
    assert out["cards"][0]["run_id"] == "20260102-000000"


def test_browse_library_bad_query_shapes_rejected(tmp_path):
    """未知条件键/非 dict/空串值→QueryError（附支持清单口径）。"""
    index_path, runs_root = _paths(tmp_path)
    with pytest.raises(QueryError, match="style"):
        browse_dataset_library(
            {"nope": 1}, index_path=index_path, runs_root=runs_root
        )
    with pytest.raises(QueryError):
        browse_dataset_library(
            "tone", index_path=index_path, runs_root=runs_root
        )
    with pytest.raises(QueryError):
        browse_dataset_library(
            {"style": "  "}, index_path=index_path, runs_root=runs_root
        )


# ---- GET /api/dataset + POST /api/dataset/rebuild 端点合约 ----


def _client(tmp_path):
    """装配真 app（create_console_app→mount_console_extensions）+合成运行目录。

    第三条 run 无 SigMF 录音（R111：应被过滤并计入 hidden_count）。
    """
    root = tmp_path / "reports"
    root.mkdir()
    _make_run(root, "20260101-000000", style="tone", result_extra={"date": "20260101"})
    _make_run(root, "20260102-000000", style="chirp", result_extra={"date": "20260102"})
    _make_run(
        root,
        "20260103-000000",
        style="pulse",
        with_sigmf=False,
        result_extra={"date": "20260103"},
    )
    deps = {
        "runner": lambda scenario: {},
        "stop_flag": {"flag": False},
        "scenario_dir": str(tmp_path),
        "report_root": str(root),
        "static_pages": {},
    }
    return TestClient(create_console_app(deps)), str(root)


@needs_fastapi
def test_endpoint_dataset_missing_index_is_status_not_error(tmp_path):
    """索引未建→GET /api/dataset 200 missing（状态提示+重建标志，不 400 拦页）。"""
    client, _ = _client(tmp_path)
    resp = client.get("/api/dataset")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["index_status"] == "missing"
    assert payload["rebuild_available"] is True
    assert "重建" in payload["hint"]


@needs_fastapi
def test_endpoint_dataset_rebuild_then_cards_and_filters(tmp_path):
    """POST /api/dataset/rebuild→GET /api/dataset 出卡片；style/date 查询参数过滤；
    反序日期→400 field='query'（QueryError 转译）。"""
    client, _ = _client(tmp_path)
    rebuilt = client.post("/api/dataset/rebuild")
    assert rebuilt.status_code == 200
    assert rebuilt.json()["rebuilt"] == 3
    assert rebuilt.json()["index_status"] == "ready"

    resp = client.get("/api/dataset")
    payload = resp.json()
    assert payload["index_status"] == "ready"
    assert payload["count"] == 2 and payload["total"] == 3
    assert payload["hidden_count"] == 1  # R111：无录音 run 未列出
    assert payload["footer"] == "另有 1 条无录音记录未列出"
    card = payload["cards"][0]
    for key in (
        "run_id",
        "source_run",
        "path",
        "sigmf_path",
        "replayable",
        "note",
        "style",
        "freq_mhz",
        "power_dbm",
        "duration_s",
        "batch_key",
        "backend",
        "date",
        "failed",
    ):
        assert key in card  # 卡片契约键齐备

    tone = client.get("/api/dataset", params={"style": "tone"}).json()
    assert tone["count"] == 1 and tone["cards"][0]["style"] == "tone"
    none_hit = client.get("/api/dataset", params={"style": "pulse"}).json()
    assert none_hit["count"] == 0
    dated = client.get(
        "/api/dataset", params={"date_from": "20260102"}
    ).json()
    assert dated["count"] == 1
    assert dated["cards"][0]["run_id"] == "20260102-000000"

    bad = client.get(
        "/api/dataset", params={"date_from": "20260102", "date_to": "20260101"}
    )
    assert bad.status_code == 400
    assert bad.json()["detail"]["field"] == "query"


@needs_fastapi
def test_endpoint_dataset_rejects_non_yyyymmdd_dates(tmp_path):
    """日期形状非 YYYYMMDD（走查 M4）→400 field=date_from/date_to 指错+可读消息；
    合法 '20260102' 照旧过滤正确。"""
    client, _ = _client(tmp_path)
    client.post("/api/dataset/rebuild")

    bad_from = client.get("/api/dataset", params={"date_from": "2026-10-19"})
    assert bad_from.status_code == 400
    detail = bad_from.json()["detail"]
    assert detail["field"] == "date_from"
    assert "YYYYMMDD" in detail["error"] and "2026-10-19" in detail["error"]

    bad_to = client.get("/api/dataset", params={"date_to": "2026-10-19"})
    assert bad_to.status_code == 400
    assert bad_to.json()["detail"]["field"] == "date_to"

    # 合法 8 位数字行为不变（照旧过滤正确）
    ok = client.get("/api/dataset", params={"date_from": "20260102"})
    assert ok.status_code == 200
    assert ok.json()["count"] == 1
    assert ok.json()["cards"][0]["run_id"] == "20260102-000000"


@needs_fastapi
def test_endpoint_rebuild_skips_broken_runs(tmp_path):
    """损坏运行（result.json 非法 JSON）→skipped 计数不短路（index_dataset 口径）。"""
    client, root = _client(tmp_path)
    broken = os.path.join(root, "20260104-000000")
    os.makedirs(broken)
    with open(os.path.join(broken, "result.json"), "w", encoding="utf-8") as handle:
        handle.write("{not-json")
    resp = client.post("/api/dataset/rebuild")
    payload = resp.json()
    assert payload["rebuilt"] == 3 and payload["skipped"] == 1
    assert "dataset-index.json" in payload["index_path"]  # report_root 派生落点


def test_dataset_index_path_helper():
    """dataset_index_path：report_root→索引落点唯一派生口径。"""
    assert dataset_index_path("/tmp/reports") == os.path.join(
        "/tmp/reports", "dataset-index.json"
    )


# ---- 页区静态资产（零外链红线+挂载点/端点接线） ----


def test_dataset_area_zero_external_links_and_wiring():
    """dataset 页区零外链（R56/R63 断网全可用红线）+消费挂载点与端点接线。"""
    block = build_dataset_area()
    assert "http://" not in block and "https://" not in block
    assert "'dataset-grid'" in block  # 卡片挂载点
    assert "'filters'" in block  # 筛选器挂载点
    assert "'/api/dataset'" in block  # 浏览数据源
    assert "'/api/dataset/rebuild'" in block  # 重建入口
    assert "'/api/run/replay'" in block  # R64 一键回放接线
    assert "dataset-card" in block  # 卡片元素锚点
    assert "回放此条" in block  # 卡片回放按钮
    # R111：隐藏计数页脚+旧口径提示行（仅对可回放卡启用回放入口）
    assert 'id="dsla-hidden-footer"' in block
    assert "无录音记录未列出" in block
    assert "dsla-legacy-note" in block
    assert "旧口径" in block
    assert "btn.disabled = !row.replayable" in block
    # R117：非 ok 响应体 detail 解析（str 与 {field,error} 两形态）上屏——
    # 不再只显示通用"400=条件非法"；解析失败兜底 HTTP 状态码。
    assert "detailText" in block  # detail 解析函数锚点
    assert "detail.error" in block  # dict 形态 error 取值
    assert "err.detailShown" in block  # 已带原文标记（兜底提示不重复叠加）


# ---- B60 门禁 I1/I2/I3：旧口径判据不得误标含发射段录音 ----


def test_mark_legacy_sparse_noise_annotation_not_trusted(tmp_path):
    """I1：稀疏 noise 注解不能证明全文件无发射段（能量含信号→不标）。"""
    entry = _legacy_entry(
        tmp_path,
        meta={
            "global": {"core:datatype": "cf32_le"},
            "annotations": [{"synthetic": "noise_floor"}],
        },
        data=struct.pack("<4f", 0.0, 1.0, -1.0, 0.0),
    )
    assert _mark_legacy_recording(entry) is None


def test_mark_legacy_non_cf32_datatype_not_marked(tmp_path):
    """I2：ci16_le 等非 cf32_le 不按 float32 误读判旧口径。"""
    entry = _legacy_entry(
        tmp_path,
        meta={"global": {"core:datatype": "ci16_le"}},
        data=struct.pack("<4h", 0, 32767, -32768, 0),
    )
    assert _mark_legacy_recording(entry) is None


def test_mark_legacy_full_scan_catches_mid_file_signal(tmp_path):
    """I3：4 MiB 文件中间（1.2 MiB）的满幅信号不得被抽样盲区漏掉。"""
    size = 4 * 1024 * 1024
    payload = bytearray(size)
    offset = 1200 * 1024
    payload[offset : offset + 8] = struct.pack("<2f", 1.0, -1.0)
    entry = _legacy_entry(tmp_path, data=bytes(payload))
    assert _mark_legacy_recording(entry) is None


def test_mark_legacy_nan_samples_not_marked(tmp_path):
    """NaN 样本不可判定→不标（不得 max 忽略 nan 后误标）。"""
    entry = _legacy_entry(
        tmp_path, data=struct.pack("<4f", float("nan"), 0.0, 0.0, 0.0)
    )
    assert _mark_legacy_recording(entry) is None


def test_mark_legacy_same_day_after_cutover_not_marked(tmp_path):
    """M6：2026-10-15 15:53 之后的同日录音不算旧口径。"""
    entry = _legacy_entry(tmp_path, run_id="20261015-180000")
    assert _mark_legacy_recording(entry) is None


@needs_fastapi
def test_endpoint_dataset_import_upload_and_path_and_duplicate_409(tmp_path):
    """自定义 SigMF 上传/本机路径导入→201 入库且列表可见；无标注不伪造真值；重名→409。"""
    import base64

    from src.infer_style_entry.infer_style_entry import infer_style_entry

    client, root = _client(tmp_path)
    meta = {
        "global": {
            "core:datatype": "cf32_le",
            "core:sample_rate": 1_000_000.0,
        },
        "captures": [{"core:sample_start": 0, "core:frequency": 2_440_000_000.0}],
        "annotations": [],
    }
    raw_iq = b"".join(struct.pack("<2f", 0.5, 0.25) for _ in range(256))
    resp = client.post(
        "/api/dataset/import",
        json={
            "run_id": "custom_upload_01",
            "meta_name": "custom_upload_01.sigmf-meta",
            "meta_text": json.dumps(meta),
            "data_base64": base64.b64encode(raw_iq).decode("ascii"),
            "backend": "B210Backend",
        },
    )
    assert resp.status_code == 201, resp.text
    created = resp.json()
    assert created["imported"] is True
    assert created["run_id"] == "custom_upload_01"
    assert created["has_truth"] is False
    assert created["style"] == "未知"

    listed = client.get("/api/dataset").json()
    ids = {c["run_id"] for c in listed["cards"]}
    assert "custom_upload_01" in ids

    # 无标准答案样本经 infer_style_entry 校验应保持 truth={None, None} 且无 hit
    row = infer_style_entry({"sigmf_path": created["sigmf_path"]})
    assert row["truth"] == {"source": None, "style": None}
    assert row.get("hit") is None

    # 重复 run_id → 409
    dup = client.post(
        "/api/dataset/import",
        json={
            "run_id": "custom_upload_01",
            "meta_text": json.dumps(meta),
            "data_base64": base64.b64encode(raw_iq).decode("ascii"),
        },
    )
    assert dup.status_code == 409

    # 本机路径导入并显式补标准答案
    local_meta = tmp_path / "local_probe.sigmf-meta"
    local_data = tmp_path / "local_probe.sigmf-data"
    local_meta.write_text(json.dumps(meta), encoding="utf-8")
    local_data.write_bytes(raw_iq)
    resp2 = client.post(
        "/api/dataset/import",
        json={
            "run_id": "custom_local_02",
            "sigmf_path": str(local_meta),
            "style": "tone",
            "power_dbm": -12,
        },
    )
    assert resp2.status_code == 201
    assert resp2.json()["has_truth"] is True
    assert resp2.json()["style"] == "tone"

    block = build_dataset_area()
    assert "http://" not in block and "https://" not in block
    assert "'/api/dataset/import'" in block
    assert "dsla-open-import" in block
