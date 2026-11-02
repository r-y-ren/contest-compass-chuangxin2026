"""sim 交付态数据面硬判据测试族（走查环 F2/F3/F4 修复验收，2026-10-14）：
真跑一个 record:true 最小 sim 场景（run_scenario 无头入口——与操控台缺省
runner 同一执行管线），断言四条硬判据：

① monitor.csv 数据行 > 0（SimBackend 静默态底噪块——采集窗在发射窗外也有
   数据；旧口径「sim monitor.csv 恒空」作废，见 batches/requirements 申报行）；
② SigMF 录音 data 文件字节数 > 0 且 meta core:num_samples > 0（旧口径 0 字节
   空录音作废——AI 训练/回放数据面在 sim 交付态可达）；
③ report.md 三元曲线段无「缺帧」标注且 curves_data.json 开窗各档有判据样本
   （kpi 行主机单调钟盖戳+gb 判据窗样本重追加——旧口径图A/图B 空帧作废）；
④ demo_sitl_bridge 对该运行输出非空映射（PER-功率台阶可提取——SITL 门在
   sim 交付态可达）。

R88 交窗测试族（2026-10-15 追加，tap_tx_window_blocks 装配接线验收）：
⑤ 交窗判据——events.jsonl 首 power_step ts→ladder_stop ts（ts_ms 域）窗内
   monitor.csv 有行，且窗内行承载发射环回内容（功率显著高于底噪口径，非
   synthetic:noise_floor 量级）+ SigMF 首个数据块为发射环回块（块均功率
   dB > -80，底噪 -110dBm 级）；
⑥ 样式可分性——同场景仅改 style（tone vs bandlimited_noise）两轮实跑，各自
   SigMF data 全量 FFT 峰值集中度（峰均比）tone 显著高于 bandlimited_noise
   （相差 >6dB）——录音承载样式调制而非均质底噪；
⑦ 急停/停发射先行不破——本文件无急停用例，由 tests/run_demo 全目录回归
   证明（B24 C1 急停族+tap dwell 分片停检共用 EmergencyStopRequested 路径）。

用例名统一 ``test_sim_delivery_`` 前缀（`pytest -k sim_delivery` 发现）。
"""
import csv
import json
import math
import os

import numpy as np
import pytest

from src.demo_sitl_bridge.demo_sitl_bridge import demo_sitl_bridge
from src.run_demo.run_demo import run_scenario

#: record:true 最小 sim 场景（gb42590 快路径+dwell 100ms——功率档事件 int 毫秒
#: 戳可分辨，判据窗样本逐档归位）。
_SCENARIO = {
    "style": "tone",
    "fs": 1.0e6,
    "freq_hz": 2.4e9,
    "power_dbm": -10.0,
    "duration_s": 0.005,
    "backend": "sim",
    "judge_per_threshold": 0.10,
    "scenario_type": "gb42590",
    "judge_min_samples": 2,
    "dwell_s": 0.1,
    "baseline_samples": 10,
    "record": True,
    "bands": [[2400.0, 2483.5]],
    "shielded_box": True,
    "dut_scope": "self_built",
}


@pytest.fixture(scope="module")
def delivered_run(tmp_path_factory):
    """真跑一次 record:true 场景（模块级复用——sim 秒级快路径），返回
    (report_root, run_dir)。"""
    root = tmp_path_factory.mktemp("sim_delivery")
    result = run_scenario(dict(_SCENARIO), out_root=str(root))
    assert result["status"] == "completed" and result["exit_code"] == 0
    return str(root), result["run_dir"]


