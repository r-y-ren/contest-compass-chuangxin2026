"""build_link_quality_area 对抗测试（R159·演进轮⑫）：模板锚点+空态不冒充+
collect_link_quality 聚合（真串口判别/档位窗对齐/两空态族）+端点 TestClient
（/api/link_quality 聚合/空态 200/缺参·穿越 400）+serve_console 仪表页挂载。

用例名统一 test_link_quality_ 前缀（slug 可发现性——B19 三轴中#4 先例）。
"""
from __future__ import annotations

import pytest

from src.build_link_quality_area.build_link_quality_area import (
    EMPTY_NOTE,
    LINK_QUALITY_CARD_CLASS,
    build_link_quality_area,
    collect_link_quality,
)

try:  # TestClient 同源依赖 fastapi+httpx——任一缺失即整族 skip
    from fastapi.testclient import TestClient

    _HAS_TESTCLIENT = True
except ImportError:  # pragma: no cover - 环境相关
    _HAS_TESTCLIENT = False

needs_fastapi = pytest.mark.skipif(
    not _HAS_TESTCLIENT, reason="环境缺 fastapi/httpx——TestClient 不可用"
)

#: kpi.csv 表头（record_run_streams KPI_HEADER 口径）。
_KPI_HEADER = "timestamp_ms,link,source,per,judge_per,rssi_dbm,retries,per_note\n"


def _write_run(
    tmp_path, name: str, kpi_rows: "list[str] | None", events: "list[str] | None"
) -> str:
    """合成 run 目录：kpi.csv/events.jsonl 按行写入（None=不落该文件）。"""
    run_dir = tmp_path / "runs" / name
    run_dir.mkdir(parents=True)
    if kpi_rows is not None:
        (run_dir / "kpi.csv").write_text(
            _KPI_HEADER + "".join(row + "\n" for row in kpi_rows), encoding="utf-8"
        )
    if events is not None:
        (run_dir / "events.jsonl").write_text(
            "".join(line + "\n" for line in events), encoding="utf-8"
        )
    return str(run_dir)


# ---------------------------------------------------------------------------
# 模板锚点（静态区块）
# ---------------------------------------------------------------------------


def test_link_quality_template_anchors_and_card_class():
    """模板锚点：section id/卡片 class 常量同值引用/fetch 接线/空态文案字面/
    时间线 SVG+档位表挂点；纯静态（两次调用逐位一致）且零外链。"""
    block = build_link_quality_area()
    assert 'id="link-quality-area"' in block
    assert LINK_QUALITY_CARD_CLASS == "link-quality-card"
    assert block.count(f'class="{LINK_QUALITY_CARD_CLASS}"') >= 2  # 时间线卡+档位卡
    assert "'/api/link_quality?run_id='" in block  # 原生 fetch 接线（query 直拼）
    assert "encodeURIComponent" in block  # run_id 编码防注入
    assert EMPTY_NOTE in block  # 空态固定文案上屏（不冒充）
    assert "实测 PER 时间线" in block and "档位-PER" in block
    assert "polyline" in block and "circle" in block  # 散点/折线绘制
    assert "lqa-step-table" in block  # 档位-PER 表挂点
    assert "http://" not in block and "https://" not in block  # 零外链（R56 口径）
    assert build_link_quality_area() == block  # 纯静态模板


# ---------------------------------------------------------------------------
# collect_link_quality 聚合（模块单测）
# ---------------------------------------------------------------------------


