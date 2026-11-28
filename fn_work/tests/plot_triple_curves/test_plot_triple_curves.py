"""plot_triple_curves 对抗单测（B13 顶层，R25）：三 PNG 落盘/json 溯源/字体/降级/错误路径。

覆盖（≥11）：三 PNG 存在+魔数头+尺寸>0+返回契约、curves_data.json 可解析含三帧
且失效红点数据在 json、缺 matplotlib→CurvesError 含 pip 提示、全空 data→
CurvesError、单窗数据→partial True 两图仍出、out_dir 不存在自动建、out_dir 为
文件→CurvesError、帧A None 断点（窗口无判据）不炸、run_label 进三图标题、
字体全缺→fallback 不炸、data 形状错透传 ValueError、仅 KPI 无事件→partial+
missing 标注。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from src.plot_triple_curves import plot_triple_curves as ptc
from src.plot_triple_curves.plot_triple_curves import CurvesError, plot_triple_curves

#: PNG 魔数头（89 50 4E 47 0D 0A 1A 0A）。
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

_PNG_NAMES = (
    "curve_a_per_vs_level.png",
    "curve_b_throughput_vs_per.png",
    "curve_c_event_timeline.png",
)


def _full_data():
    """两窗+失效档标准夹具：帧A x=[-10,-5]、y=[0.10,0.30]、failure_x=[-5.0]。"""
    return {
        "kpi": [
            {"ts_ms": 150, "judge_per": 0.08},
            {"ts_ms": 250, "judge_per": 0.12},
            {"ts_ms": 350, "judge_per": 0.30},
        ],
        "events": [
            {"type": "power_step", "ts_ms": 100, "step": 0, "target_db": -10.0},
            {"type": "power_step", "ts_ms": 300, "step": 1, "target_db": -5.0},
        ],
        "failure_levels": [{"step": 1, "ts_ms": 320}],
    }


def _assert_png(path: Path) -> None:
    assert path.is_file(), f"PNG 未落盘: {path}"
    assert path.stat().st_size > 0, f"PNG 为空文件: {path}"
    assert path.read_bytes()[:8] == _PNG_MAGIC, f"非 PNG 魔数头: {path}"


def test_triple_curves_full_data_three_pngs_with_magic_and_contract(tmp_path):
    out = tmp_path / "plots"
    result = plot_triple_curves(_full_data(), str(out))

    assert [Path(p).name for p in result["png_paths"]] == list(_PNG_NAMES)
    for png in result["png_paths"]:
        _assert_png(Path(png))
    assert Path(result["data_path"]).name == "curves_data.json"
    assert Path(result["data_path"]).is_file()
    assert result["partial"] is False
    assert result["partial_reason"] is None  # B13 复审低#4：非 partial 无成因
    assert result["font"] in ("cjk", "fallback")
    assert result["missing"] == []


def test_triple_curves_json_parsable_with_frames_and_failure_points(tmp_path):
    result = plot_triple_curves(_full_data(), str(tmp_path))

    payload = json.loads(Path(result["data_path"]).read_text(encoding="utf-8"))
    assert set(payload["frames"]) >= {"frame_a", "frame_b", "frame_c"}
    # 失效红点数据（报告溯源）：step=1 → 对位窗 x=-5.0
    assert payload["frames"]["frame_a"]["failure_x"] == [-5.0]
    assert payload["frames"]["frame_a"]["y"] == pytest.approx([0.10, 0.30])
    assert payload["frames"]["frame_b"]["y"] == pytest.approx([0.90, 0.70])
    assert payload["plot"]["dpi"] == 150
    assert payload["plot"]["partial"] is False


def test_triple_curves_missing_matplotlib_curves_error_with_pip_hint(
    tmp_path, monkeypatch
):
    monkeypatch.setitem(sys.modules, "matplotlib", None)  # import 即 ImportError

    with pytest.raises(CurvesError) as excinfo:
        plot_triple_curves(_full_data(), str(tmp_path))

    assert "pip install matplotlib" in str(excinfo.value)


def test_triple_curves_all_empty_data_raises_curves_error(tmp_path):
    with pytest.raises(CurvesError):
        plot_triple_curves(
            {"kpi": [], "events": [], "failure_levels": []}, str(tmp_path)
        )


def test_triple_curves_single_window_partial_still_renders_ab(tmp_path):
    data = {
        "kpi": [{"ts_ms": 150, "judge_per": 0.2}],
        "events": [
            {"type": "power_step", "ts_ms": 100, "step": 0, "target_db": -10.0}
        ],
        "failure_levels": [],
    }
    out = tmp_path / "plots"

    result = plot_triple_curves(data, str(out))

    assert result["partial"] is True
    _assert_png(out / "curve_a_per_vs_level.png")
    _assert_png(out / "curve_b_throughput_vs_per.png")


def test_triple_curves_missing_out_dir_auto_created(tmp_path):
    out = tmp_path / "deep" / "nested" / "plots"

    result = plot_triple_curves(_full_data(), str(out))

    assert out.is_dir()
    for name in _PNG_NAMES:
        _assert_png(out / name)


def test_triple_curves_out_dir_is_file_raises_curves_error(tmp_path):
    target = tmp_path / "occupied"
    target.write_text("not a directory", encoding="utf-8")

    with pytest.raises(CurvesError):
        plot_triple_curves(_full_data(), str(target))


def test_triple_curves_none_breakpoint_window_renders_without_crash(tmp_path):
    data = {
        # 窗1 两行均无判据样本 → 帧A y=[0.1, None]（绘图断点）
        "kpi": [{"ts_ms": 150, "judge_per": 0.1}, {"ts_ms": 350}],
        "events": [
            {"type": "power_step", "ts_ms": 100, "step": 0, "target_db": -10.0},
            {"type": "power_step", "ts_ms": 300, "step": 1, "target_db": -5.0},
        ],
        "failure_levels": [],
    }

    result = plot_triple_curves(data, str(tmp_path))

    assert result["partial"] is True
    for png in result["png_paths"]:
        _assert_png(Path(png))
    payload = json.loads(Path(result["data_path"]).read_text(encoding="utf-8"))
    assert payload["frames"]["frame_a"]["y"][1] is None


def test_triple_curves_run_label_appears_in_all_titles(tmp_path, monkeypatch):
    import matplotlib.axes

    titles: list[str] = []
    original_set_title = matplotlib.axes.Axes.set_title

    def spy_set_title(self, label, *args, **kwargs):
        titles.append(str(label))
        return original_set_title(self, label, *args, **kwargs)

    monkeypatch.setattr(matplotlib.axes.Axes, "set_title", spy_set_title)

    plot_triple_curves(_full_data(), str(tmp_path), run_label="RUN-42")

    assert sum("RUN-42" in title for title in titles) >= 3  # 三图标题均带后缀


def test_triple_curves_font_fallback_when_no_cjk_font(tmp_path, monkeypatch):
    monkeypatch.setattr(
        ptc, "_CJK_FONT_CANDIDATES", ("NoSuchFontA", "NoSuchFontB")
    )

    result = plot_triple_curves(_full_data(), str(tmp_path))

    assert result["font"] == "fallback"
    for png in result["png_paths"]:
        _assert_png(Path(png))  # 缺字警告但不炸、图照出


def test_triple_curves_bad_data_shape_value_error_passthrough(tmp_path):
    with pytest.raises(ValueError):
        plot_triple_curves(
            {"kpi": "not-a-list", "events": [], "failure_levels": []}, str(tmp_path)
        )
    with pytest.raises(ValueError):
        plot_triple_curves(["not-a-dict"], str(tmp_path))


def test_triple_curves_kpi_only_partial_missing_frame_ab(tmp_path):
    data = {"kpi": [{"ts_ms": 100, "judge_per": 0.5}], "events": [], "failure_levels": []}

    result = plot_triple_curves(data, str(tmp_path))

    assert result["partial"] is True
    assert set(result["missing"]) == {"frame_a", "frame_b"}
    # 图C（KPI 时间线点）仍出
    _assert_png(tmp_path / "curve_c_event_timeline.png")


# ---------------------------------------------------------------------------
# B13 复审低#4：图A x 非空但 y 全 None → 空轴+「partial：无判据数据」轴注，
# partial_reason='no_judged_windows'；帧数据不足 → 'insufficient_frames'
# ---------------------------------------------------------------------------
def test_triple_curves_no_judged_windows_reason_and_annotation(tmp_path, monkeypatch):
    annotated: list[int] = []
    original = ptc._annotate_no_judged
    monkeypatch.setattr(
        ptc,
        "_annotate_no_judged",
        lambda ax: (annotated.append(1), original(ax))[1],
    )
    data = {
        # 两窗均开但 KPI 行无判据样本（judge_per=None/缺）→ 帧A x 非空、y 全 None
        "kpi": [{"ts_ms": 150, "judge_per": None}, {"ts_ms": 350}],
        "events": [
            {"type": "power_step", "ts_ms": 100, "step": 0, "target_db": -10.0},
            {"type": "power_step", "ts_ms": 300, "step": 1, "target_db": -5.0},
        ],
        "failure_levels": [],
    }

    result = plot_triple_curves(data, str(tmp_path))

    assert result["partial"] is True
    assert result["partial_reason"] == "no_judged_windows"
    assert annotated == [1]  # 图A 仍出空轴+「partial：无判据数据」轴注
    _assert_png(tmp_path / "curve_a_per_vs_level.png")
    payload = json.loads(Path(result["data_path"]).read_text(encoding="utf-8"))
    assert payload["plot"]["partial_reason"] == "no_judged_windows"
    assert payload["frames"]["frame_a"]["y"] == [None, None]


def test_triple_curves_insufficient_frames_reason(tmp_path):
    data = {  # 单窗单判据点：可绘点 <2 → partial_reason='insufficient_frames'
        "kpi": [{"ts_ms": 150, "judge_per": 0.2}],
        "events": [
            {"type": "power_step", "ts_ms": 100, "step": 0, "target_db": -10.0}
        ],
        "failure_levels": [],
    }

    result = plot_triple_curves(data, str(tmp_path))

    assert result["partial"] is True
    assert result["partial_reason"] == "insufficient_frames"
    assert result["missing"] == []  # 三帧均非空，仅可绘点不足（<2）


def test_frame_c_context_separates_blocked_kpi_and_folds_post_stop_tail(tmp_path):
    """图C 统计口径：judge_per=None 进 bad_kpi_ts（不混作正常绿点），延迟上报失效附带 judge_ts。"""
    data = {
        "kpi": [
            {"ts_ms": 5000, "judge_per": 0.0},
            {"ts_ms": 10000, "judge_per": 0.25},
            {"ts_ms": 15000, "judge_per": None, "per_note": "delta_overflow"},
            {"ts_ms": 50000, "judge_per": 0.0},  # 停发射后 34s 恢复轮询尾巴
        ],
        "events": [
            {"type": "protocol_start", "ts_ms": 0},
            {"type": "power_step", "ts_ms": 1000, "step": 0, "target_db": -5.0},
            {"type": "judge_window", "level_index": 0, "level_db": -5.0, "tx_start_ts": 1000, "tx_stop_ts": 5000, "per_mean": 0.0},
            {"type": "power_step", "ts_ms": 5100, "step": 1, "target_db": -3.0},
            {"type": "judge_window", "level_index": 1, "level_db": -3.0, "tx_start_ts": 5100, "tx_stop_ts": 10000, "per_mean": 0.25},
            {"type": "power_step", "ts_ms": 10100, "step": 2, "target_db": -1.0},
            {"type": "judge_window", "level_index": 2, "level_db": -1.0, "tx_start_ts": 10100, "tx_stop_ts": 15000, "per_mean": None, "incomparable_reason": "link_blocked"},
            {"type": "protocol_stop", "ts_ms": 15200},
        ],
        "failure_levels": [{"step": 1, "ts_ms": 15200, "failure_level_db": -3.0, "per_at_failure": 0.25}],
    }
    frames = ptc.build_curve_frames(data)
    ctx = ptc._extract_plot_context(data, frames)
    assert ctx["ok_kpi_ts"] == {5000.0, 50000.0}
    assert ctx["high_per_ts"] == {10000.0}
    assert ctx["bad_kpi_ts"] == {15000.0}
    assert ctx["failure_details"][0]["judge_ts"] == 10000.0

    result = plot_triple_curves(data, str(tmp_path), run_label="FOLD-CHECK")
    _assert_png(tmp_path / "curve_c_event_timeline.png")
    assert result["partial"] is False


def test_frame_b_real_packet_throughput_and_retries_dual_axis(tmp_path):
    """图B 双轴实测模式：含 sent_delta/lost_delta/retries 时提取每档有效包数与平均/峰值重传并正常出图。"""
    data = {
        "kpi": [
            {"ts_ms": 2000, "judge_per": 0.0, "sent_delta": 100, "lost_delta": 0, "retries": 5},
            {"ts_ms": 4000, "judge_per": 0.02, "sent_delta": 95, "lost_delta": 2, "retries": 65},
            {"ts_ms": 6000, "judge_per": 0.35, "sent_delta": 60, "lost_delta": 21, "retries": 180},
            {"ts_ms": 8000, "judge_per": None, "sent_delta": 0, "lost_delta": 0, "retries": 320},
        ],
        "events": [
            {"type": "power_step", "ts_ms": 1000, "step": 0, "target_db": -8.0},
            {"type": "judge_window", "level_index": 0, "level_db": -8.0, "n_sent": 100, "n_lost": 0, "tx_start_ts": 1000, "tx_stop_ts": 2000, "per_mean": 0.0},
            {"type": "power_step", "ts_ms": 3000, "step": 1, "target_db": -5.0},
            {"type": "judge_window", "level_index": 1, "level_db": -5.0, "n_sent": 95, "n_lost": 2, "tx_start_ts": 3000, "tx_stop_ts": 4000, "per_mean": 0.02},
            {"type": "power_step", "ts_ms": 5000, "step": 2, "target_db": -3.0},
            {"type": "judge_window", "level_index": 2, "level_db": -3.0, "n_sent": 60, "n_lost": 21, "tx_start_ts": 5000, "tx_stop_ts": 6000, "per_mean": 0.35},
            {"type": "power_step", "ts_ms": 7000, "step": 3, "target_db": -1.0},
            {"type": "judge_window", "level_index": 3, "level_db": -1.0, "n_sent": None, "n_lost": None, "tx_start_ts": 7000, "tx_stop_ts": 8000, "per_mean": None, "incomparable_reason": "link_blocked"},
            {"type": "protocol_stop", "ts_ms": 8200},
        ],
        "failure_levels": [{"step": 2, "ts_ms": 8200, "failure_level_db": -3.0, "per_at_failure": 0.35}],
    }
    frames = ptc.build_curve_frames(data)
    ctx = ptc._extract_plot_context(data, frames)
    tel = ctx["step_telemetry"]
    assert [t["n_ok"] for t in tel] == [100.0, 93.0, 39.0, 0.0]
    assert [t["n_lost"] for t in tel] == [0.0, 2.0, 21.0, 0.0]
    assert [t["mean_retries"] for t in tel] == [5.0, 65.0, 180.0, 320.0]

    result = plot_triple_curves(data, str(tmp_path), run_label="DUAL-B")
    _assert_png(tmp_path / "curve_b_throughput_vs_per.png")
    assert result["partial"] is False


def test_build_report_read_kpi_rows_and_mixed_overflow_window(tmp_path):
    """build_report._read_kpi_rows 保留 retries/sent_delta/lost_delta/per_note，且 9 overflow + 1 blocked 判为阻断。"""
    from src.build_report.build_report import _read_kpi_rows

    csv_path = tmp_path / "kpi.csv"
    csv_path.write_text(
        "timestamp_ms,link,source,per,judge_per,rssi_dbm,retries,per_note,sent_delta,lost_delta,err_delta,exposed\n"
        "2000,nrf24,nrf24,0.0,0.0,,12,,25,0,,1\n"
        "6000,nrf24,nrf24,,,,350,delta_overflow,2,15,,1\n"
        "6000,nrf24,nrf24,1.0,1.0,,370,blocked,0,15,,1\n",
        encoding="utf-8",
    )
    kpi = _read_kpi_rows(str(csv_path))
    assert kpi is not None and len(kpi) == 3
    assert kpi[0]["retries"] == 12.0 and kpi[0]["sent_delta"] == 25.0
    assert kpi[1]["per_note"] == "delta_overflow"

    data = {
        "kpi": kpi,
        "events": [
            {"type": "power_step", "ts_ms": 1000, "step": 0, "target_db": -10.0},
            {"type": "judge_window", "level_index": 0, "level_db": -10.0, "n_sent": 250, "n_lost": 0, "tx_start_ts": 1000, "tx_stop_ts": 2000, "per_mean": 0.0},
            {"type": "power_step", "ts_ms": 3000, "step": 1, "target_db": 0.0},
            {"type": "judge_window", "level_index": 1, "level_db": 0.0, "n_frames": 10, "n_judged": 1, "n_sent": None, "n_lost": None, "per_mean": 1.0, "incomparable_reason": "insufficient_judged_frames", "tx_start_ts": 3000, "tx_stop_ts": 6000},
            {"type": "protocol_stop", "ts_ms": 6100},
        ],
        "failure_levels": [{"step": 1, "ts_ms": 6100, "failure_level_db": 0.0, "per_at_failure": 1.0}],
    }
    frames = ptc.build_curve_frames(data)
    ctx = ptc._extract_plot_context(data, frames)
    assert 1 in ctx["blocked_indices"]
    assert 6000.0 in ctx["bad_kpi_ts"]
    assert 6000.0 not in ctx["high_per_ts"]
    assert ctx["step_telemetry"][1]["blocked"] is True
    assert ctx["step_telemetry"][0]["mean_retries"] == 12.0
    res = plot_triple_curves(data, str(tmp_path), run_label="MIXED-OVERFLOW")
    assert res["partial"] is False