def test_sim_delivery_monitor_csv_has_data_rows(delivered_run):
    """① 监测路：monitor.csv 数据行 > 0（表头外有 bin 行——静默态底噪块兑现
    「发射窗外采集窗也有数据」，旧恒空口径作废）。"""
    _, run_dir = delivered_run
    with open(os.path.join(run_dir, "monitor.csv"), newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    assert rows[0][:1] == ["timestamp_ms"]  # 表头在位
    assert len(rows) - 1 > 0  # 数据行 > 0（硬判据①）
    assert all(len(row) == 4 and row[3] == "ok" for row in rows[1:100])  # bin 行四列口径


def test_sim_delivery_sigmf_recording_nonempty(delivered_run):
    """② 录制路：SigMF data 字节数 > 0 且 core:num_samples > 0（流式 tee 收到
    非空 IQ 块——旧 0 字节空录音口径作废，AI 训练/回放数据面可达）。"""
    _, run_dir = delivered_run
    rec_dir = os.path.join(run_dir, "recordings")
    metas = sorted(n for n in os.listdir(rec_dir) if n.endswith(".sigmf-meta"))
    assert metas, "recordings/ 无 .sigmf-meta（录制未落盘）"
    meta_path = os.path.join(rec_dir, metas[0])
    data_path = meta_path[: -len(".sigmf-meta")] + ".sigmf-data"
    assert os.path.getsize(data_path) > 0  # 硬判据②a：data 非零字节
    with open(meta_path, encoding="utf-8") as fh:
        meta = json.load(fh)
    assert meta["global"]["core:num_samples"] > 0  # 硬判据②b：样本数 > 0


def test_sim_delivery_report_curves_windows_have_samples(delivered_run):
    """③ 报告曲线：report.md 三元曲线段无「缺帧」标注 + curves_data.json 各
    power_step 窗均有判据样本（window_sizes 全 > 0）且 missing==[]——开窗有
    样本（旧「图A/图B 空帧：no_judged_windows」口径作废）。"""
    _, run_dir = delivered_run
    with open(os.path.join(run_dir, "report.md"), encoding="utf-8") as fh:
        report = fh.read()
    assert "缺帧" not in report  # 硬判据③a：无缺帧标注
    with open(os.path.join(run_dir, "plots", "curves_data.json"), encoding="utf-8") as fh:
        curves = json.load(fh)
    frame_a = curves["frames"]["frame_a"]
    assert frame_a["x"], "无 power_step 窗（场景执行异常）"
    assert all(size > 0 for size in frame_a["window_sizes"])  # 硬判据③b：各窗有样本
    assert curves["plot"]["missing"] == []
    assert curves["plot"]["partial"] is False  # 三帧齐备可绘（≥2 可绘点）


def test_sim_delivery_sitl_bridge_nonempty_mapping(delivered_run):
    """④ SITL 桥：demo_sitl_bridge 对该运行输出非空映射（PER-功率台阶表可
    提取+丢包/时延注入表非空——旧「sim 下无运行可过门」口径作废）。"""
    root, run_dir = delivered_run
    view = demo_sitl_bridge(os.path.basename(run_dir.rstrip(os.sep)), root)
    assert view["ok"] is True
    assert view["n_steps"] > 0  # 硬判据④a：台阶表非空
    assert view["injections"]  # 硬判据④b：注入参数映射非空


def test_sim_delivery_kpi_rows_host_monotonic_clock(delivered_run):
    """配套判据：kpi.csv 行 ts 为主机单调毫秒域（>1e6，非旧仿真钟 0/100/…）
    ——与 power_step 事件钟同域（开窗/对齐可相交的根因修复）。行序=写入序
    （采集段行在前、gb 判据窗重追补行在后，判据行 ts 早于采集行属预期——
    build_curve_frames 内部按 ts 排序开窗，不依赖文件行序）。"""
    _, run_dir = delivered_run
    with open(os.path.join(run_dir, "kpi.csv"), newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert rows, "kpi.csv 无数据行"
    ts_values = [float(row["timestamp_ms"]) for row in rows]
    assert all(ts > 1e6 for ts in ts_values)  # 主机单调域（运行时长毫秒级巨值）
    assert sorted(ts_values)  # 全体可排序（数值在位）且两段共存（判据+采集）
    assert min(ts_values) < max(ts_values)


# ---------- R88 交窗测试族（tap_tx_window_blocks 装配接线验收，2026-10-15 追加） ----------

#: 样式可分对照场景：仅改 style（bandlimited_noise 须显式给 bandwidth_hz——
#: load_scenario 带限类样式校验；20kHz=配方缺省带，铺带与单音集中两极对照）。
_SCENARIO_NOISE = {**_SCENARIO, "style": "bandlimited_noise", "bandwidth_hz": 20e3}

#: tone 配方缺省合成点数（switch_style 配方表 tone defaults n_samples=4096）——
#: start_tx([iq]) 单块发射，录音首个环回块长度即此。
_TONE_N_SAMPLES = 4096

#: 底噪判据阈（dB）：SimBackend 静默态底噪 -110dBm（样本均功率 ≈ -140dB 采样
#: 域），块均功率 > -80 即非纯底噪（R88 交窗判据口径）。
_NOT_NOISE_FLOOR_DB = -80.0

#: 窗内外功率分离阈（dB）：发射环回内容对底噪口径的最低可辨间隔。
_WINDOW_POWER_GAP_DB = 20.0

#: 窗尾噪声段长度（样本）：N3 验收断言的对照段（录音末段=发射窗外底噪区）。
_TAIL_NOISE_SEGMENT = 2048

#: 样式可分阈（dB）：tone 对 bandlimited_noise 的 FFT 峰均比差下限。
_STYLE_SEPARABILITY_DB = 6.0


@pytest.fixture(scope="module")
def noise_delivered_run(tmp_path_factory):
    """bandlimited_noise 对照运行（样式可分性判据素材，模块级复用——同
    delivered_run 执行管线，仅 style 不同）。"""
    root = tmp_path_factory.mktemp("sim_delivery_noise")
    result = run_scenario(dict(_SCENARIO_NOISE), out_root=str(root))
    assert result["status"] == "completed" and result["exit_code"] == 0
    return str(root), result["run_dir"]


def _events_of(run_dir):
    """events.jsonl 逐行读回（append_event 严格 JSON，行可信）。"""
    with open(os.path.join(run_dir, "events.jsonl"), encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _tx_window_bounds_ts_ms(run_dir):
    """发射窗界（ts_ms 域）：events.jsonl 首个 power_step ts → ladder_stop ts。

    事件 ts 为 append_event 权威盖戳（int 毫秒单调钟）；tap 块 ts 为拉取时刻
    float 毫秒（同域）——窗界即「发射起点→停发射完成」的监测覆盖窗。
    """
    events = _events_of(run_dir)
    steps = [e["ts"] for e in events if e.get("type") == "power_step"]
    stops = [e["ts"] for e in events if e.get("type") == "ladder_stop"]
    assert steps and stops, "power_step/ladder_stop 事件缺失（场景执行异常）"
    return steps[0], stops[0]


def _monitor_rows_of(run_dir):
    with open(os.path.join(run_dir, "monitor.csv"), newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _recording_samples(run_dir):
    """SigMF data → complex64 全量样本（cf32_le 小端直读，与 meta datatype 同口径）。"""
    rec_dir = os.path.join(run_dir, "recordings")
    metas = sorted(n for n in os.listdir(rec_dir) if n.endswith(".sigmf-meta"))
    assert metas, "recordings/ 无 .sigmf-meta（录制未落盘）"
    data_path = os.path.join(rec_dir, metas[0][: -len(".sigmf-meta")] + ".sigmf-data")
    samples = np.fromfile(data_path, dtype=np.complex64)
    assert samples.size > 0
    return samples


def _spectral_peak_to_mean_db(samples):
    """全录音 FFT 峰值集中度：10·log10(max|X|² / mean|X|²)（dB）。

    单音能量相干集中于一个 bin（峰均比高）；带限噪声能量铺满带宽内诸 bin
    （峰均比低）——两轮差值即样式可分判据。
    """
    spectrum = np.abs(np.fft.fft(samples)) ** 2
    return 10.0 * math.log10(float(spectrum.max()) / float(spectrum.mean()))


def test_sim_delivery_tx_window_rows_within_power_step_to_ladder_stop(delivered_run):
    """⑤a 交窗判据：monitor.csv 存在 ts 落 [首 power_step ts, ladder_stop ts]
    窗内的行——tap 装配后 dwell 分片拉取的监测块以**拉取时刻**盖戳（发射窗
    内），采集阶段前置消费写入 monitor.csv（旧口径「监测行全部落在发射窗外」
    作废——录音窗自此覆盖发射窗）。"""
    _, run_dir = delivered_run
    lo, hi = _tx_window_bounds_ts_ms(run_dir)
    rows = _monitor_rows_of(run_dir)
    in_window = [
        row for row in rows if lo <= float(row["timestamp_ms"]) <= hi
    ]
    assert in_window, (
        f"monitor.csv 无 ts 落发射窗内的行（窗=[{lo}, {hi}]，"
        f"{len(rows)} 行全体窗外——tap 装配/前置消费未生效）"
    )


def test_sim_delivery_tx_window_rows_carry_tx_loopback_not_noise_floor(delivered_run):
    """⑤b 交窗判据：窗内行/录音首块承载**发射环回内容**（非 synthetic:noise_floor
    量级）——① monitor.csv 窗内行 power_db 最大值 > -80（底噪 -110dBm 口径下
    非纯底噪）；② SigMF 录音首个数据块（前置消费序=发射窗块先行）块均功率
    dB > -80；③ 环回块 vs 底噪 20dB 分离：首块均功率 > 其后全部样本（窗内
    dwell 期底噪块集，-110dBm 级）均功率 + 20dB——若窗内全为底噪块则不可能
    拉开 20dB（归谬旁证）。注：本场景 dwell 期耗尽底噪块预算、采集期窗外无
    行，spec「窗外行对比」形式以录音内「环回块 vs 底噪块集」等效承载。"""
    _, run_dir = delivered_run
    lo, hi = _tx_window_bounds_ts_ms(run_dir)
    rows = _monitor_rows_of(run_dir)
    in_max = max(
        float(row["power_db"])
        for row in rows
        if lo <= float(row["timestamp_ms"]) <= hi
    )
    assert in_max > _NOT_NOISE_FLOOR_DB  # 窗内有非底噪量级内容（发射环回在窗）
    samples = _recording_samples(run_dir)
    first_block = samples[:_TONE_N_SAMPLES]  # 首块=发射窗环回块（tone 4096 点）
    assert first_block.size == _TONE_N_SAMPLES  # 录音不短于一个发射块
    rest = samples[_TONE_N_SAMPLES:]
    first_power_db = 10.0 * math.log10(float(np.mean(np.abs(first_block) ** 2)))
    rest_power_db = 10.0 * math.log10(float(np.mean(np.abs(rest) ** 2)))
    assert first_power_db > _NOT_NOISE_FLOOR_DB  # 首块非纯底噪=环回内容在录
    assert first_power_db > rest_power_db + _WINDOW_POWER_GAP_DB  # 环回 vs 底噪分离


def test_sim_delivery_style_separability_tone_vs_bandlimited_noise(
    delivered_run, noise_delivered_run
):
    """⑥ 样式可分性：同场景仅改 style 两轮实跑，SigMF data 全量 FFT 峰值集中度
    tone 显著高于 bandlimited_noise（差 >6dB）——发射窗内录音承载样式调制
    （单音相干集中 vs 带限噪声铺带），非均质底噪（两轮底噪块同源同量级，差值
    只能来自环回块样式差异）。"""
    tone_papr = _spectral_peak_to_mean_db(_recording_samples(delivered_run[1]))
    noise_papr = _spectral_peak_to_mean_db(_recording_samples(noise_delivered_run[1]))
    assert tone_papr - noise_papr > _STYLE_SEPARABILITY_DB, (
        f"tone 峰均比 {tone_papr:.1f}dB 未显著高于 bandlimited_noise "
        f"{noise_papr:.1f}dB（差 {tone_papr - noise_papr:.1f}dB ≤ 6dB）"
    )


# ---------- R91 识别器级验收（B47 批收尾，2026-10-15 追加） ----------
# 交付链闭环：record:true 场景 → SigMF 录音首块（发射环回块）→ predict_style
# 规则路识别 → label 与注入样式对照（六样式硬判 + composite 弱判 + pulse 防退化）。

from src.predict_style.predict_style import SEVEN_STYLE_LABELS  # noqa: E402
from src.predict_style.predict_style import predict_style  # noqa: E402

#: R91 六样式场景：style 各异，其余参数沿用既有对照场景口径（fs=1e6、
#: record:true、backend:sim、gb 缺省阶梯——同 _SCENARIO 仅改 style 与样式参数）。
#: 参数选取（识别器可分口径，make_spectrogram 谱取正频率半轴——fft 前
#: nfft//2+1 bin，负频成分不入谱）：
#: - tone：配方缺省（freq_offset 1e5=0.1fs，正半轴单峰 bin≈26，恒包络）；
#: - sweep：f0/f1 显式全正 50k→150k（配方缺省 -10k→10k 半程在负频不可见，
#:   单调上扫→sweep_range 大而 reversals<3）；
#: - chirp：center 150k±100k（50k–250k 全正带）、周期 1ms×4096 点≈4 周期锯齿
#:   （≥3 次 reversals 入 chirp 判据）；
#: - bandlimited_noise：200kHz 宽带（正半轴可见 0–100k，-3dB 份额≈0.2>0.06 且
#:   带内平坦），seed=7 钉死可复现；
#: - partial_band：bandwidth_hz=20e3 仅为场景装载层带限类必填键（生成器不消费，
#:   gen_partial_band 走配方缺省 victim_bw_hz=20e3×fraction 0.5=10k 占用带——
#:   顶层不携 victim_bw_hz 以避开 GB 干扰带宽≥链路带宽校验：占用带 bin 量化
#:   恒略小于标称，携必抛 ProtocolError）；零中心窄带噪声包络 Rayleigh 非恒幅
#:   → 落 partial_band 判据窗；
#: - pulse：100µs/1kHz（duty=0.1 周期门控）+0.1fs 载波。
_R91_SCENARIOS = {
    "tone": {**_SCENARIO, "style": "tone"},
    "sweep": {**_SCENARIO, "style": "sweep", "f0": 50e3, "f1": 150e3},
    "chirp": {
        **_SCENARIO,
        "style": "chirp",
        "center_hz": 150e3,
        "bandwidth_hz": 200e3,
        "period_s": 1e-3,
        "n_samples": 4096,
    },
    "bandlimited_noise": {
        **_SCENARIO,
        "style": "bandlimited_noise",
        "bandwidth_hz": 200e3,
        "n_samples": 8192,
        "seed": 7,
    },
    "partial_band": {
        **_SCENARIO,
        "style": "partial_band",
        "bandwidth_hz": 20e3,
        "seed": 7,
    },
    "pulse": {
        **_SCENARIO,
        "style": "pulse",
        "pulse_width_s": 1e-4,
        "repeat_hz": 1e3,
        "n_samples": 8192,
        "carrier_hz": 0.1e6,
    },
}

#: 各样式发射环回块样本数（switch_style 配方 n_samples；sweep 由 duration_s
#: ×fs=0.005×1e6 推得）——SigMF 录音首块切片口径（先例同 _TONE_N_SAMPLES：
#: start_tx([iq]) 单块发射，录音首个环回块长度即合成点数，其后为静默态底噪块，
#: 切片将底噪隔离在识别输入外）。
_R91_TX_N = {
    "tone": 4096,
    "sweep": 5000,
    "chirp": 4096,
    "bandlimited_noise": 8192,
    "partial_band": 8192,
    "pulse": 8192,
}

#: R91 composite 对照场景：tone+partial_band 两显式分量（等长 4096 供
#: compose_jamming 叠加；partial_band 分量带宽落在 tone 峰（合成级频偏双重
#: 身份净频位 200kHz）之外）。分量内 victim_bw_hz 不入顶层——GB 带宽校验仅看
#: 场景顶层键（缺省跳过）。
_R91_COMPOSITE_SCENARIO = {
    **_SCENARIO,
    "style": "composite",
    "components": [
        {"style": "tone", "fs": 1.0e6, "freq_offset_hz": 100e3, "n_samples": 4096},
        {
            "style": "partial_band",
            "fs": 1.0e6,
            "bandwidth_hz": 60e3,
            "victim_bw_hz": 300e3,
            "fraction": 0.2,
            "center_offset_hz": 100e3,
            "n_samples": 4096,
            "seed": 22,
            "rms_amplitude": 0.3,
        },
    ],
}

#: composite 发射环回块样本数（分量等长 4096，叠加后同长）。
_R91_COMPOSITE_TX_N = 4096


@pytest.fixture(scope="module")
def r91_style_runs(tmp_path_factory):
    """R91 六样式场景各真跑一轮 record:true（模块级缓存先例同 delivered_run），
    返回 {style: run_dir}。"""
    root = tmp_path_factory.mktemp("sim_delivery_r91_styles")
    runs = {}
    for style, scenario in _R91_SCENARIOS.items():
        result = run_scenario(dict(scenario), out_root=str(root))
        assert result["status"] == "completed" and result["exit_code"] == 0, (
            style,
            result.get("summary"),
        )
        runs[style] = result["run_dir"]
    return runs


@pytest.fixture(scope="module")
def r91_composite_run(tmp_path_factory):
    """R91 composite（tone+partial_band 两分量）对照运行（模块级缓存同上）。"""
    root = tmp_path_factory.mktemp("sim_delivery_r91_composite")
    result = run_scenario(dict(_R91_COMPOSITE_SCENARIO), out_root=str(root))
    assert result["status"] == "completed" and result["exit_code"] == 0
    return result["run_dir"]


def _tx_loopback_samples(run_dir, n_tx):
    """SigMF 录音首块（发射环回块）样本：全量读回后切前 n_tx 个（切片口径见
    _R91_TX_N 注记——首块=发射样式 IQ，其后为 -110dBm 级静默态底噪块）。"""
    samples = _recording_samples(run_dir)
    assert samples.size >= n_tx, (run_dir, samples.size, n_tx)
    return samples[:n_tx]


def test_sim_delivery_style_recognition_six_styles(r91_style_runs):
    """R91 硬判：六样式场景（tone/sweep/chirp/bandlimited_noise/partial_band/
    pulse）各跑一轮 record:true → 各自 SigMF 录音首块（发射环回块）样本 →
    predict_style 规则路（裸 cnn_dummy 模型，七类标签锚）→ label 与注入样式
    六类全对——sim 交付链（场景合成→发射→环回录制→识别器）样式级闭环验收。"""
    model = {"kind": "cnn_dummy", "labels": list(SEVEN_STYLE_LABELS)}
    for style, run_dir in r91_style_runs.items():
        result = predict_style(
            _tx_loopback_samples(run_dir, _R91_TX_N[style]), model=model
        )
        assert result["status"] == "ok", (style, result)
        assert result["recognized"] is True, (style, result)
        assert result["label"] == style, (
            f"注入 {style} 识别为 {result['label']!r}（conf={result['confidence']:.3f}）"
        )
    # 回归防退化（并入本用例）：pulse 轮 confidence>0.5 且 label='pulse'——
    # 真脉冲场景照常识出（脉内 on 段 100 样本<nfft 不入段表，走门控路兜底=
    # 全段规则一判定；两层门控/短脉冲不因 R91 门控感知改造漏检或误判连续载波）。
    pulse = predict_style(
        _tx_loopback_samples(r91_style_runs["pulse"], _R91_TX_N["pulse"]),
        model=model,
    )
    assert pulse["label"] == "pulse"
    assert pulse["confidence"] > 0.5
    assert pulse["features"]["gated"] is True  # 门控如实披露
    assert pulse["features"]["on_segments"] == 0  # 脉内碎片<nfft 不入段表（兜底路）


def test_sim_delivery_composite_weak_check(r91_composite_run):
    """R91 弱判：composite 场景（tone+partial_band 两分量）跑一轮 → 识别 label
    断言与分量相容——label∈七类 且 label=='composite' 或 label==任一分量样式名
    （tone/partial_band 皆可接受）：混合波形规则路本无 composite 专项判据（宽带
    非平坦兜底），被劫持到与两分量都矛盾的单一类（如 sweep/chirp/pulse/
    bandlimited_noise）才算失败。"""
    model = {"kind": "cnn_dummy", "labels": list(SEVEN_STYLE_LABELS)}
    result = predict_style(
        _tx_loopback_samples(r91_composite_run, _R91_COMPOSITE_TX_N), model=model
    )
    assert result["status"] == "ok"
    assert result["label"] in SEVEN_STYLE_LABELS  # 弱判①：标签域合法
    assert result["label"] in {"composite", "tone", "partial_band"}, (  # 弱判②：分量相容
        f"composite 混合识别为 {result['label']!r}——与两分量（tone/partial_band）"
        f"都矛盾的单一类"
    )


# ---------- N3 走查环 2 修复验收（标注窗对齐发射窗，2026-10-20 追加） ----------


def _recording_meta(run_dir):
    """SigMF meta JSON（与 _recording_samples 同一 stem 成对）。"""
    rec_dir = os.path.join(run_dir, "recordings")
    metas = sorted(n for n in os.listdir(rec_dir) if n.endswith(".sigmf-meta"))
    assert metas, "recordings/ 无 .sigmf-meta（录制未落盘）"
    with open(os.path.join(rec_dir, metas[0]), encoding="utf-8") as fh:
        return json.load(fh)


def _median_power_db(samples):
    """样本段中位功率（dB）——对单个强音块鲁棒（均值会被单峰拉偏，中位反映主体）。"""
    power = np.abs(samples) ** 2
    return 10.0 * math.log10(float(np.median(power)) + 1e-300)


def test_sim_delivery_annotation_windows_align_with_tx_signal(delivered_run):
    """N3 验收②（行为级，真数据不 mock）：.sigmf-meta 标注窗与 .sigmf-data 实际
    功率对齐——R88 布局（发射窗块在文件头+窗后噪声块在尾）下至少一个标注窗内
    中位功率显著高于窗尾噪声段（>20dB）。

    修复前缺陷：标注按窗口首末 ts 线性映射到全文件，被推到窗后噪声区（实测
    标注窗内中位 -141dB=纯噪声、真信号在样本 [0,10000) 无标注覆盖）。
    """
    _, run_dir = delivered_run
    meta = _recording_meta(run_dir)
    samples = _recording_samples(run_dir)
    num_samples = meta["global"]["core:num_samples"]
    assert samples.size == num_samples  # meta/data 同源（成对完整性）

    tail = samples[-_TAIL_NOISE_SEGMENT:]  # 窗尾噪声段（发射窗外底噪）
    tail_db = _median_power_db(tail)
    annotated = [a for a in meta["annotations"] if a.get("core:sample_count", 0) > 0]
    assert annotated, "无正计数标注窗（N3 修复后窗内档应有 span）"

    best_db = max(
        _median_power_db(
            samples[a["core:sample_start"] : a["core:sample_start"] + a["core:sample_count"]]
        )
        for a in annotated
    )
    assert best_db > tail_db + _WINDOW_POWER_GAP_DB, (
        f"最强标注窗中位功率 {best_db:.1f}dB 未高出窗尾噪声 {tail_db:.1f}dB "
        f"超过 {_WINDOW_POWER_GAP_DB}dB（标注窗仍与发射信号错位——N3 修复未生效）"
    )


def test_sim_delivery_annotation_spans_confined_to_tx_region(delivered_run):
    """N3 验收补充：文件头发射信号区（tone 环回首块 [0,4096)）被正计数标注窗
    大面积覆盖——修复前该区域无标注覆盖（首档 no_overlap count=0，标注被线性
    推到中后段噪声区，实测覆盖率 ≈12%）。

    sim 真值约束：tone 源单块 4096 点在首个 dwell 被消费，其后窗内块为底噪
    ——故只断言「信号区被覆盖」（修复后 100%），不断言每个正计数窗皆为信号
    （窗内底噪块上的档窗中位=底噪量级是 sim 环回真值，非缺陷）。
    """
    _, run_dir = delivered_run
    meta = _recording_meta(run_dir)
    samples = _recording_samples(run_dir)
    tone_end = min(_TONE_N_SAMPLES, meta["global"]["core:num_samples"])
    covered = np.zeros(tone_end, dtype=bool)
    for annotation in meta["annotations"]:
        if annotation.get("core:sample_count", 0) <= 0:
            continue
        start = annotation["core:sample_start"]
        end = start + annotation["core:sample_count"]
        assert 0 <= start <= end <= meta["global"]["core:num_samples"]  # 域内基本盘
        covered[max(0, start) : min(end, tone_end)] = True
    coverage = float(np.count_nonzero(covered)) / tone_end
    assert coverage > 0.9, (
        f"发射信号区 [0,{tone_end}) 标注覆盖率仅 {coverage:.0%}（>90% 为达标线）"
        f"——信号区无标注覆盖即 N3 缺陷未修复（修复前实测 ≈12%）"
    )


def test_sim_delivery_result_json_tx_stats_null_key_present(delivered_run):
    """R135（B75）：sim 轮 result.json 顶层 tx_stats=null 且键恒在——
    attach_tx_stats 收尾接线的行为级证据（sim 无 last_tx_stats→null；
    真机轮=b210 四键 dict 原样，由 tests/attach_tx_stats 单元族+真机降级判据承载）。"""
    _report_root, run_dir = delivered_run
    with open(os.path.join(run_dir, "result.json"), encoding="utf-8") as handle:
        payload = json.load(handle)
    assert "tx_stats" in payload
    assert payload["tx_stats"] is None


def test_r135_failed_run_tx_stats_persisted_on_stream_failure(tmp_path, monkeypatch):
    """R135（B75 对抗 C1 修复）：TX 流写熔断轮（execute 异常上抛）result.json 仍
    落 tx_stats=partial 四键——异常路径"已发部分统计"端到端可达（此前 attach 仅
    在收尾段、异常轮整段被跳过，键连 null 都没有）。假流恒欠载 4 块熔断：
    n_samples=16384/4096=4 块，partial={samples_sent:0, blocks:4, underruns:4}。"""
    from types import SimpleNamespace

    from src.open_b210_backend.open_b210_backend import B210Backend
    from src.run_demo import run_demo as rd

    class ZeroSendStream:
        def start(self):
            return None

        def end(self):
            return None

        def stop(self):
            return None

        def send(self, chunk):
            return {"sent": 0}  # 恒欠载 → 第 4 块 4>3 熔断

    backend = B210Backend(
        device=SimpleNamespace(set_tx_gain=lambda db: db),
        tx_stream=ZeroSendStream(),
        rx_stream=None,
        freq_hz=2.45e9,
        sample_rate=1e6,
        tx_gain_db=50.0,
        clock_ref="software",
        transport_name="fake-transport",
        configure_report={"fake": True},
    )

    def fake_autodetect(explicit=None, params=None):
        return backend, {"backend": "b210", "decision": "explicit", "explicit": explicit}

    monkeypatch.setattr(rd, "autodetect_backend", fake_autodetect)
    # distance 场景（b210 tap 分支不拉 rx——gb 采集线程会踩假 rx_stream=None 的坑）
    scenario = {
        "style": "tone",
        "fs": 1.0e6,
        "freq_hz": 2.45e9,
        "power_dbm": -15.0,
        "n_samples": 20000,  # 5 块×4096——第 4 块欠载 4>3 熔断（tone 配方 n_samples 可覆盖）
        "scenario_type": "distance",
        "distances": [1],
        "model_params": {"d0_m": 1, "l0_db": 30, "n": 2},
        "dwell_s": 0.01,
        "baseline_samples": 2,
        "bands": [[2400.0, 2483.5]],
        "shielded_box": True,
        "dut_scope": "self_built",
    }
    out = tmp_path / "c1_probe"
    out.mkdir()
    result = rd.run_scenario(scenario, out_root=str(out))  # 无头入口吞异常转 failed
    assert result["status"] == "failed"  # BackendError 经 _execute_stage 透传后成 failed 轮
    with open(os.path.join(result["run_dir"], "result.json"), encoding="utf-8") as handle:
        payload = json.load(handle)
    assert payload["status"] == "failed"
    assert payload["tx_stats"] == {
        "samples_sent": 0,
        "blocks": 4,
        "underruns": 4,
        "invalid_zeroed": 0,
    }