def test_link_quality_collect_aggregates_real_serial_samples_by_step(tmp_path):
    """聚合主形态：kpi 真串口行（link 非 sim）入样、sim 行剔除；power_step
    档位升序；样本按 [ts_i, ts_{i+1}) 窗对齐（首档前归 step=None 基线窗）；
    per_mean/n 口径=参与均值的实测 PER 样本。"""
    run_dir = _write_run(
        tmp_path,
        "run-aggr",
        [
            "100.0,sim,sim,0.0,0.0,,0,",  # sim 行剔除
            "900.0,nrf24,nrf24,0.0,,,2,",  # 首档前 → 基线窗 step=None
            "1100.0,nrf24,nrf24,0.1,,,3,",
            "1200.0,nrf24,nrf24,0.3,,,4,",  # 档 1 窗 [1000,2000)
            "2500.0,nrf24,nrf24,0.5,,,5,",  # 档 2 窗 [2000,+inf)
            "2600.0,esp32,esp32,0.7,,,1,",  # 多链路来源并计
        ],
        [
            '{"type": "protocol_start", "style": "tone"}',
            '{"type": "power_step", "step": 1, "target_db": -10.0, "ts": 1000}',
            '{"type": "power_step", "step": 2, "target_db": -5.0, "ts": 2000}',
            "not-json-line",  # 坏行跳过
            '{"type": "baseline", "passed": true}',  # 非 power_step 跳过
        ],
    )
    result = collect_link_quality(run_dir)
    assert result["run_id"] == "run-aggr"
    assert [s["link"] for s in result["samples"]] == [
        "nrf24",
        "nrf24",
        "nrf24",
        "nrf24",
        "esp32",
    ]
    assert result["samples"][0] == {
        "ts": 900.0,
        "per": 0.0,
        "link": "nrf24",
        "retries": 2,
    }
    # R175：每档增 window_end（非末档＝下一档 ts；末档＝None——本例无 stop 事件，沿文件末）
    assert result["steps"] == [
        {"ts": 1000.0, "target_db": -10.0, "step": 1, "window_end": 2000.0},
        {"ts": 2000.0, "target_db": -5.0, "step": 2, "window_end": None},
    ]
    assert result["window_end"] == {"ts": None, "source": "file_end"}
    # R177：既有四键语义不变；本例无 judge_window 事件 → 每行走存量口径（帧级区间）
    assert result["by_step"] == [
        {
            "step": None, "target_db": None, "per_mean": 0.0, "n": 1,
            "n_frames": None, "n_judged": 1, "n_sent": None, "n_lost": None,
            "per": 0.0, "wilson95": [0.0, 0.7934506856227626], "ci_basis": "frames",
            "comparable": None, "incomparable_reason": None, "source": "kpi_aggregate",
        },
        {
            "step": 1, "target_db": -10.0, "per_mean": 0.2, "n": 2,
            "n_frames": None, "n_judged": 2, "n_sent": None, "n_lost": None,
            "per": 0.2, "wilson95": [0.01762700262264605, 0.776944860873362],
            "ci_basis": "frames",
            "comparable": None, "incomparable_reason": None, "source": "kpi_aggregate",
        },
        {
            "step": 2, "target_db": -5.0, "per_mean": 0.6, "n": 2,
            "n_frames": None, "n_judged": 2, "n_sent": None, "n_lost": None,
            "per": 0.6, "wilson95": [0.13155529025503765, 0.936920755246293],
            "ci_basis": "frames",
            "comparable": None, "incomparable_reason": None, "source": "kpi_aggregate",
        },
    ]
    assert "5 条" in result["note"] and "2 档" in result["note"]
    # R175：无 stop 事件而有档位 → note 末尾追加 file_end 说明
    assert result["note"].endswith(
        "；window_end=file_end（无 ladder_stop／protocol_stop 事件，末档沿文件末）"
    )


def test_link_quality_collect_step_ordinal_fallback_and_ts_skips(tmp_path):
    """power_step 事件缺 step 档序号 → 升序位次回退；缺 target_db → None
    如实；ts 非法事件跳过。"""
    run_dir = _write_run(
        tmp_path,
        "run-ordinal",
        ["10.0,nrf24,nrf24,0.2,,,0,"],
        [
            '{"type": "power_step", "ts": "bad", "target_db": -1.0}',  # ts 非法跳过
            '{"type": "power_step", "ts": 5.0}',  # 无 step/target_db
        ],
    )
    result = collect_link_quality(run_dir)
    assert result["steps"] == [
        {"ts": 5.0, "target_db": None, "step": 0, "window_end": None}
    ]
    assert result["by_step"] == [
        {
            "step": 0, "target_db": None, "per_mean": 0.2, "n": 1,
            "n_frames": None, "n_judged": 1, "n_sent": None, "n_lost": None,
            "per": 0.2, "wilson95": [0.009534483580070918, 0.8665359277935867],
            "ci_basis": "frames",
            "comparable": None, "incomparable_reason": None, "source": "kpi_aggregate",
        }
    ]


def test_link_quality_collect_real_samples_without_steps_single_window(tmp_path):
    """实测样本在位但无 power_step 事件 → 聚合为单条 step=None 窗，note 注明
    未做档位对齐（不虚构档位）。"""
    run_dir = _write_run(
        tmp_path, "run-nostep", ["1.0,nrf24,nrf24,0.1,,,0,", "2.0,nrf24,nrf24,0.3,,,0,"], []
    )
    result = collect_link_quality(run_dir)
    assert len(result["samples"]) == 2
    assert result["steps"] == []
    assert result["by_step"] == [
        {
            "step": None, "target_db": None, "per_mean": 0.2, "n": 2,
            "n_frames": None, "n_judged": 2, "n_sent": None, "n_lost": None,
            "per": 0.2, "wilson95": [0.01762700262264605, 0.776944860873362],
            "ci_basis": "frames",
            "comparable": None, "incomparable_reason": None, "source": "kpi_aggregate",
        }
    ]
    assert "无 power_step" in result["note"]


@pytest.mark.parametrize(
    "kpi_rows,events",
    [
        (None, None),  # run 目录在但两文件全缺
        (["1.0,sim,sim,0.0,0.0,,0,"], None),  # 仅 sim 行 → 无实测
        ([], []),  # 空文件两枚
    ],
    ids=["no-files", "sim-only", "empty-files"],
)
def test_link_quality_collect_empty_states(tmp_path, kpi_rows, events):
    """空态族：无文件/仅 sim 源/空文件 → samples/by_step 空 + 固定空态文案
    （不冒充），不抛。"""
    run_dir = _write_run(tmp_path, "run-empty", kpi_rows, events)
    result = collect_link_quality(run_dir)
    # R175（主会话裁决）：空态与改前逐字相同——既有五键，不带 window_end 键
    assert result == {
        "run_id": "run-empty",
        "samples": [],
        "steps": [],
        "by_step": [],
        "note": EMPTY_NOTE,
    }


def test_link_quality_collect_missing_run_dir_empty_state(tmp_path):
    """run 不存在 → 空态结构（端点 200 承载的同一口径），不抛。"""
    result = collect_link_quality(str(tmp_path / "runs" / "no-such-run"))
    # R175（主会话裁决）：空态与改前逐字相同——既有五键，不带 window_end 键
    assert result == {
        "run_id": "no-such-run",
        "samples": [],
        "steps": [],
        "by_step": [],
        "note": EMPTY_NOTE,
    }


# ---------------------------------------------------------------------------
# 端点（TestClient——合成 run 目录两形态）
# ---------------------------------------------------------------------------


def _client_config(tmp_path) -> dict:
    """serve_console dry_run 最小 config（report_root=合成 runs 根）。"""
    rroot = tmp_path / "runs"
    rroot.mkdir(parents=True, exist_ok=True)
    return {
        "scenario_dir": str(tmp_path / "scenarios"),
        "report_root": str(rroot),
        "port": 8642,
        "host": "127.0.0.1",
        "dry_run": True,
        "stop_flag": {"flag": False},
    }


@needs_fastapi
def test_link_quality_endpoint_aggregates_synthetic_run(tmp_path):
    """端点主形态：合成 run（kpi 真串口+sim 混行+events power_step）→ 200
    聚合 JSON（samples/steps/by_step 形状与 collect_link_quality 同源）。"""
    from src.serve_console.serve_console import serve_console

    _write_run(
        tmp_path,
        "run-ep",
        [
            "500.0,sim,sim,0.0,0.0,,0,",
            "1050.0,nrf24,nrf24,0.1,,,2,",
            "1060.0,nrf24,nrf24,0.3,,,2,",
        ],
        ['{"type": "power_step", "step": 3, "target_db": -15.0, "ts": 1000}'],
    )
    result = serve_console(_client_config(tmp_path))
    with TestClient(result["app"]) as client:
        resp = client.get("/api/link_quality", params={"run_id": "run-ep"})
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["run_id"] == "run-ep"
    assert [s["link"] for s in payload["samples"]] == ["nrf24", "nrf24"]
    # R175／R177：端点原样返回 collect_link_quality 的字典（steps 带 window_end、
    # by_step 带逐档格十键、顶层 window_end 键）——存量口径（无 judge_window 事件）
    assert payload["steps"] == [
        {"ts": 1000.0, "target_db": -15.0, "step": 3, "window_end": None}
    ]
    assert payload["window_end"] == {"ts": None, "source": "file_end"}
    assert payload["by_step"] == [
        {
            "step": 3, "target_db": -15.0, "per_mean": 0.2, "n": 2,
            "n_frames": None, "n_judged": 2, "n_sent": None, "n_lost": None,
            "per": 0.2, "wilson95": [0.01762700262264605, 0.776944860873362],
            "ci_basis": "frames",
            "comparable": None, "incomparable_reason": None, "source": "kpi_aggregate",
        }
    ]


@needs_fastapi
def test_link_quality_endpoint_empty_state_200_never_500(tmp_path):
    """端点空态：run 不存在/仅 sim 数据 → 200 空态 JSON（不 500 不冒充）。"""
    from src.serve_console.serve_console import serve_console

    _write_run(
        tmp_path, "run-simonly", ["1.0,sim,sim,0.0,0.0,,0,"], None
    )
    result = serve_console(_client_config(tmp_path))
    with TestClient(result["app"]) as client:
        missing = client.get("/api/link_quality", params={"run_id": "no-such"})
        simonly = client.get("/api/link_quality", params={"run_id": "run-simonly"})
    assert missing.status_code == 200
    assert missing.json()["samples"] == []
    assert missing.json()["note"] == EMPTY_NOTE
    assert simonly.status_code == 200
    assert simonly.json()["samples"] == []
    assert simonly.json()["note"] == EMPTY_NOTE


@needs_fastapi
def test_link_quality_endpoint_rejects_missing_and_traversal_run_id(tmp_path):
    """端点输入防御：run_id 缺失/空白 → 400 field='run_id'；穿越形态
    （../）→ 400（_has_traversal 复用 R125 口径）。"""
    from src.serve_console.serve_console import serve_console

    result = serve_console(_client_config(tmp_path))
    with TestClient(result["app"]) as client:
        absent = client.get("/api/link_quality")
        blank = client.get("/api/link_quality", params={"run_id": "  "})
        traversal = client.get("/api/link_quality", params={"run_id": "../../etc"})
    assert absent.status_code == 400 and "run_id" in absent.text
    assert blank.status_code == 400
    assert traversal.status_code == 400


@needs_fastapi
def test_link_quality_area_mounted_on_instruments_page(tmp_path):
    """挂载：缺省装配 instruments 页注入 link-quality 区块（锚 id+fetch 接线
    +空态文案在模板）；显式 static_pages 直通不注入（R57/R60 同口径）。"""
    from src.serve_console.serve_console import serve_console

    cfg = _client_config(tmp_path)
    cfg["scenario_dir"] = str(tmp_path / "scenarios")  # 缺省装配路径
    result = serve_console(cfg)
    with TestClient(result["app"]) as client:
        page = client.get("/pages/instruments").text
        overview = client.get("/pages/overview").text
    assert 'id="link-quality-area"' in page
    assert "'/api/link_quality?run_id='" in page
    assert EMPTY_NOTE in page
    assert "http://" not in page and "https://" not in page
    assert "link-quality-area" not in overview  # 其余骨架页不受注入影响

    cfg2 = _client_config(tmp_path)
    cfg2["static_pages"] = {"instruments.html": "<html><body>x</body></html>"}
    result2 = serve_console(cfg2)
    with TestClient(result2["app"]) as client2:
        page2 = client2.get("/pages/instruments").text
    assert "link-quality-area" not in page2  # 显式直通：不注入


# ---------------------------------------------------------------------------
# 档位-PER 曲线（B90 处置②a，对抗 A1 收口：文档写曲线——实现不再是只有表）
# ---------------------------------------------------------------------------


def test_link_quality_template_step_curve_anchor_and_wiring():
    """曲线锚：档位卡内 SVG 曲线元素（lqa-step-svg/lqa-step-curve）与聚合表
    并存（信息等价双呈现）；drawStepCurve 消费 by_step 行键（per_mean/step/n/
    target_db）、折线 polyline+逐点 circle/text 标注、title 悬停明细；load
    接线 data.by_step 同源（既有聚合零变）；零外链+纯静态。"""
    import re

    block = build_link_quality_area()
    assert 'id="lqa-step-svg"' in block  # 曲线 SVG 挂点（档位卡内）
    assert 'class="lqa-step-curve"' in block
    assert 'id="lqa-step-table"' in block  # 表格保留——曲线与表并存
    # B90 补审 I4 加固：接线断言不得被行注释形态绕过（变异实证——纯源码子串
    # 检查对 `// drawStepCurve(...);` 同样命中全绿）。要求调用行前缀仅空白
    # （活跃代码），注释形态必红。
    call_lines = [
        line
        for line in block.splitlines()
        if "drawStepCurve(data.by_step || [])" in line
    ]
    assert call_lines, "drawStepCurve 接线调用缺失"
    assert all(
        line.split("drawStepCurve(data.by_step || [])")[0].strip() == ""
        for line in call_lines
    ), "drawStepCurve 接线必须是活跃调用（非注释形态）"
    body = re.search(
        r"var drawStepCurve = (.*?);\n  var renderStepTable", block, re.S
    )
    assert body, "drawStepCurve 函数体缺失"
    curve = body.group(1)
    assert "per_mean" in curve and "p.step" in curve  # 横轴=档位序、纵轴=per_mean
    assert "p.n" in curve and "target_db" in curve  # title 悬停明细键
    assert "polyline" in curve  # 折线
    assert "circle" in curve and "<text" in curve  # 点+逐点数值标注
    assert "innerHTML" in curve  # 与时间线同款零外链绘制口径
    assert "http://" not in block and "https://" not in block
    assert build_link_quality_area() == block  # 纯静态模板


@needs_fastapi
def test_link_quality_endpoint_two_step_by_step_feeds_curve_and_table(tmp_path):
    """端点数据渲染（曲线与表同源数据面）：合成 run 两档 power_step+窗内真串口
    样本 → by_step 恰两档（per_mean 按窗对齐均值）——档位-PER 曲线（横轴=档位
    序、纵轴=per_mean）与聚合表消费的同一份数据。"""
    from src.serve_console.serve_console import serve_console

    _write_run(
        tmp_path,
        "run-curve2",
        [
            "1100.0,nrf24,nrf24,0.1,,,1,",
            "1300.0,nrf24,nrf24,0.3,,,1,",  # 档 1 窗 [1000,2000) → per_mean 0.2
            "2500.0,nrf24,nrf24,0.5,,,1,",
            "2700.0,nrf24,nrf24,0.7,,,1,",  # 档 2 窗 [2000,+inf) → per_mean 0.6
        ],
        [
            '{"type": "power_step", "step": 1, "target_db": -10.0, "ts": 1000}',
            '{"type": "power_step", "step": 2, "target_db": -5.0, "ts": 2000}',
        ],
    )
    result = serve_console(_client_config(tmp_path))
    with TestClient(result["app"]) as client:
        resp = client.get("/api/link_quality", params={"run_id": "run-curve2"})
    assert resp.status_code == 200
    payload = resp.json()
    # R175／R177：既有四键零变；每行增十键（存量口径），steps 每档增 window_end
    assert payload["by_step"] == [
        {
            "step": 1, "target_db": -10.0, "per_mean": 0.2, "n": 2,
            "n_frames": None, "n_judged": 2, "n_sent": None, "n_lost": None,
            "per": 0.2, "wilson95": [0.01762700262264605, 0.776944860873362],
            "ci_basis": "frames",
            "comparable": None, "incomparable_reason": None, "source": "kpi_aggregate",
        },
        {
            "step": 2, "target_db": -5.0, "per_mean": 0.6, "n": 2,
            "n_frames": None, "n_judged": 2, "n_sent": None, "n_lost": None,
            "per": 0.6, "wilson95": [0.13155529025503765, 0.936920755246293],
            "ci_basis": "frames",
            "comparable": None, "incomparable_reason": None, "source": "kpi_aggregate",
        },
    ]


# ---------------------------------------------------------------------------
# B90 补审 I3 修复回归：step 标签撞值（重复 step 事件）聚合如实分列
# ---------------------------------------------------------------------------
def test_link_quality_collect_duplicate_step_labels_split_by_window(tmp_path):
    """I3 主断言（卡片侧）：两个 power_step 事件 step 同值（1/1，事件形状
    异常）→ 修前按标签聚合把两窗样本混合再渲染两行同均值幻影重复（对抗
    实证：两行同 per_mean 同 n、target_db 被后写覆盖）；修后按窗身份分列
    ——各窗各自 per_mean/n、target_db 各归各窗。"""
    run_dir = _write_run(
        tmp_path,
        "run-dupstep",
        [
            "1100.0,nrf24,nrf24,0.1,,,1,",  # 窗 0 [1000,2000)
            "1200.0,nrf24,nrf24,0.3,,,2,",
            "2500.0,nrf24,nrf24,0.5,,,3,",  # 窗 1 [2000,+inf)
        ],
        [
            '{"type": "power_step", "step": 1, "target_db": -10.0, "ts": 1000}',
            '{"type": "power_step", "step": 1, "target_db": -5.0, "ts": 2000}',
        ],
    )
    result = collect_link_quality(run_dir)
    # R177：窗标签重复的窗不对应格——本例无 judge_window 事件，两窗各走存量口径
    assert result["by_step"] == [
        {
            "step": 1, "target_db": -10.0, "per_mean": 0.2, "n": 2,
            "n_frames": None, "n_judged": 2, "n_sent": None, "n_lost": None,
            "per": 0.2, "wilson95": [0.01762700262264605, 0.776944860873362],
            "ci_basis": "frames",
            "comparable": None, "incomparable_reason": None, "source": "kpi_aggregate",
        },
        {
            "step": 1, "target_db": -5.0, "per_mean": 0.5, "n": 1,
            "n_frames": None, "n_judged": 1, "n_sent": None, "n_lost": None,
            "per": 0.5, "wilson95": [0.05462075552885204, 0.945379244471148],
            "ci_basis": "frames",
            "comparable": None, "incomparable_reason": None, "source": "kpi_aggregate",
        },
    ]


def test_link_quality_reads_twelve_column_kpi_by_name(tmp_path):
    """R176（B98+ 批间门处置·对抗 H7）：kpi 表头 8→12 列后，真串口源样本行经
    _read_real_serial_samples 按列名取值——与同一批数据的 8 列文件读回逐位相同
    （尾部四列 sent_delta/lost_delta/err_delta/exposed 不参与；sim 行照旧剔除）。
    补本例前，该读取口对 12 列文件的兼容只有“两边 0 行”的空转证据。"""
    import os

    from src.build_link_quality_area.build_link_quality_area import (
        _read_real_serial_samples,
    )

    data = [
        "1000.5,dut_nrf24,nrf24,0.0,0.0,,0,",
        "2000.5,dut_nrf24,nrf24,1.0,1.0,,2,blocked",
        "3000.5,dut_esp32,esp32,0.02,0.02,-60.5,1,",
        "4000.5,sim,sim,0.0,0.0,,0,",  # sim 行：按设计剔除
    ]
    eight = _write_run(tmp_path, "eight", data, None)
    twelve_dir = tmp_path / "runs" / "twelve"
    twelve_dir.mkdir(parents=True)
    (twelve_dir / "kpi.csv").write_text(
        _KPI_HEADER.rstrip("\n")
        + ",sent_delta,lost_delta,err_delta,exposed\n"
        + "".join(row + ",50,2,0,1\n" for row in data),
        encoding="utf-8",
    )

    rows_eight = _read_real_serial_samples(os.path.join(eight, "kpi.csv"))
    assert len(rows_eight) == 3
    assert (
        _read_real_serial_samples(os.path.join(str(twelve_dir), "kpi.csv")) == rows_eight
    )
