"""仪表页"链路质量"卡片静态区块+实测链路数据聚合——重写规约详见 fn_docs/responsibility.md 域三十六功能块。

〔新增·演进轮⑫ 2026-11-15（R159）：档位-PER 关联呈现的页面层——R70
calibration_area 先例三件套（静态区块模块+serve_console instruments.html
追加挂载+mount_console_extensions 端点注册）；实测 PER 时间线+按
power_step 档位分段曲线；无实测数据如实空态不冒充。〕

产出口径（R159，纯静态资产，原生 fetch 自足，不依赖页面 Vue 实例）：

- 卡片区块：run_id 输入 → GET ``/api/link_quality?run_id=…`` → 实测 PER
  时间线（散点/折线，SVG 原生绘制）+ 按 power_step 档位分段的档位-PER
  聚合表（events 的 power_step 事件对齐聚合）；
- 档位-PER 双呈现（B90 处置②a，对抗 A1 收口：文档写曲线——实现不再是
  只有表）：档位卡内 SVG 档位-PER 曲线（横轴=档位序/step、纵轴=per_mean
  折线+逐点数值标注）与聚合表并存——信息等价双呈现，数据同源端点
  by_step 既有聚合零变，曲线绘制沿时间线 SVG 既有基建同款 innerHTML
  零外链口径；
- 空态如实：无实测数据（kpi.csv 无真串口源样本/文件缺失/run 不存在）
  → 固定文案「该运行无实测链路数据」上屏，不冒充、不报错；
- 零外链：仅同源相对路径 fetch（/api/link_quality），无任何 http(s)
  外部资源引用（R56 断网全可用口径）。

``collect_link_quality`` 为 /api/link_quality 端点的服务逻辑（请求期延迟
import 消费，R70 先例沿）：读 run 目录 kpi.csv 真串口源样本（link 列非
sim 判别，source 列=sim 的旧形状行剔除——不冒充）+events.jsonl power_step
档位 → 聚合 JSON；任何数据面缺失收敛为空态结构（200 不 500）。
"""
from __future__ import annotations

import csv
import json
import math
import os

__all__ = [
    "LINK_QUALITY_CARD_CLASS",
    "build_link_quality_area",
    "collect_link_quality",
]

#: 卡片元素 class（页区协作锚点；模板内字面引用与此常量同值——R70
#: CALIBRATION_CARD_CLASS 先例形态）。
LINK_QUALITY_CARD_CLASS = "link-quality-card"

#: 空态固定文案（端点 note 与模板上屏共用同一口径，不冒充）。
EMPTY_NOTE = "该运行无实测链路数据"


def _opt_float(value: object) -> "float | None":
    """CSV/JSON 单元格 → float；空/非法/非有限 → None（不虚构数值）。"""
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _read_real_serial_samples(kpi_path: str) -> "list[dict]":
    """kpi.csv → 真串口源样本行（link 列非 sim 判别；source 列=sim 的旧形状
    行同样剔除——与 build_report._is_real_serial_row 同口径，不冒充）。

    样本形状 {'ts': float, 'per': float|None, 'link': str, 'retries': int|None}；
    ts/per/retries 不可解析 → None 如实（行保留 link 供来源展示）。
    """
    samples: list[dict] = []
    try:
        with open(kpi_path, newline="", encoding="utf-8") as handle:
            for record in csv.DictReader(handle):
                link = (record.get("link") or "").strip()
                source = (record.get("source") or "").strip()
                if not link or link.lower() == "sim":
                    continue  # sim 源样本剔除（真串口判别=link 列非 sim）
                if source and source.lower() == "sim":
                    continue  # 旧形状行（link 非 sim 名而 source=sim）按 source 归 sim
                retries = _opt_float(record.get("retries"))
                samples.append(
                    {
                        "ts": _opt_float(record.get("timestamp_ms")),
                        "per": _opt_float(record.get("per")),
                        "link": link,
                        "retries": (
                            int(retries)
                            if retries is not None and retries.is_integer()
                            else retries
                        ),
                    }
                )
    except OSError:
        return []
    return samples


def _read_power_steps(events_path: str) -> "list[dict]":
    """events.jsonl → power_step 档位序列（按 ts 升序）。

    档位形状 {'ts': float, 'target_db': float|None, 'step': int|None}
    （step 优先取事件自带档序号——run_power_ladder 记录口径；缺失回退
    升序位次）。坏行/非 dict 跳过（不虚构）。
    """
    steps: list[dict] = []
    try:
        with open(events_path, encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(event, dict) or event.get("type") != "power_step":
                    continue
                ts = _opt_float(event.get("ts"))
                if ts is None:
                    continue
                step = event.get("step")
                if isinstance(step, bool) or not isinstance(step, int):
                    step = None
                steps.append(
                    {
                        "ts": ts,
                        "target_db": _opt_float(event.get("target_db")),
                        "step": step,
                    }
                )
    except OSError:
        return []
    steps.sort(key=lambda item: item["ts"])
    for ordinal, item in enumerate(steps):
        if item["step"] is None:
            item["step"] = ordinal
    return steps


def _window_label(
    ts: float, bounds: "list[tuple[object, float, float]]"
) -> "tuple[bool, int | None]":
    """样本 ts → (是否命中, 档位窗**索引**)（[start, end) 半开窗）。

    B90 补审 I3：回窗索引而非标签——标签（step 值）在事件形状异常时撞值
    （step 重复/序数回退撞显式 step），按标签聚合会把两个窗的样本混合、再
    渲染出两行同均值的幻影重复行；按窗索引聚合=每窗各自如实分列。
    命中与"未命中"由 bool 承载（索引 0 是合法命中）。
    """
    for index, (_step_label, start, end) in enumerate(bounds):
        if start <= ts < end:
            return True, index
    return False, None


def _aggregate_by_step(
    samples: "list[dict]", steps: "list[dict]"
) -> "list[dict]":
    """样本按 power_step 档位窗 [ts_i, ts_{i+1}) 对齐聚合（末档延伸 +inf）。

    首档前样本归 step=None 基线窗（如实呈现不丢弃）；无档位事件且含实测
    样本时聚合为单条 step=None 窗。n=窗内参与 PER 均值的样本数（per 缺失
    样本不计入均值与 n——两口径一致，不虚构）；ts 缺失样本不参与对位。
    B90 补审 I3：聚合按**窗身份**（bounds 索引）而非 step 标签——标签撞值
    （step 重复事件）时各窗如实分列（各自行 target_db/均值/n），不混合。
    """
    if steps:
        bounds: "list[tuple[object, float, float]]" = [
            (
                item["step"],
                item["ts"],
                steps[index + 1]["ts"] if index + 1 < len(steps) else math.inf,
            )
            for index, item in enumerate(steps)
        ]
        step_items: "list[dict | None]" = list(steps)
        if any(
            sample["ts"] is not None and sample["ts"] < steps[0]["ts"]
            for sample in samples
        ):
            bounds.insert(0, (None, -math.inf, steps[0]["ts"]))
            step_items.insert(0, None)
    else:
        bounds = [(None, -math.inf, math.inf)]
        step_items = [None]

    per_by_window: "dict[int, list[float]]" = {}
    for sample in samples:
        ts = sample["ts"]
        per = sample["per"]
        if ts is None or per is None:
            continue
        matched, window = _window_label(ts, bounds)
        if not matched:
            continue
        per_by_window.setdefault(window, []).append(per)

    aggregated: list[dict] = []
    for index, (label, _start, _end) in enumerate(bounds):
        per_values = per_by_window.get(index)
        if not per_values:
            continue
        item = step_items[index] or {}
        aggregated.append(
            {
                "step": label,
                "target_db": item.get("target_db"),
                "per_mean": sum(per_values) / len(per_values),
                "n": len(per_values),
            }
        )
    return aggregated


def collect_link_quality(run_dir: str) -> dict:
    """实测链路数据聚合（/api/link_quality 服务逻辑，只读不写）。

    Args:
        run_dir: 运行目录（kpi.csv 真串口源样本+events.jsonl power_step 档位
            读回源；不存在/文件缺失 → 空态结构，不抛）。

    Returns:
        ``{'run_id': 目录名, 'samples': [{'ts','per','link','retries'}, ...]
        （真串口源样本，kpi 行序）, 'steps': [{'ts','target_db','step'}, ...]
        （power_step 档位升序）, 'by_step': [{'step','target_db','per_mean',
        'n'}, ...]（档位窗对齐聚合，见 _aggregate_by_step）, 'note': 口径
        注记}``——无实测数据 → samples/by_step 空 + note=:data:`EMPTY_NOTE`
        固定文案（不冒充）；任何数据面缺失收敛为空态，不虚构不抛出。
    """
    run_dir = os.fspath(run_dir)
    run_id = os.path.basename(os.path.normpath(run_dir))
    samples: list[dict] = []
    steps: list[dict] = []
    if os.path.isdir(run_dir):
        samples = _read_real_serial_samples(os.path.join(run_dir, "kpi.csv"))
        steps = _read_power_steps(os.path.join(run_dir, "events.jsonl"))

    by_step: list[dict] = []
    note = EMPTY_NOTE
    if samples:
        by_step = _aggregate_by_step(samples, steps)
        links = "、".join(sorted({sample["link"] for sample in samples}))
        if steps:
            note = (
                f"实测样本 {len(samples)} 条（link={links}），"
                f"power_step 档位 {len(steps)} 档对齐"
            )
        else:
            note = f"实测样本 {len(samples)} 条（link={links}）；无 power_step 档位事件（未做档位对齐）"
    return {
        "run_id": run_id,
        "samples": samples,
        "steps": steps,
        "by_step": by_step,
        "note": note,
    }


def build_link_quality_area() -> str:
    """仪表页链路质量卡片 HTML 区块（静态模板）。

    输入: 无 / 输出: str（含 section 锚点+内联 style/script 的区块模板，
    原生 fetch /api/link_quality——不依赖页面 Vue 实例）/ 错误: 无（纯模板）。
    """
    return _BLOCK_TEMPLATE


#: 区块模板（纯静态，无令牌注入——数据运行期 fetch；r 前缀保 JS 原样）。
_BLOCK_TEMPLATE = r"""<section id="link-quality-area" aria-label="链路质量（实测 PER 时间线与档位-PER 曲线）">
<style>
#link-quality-area { margin: 16px 0; padding: 12px; border: 1px solid #d7dee9; border-radius: 8px; }
#link-quality-area h2 { font-size: 15px; color: #2c5aa0; margin-top: 0; }
#link-quality-area .lqa-status { color: #6b7486; font-size: 13px; margin: 6px 0; word-break: break-all; }
#link-quality-area .lqa-error { color: #c0392b; font-size: 13px; margin: 6px 0; word-break: break-all; }
#link-quality-area input[type="text"] { padding: 3px 8px; border: 1px solid #a9b6c9; border-radius: 4px; width: 180px; }
#link-quality-area button { margin-left: 6px; padding: 3px 12px; border: 1px solid #2c5aa0; border-radius: 4px; background: #f2f6fb; color: #2c5aa0; cursor: pointer; }
#link-quality-area .link-quality-card { border: 1px solid #e3e9f2; border-radius: 6px; padding: 8px 10px; background: #fff; font-size: 13px; margin-top: 10px; }
#link-quality-area .link-quality-card h3 { margin: 0 0 6px; font-size: 13px; color: #2c5aa0; }
#link-quality-area table { border-collapse: collapse; margin: 4px 0; }
#link-quality-area th, #link-quality-area td { border: 1px solid #e3e9f2; padding: 2px 8px; font-size: 12px; }
#link-quality-area svg.lqa-timeline { width: 100%; height: 120px; background: #f6f8fb; border: 1px solid #e3e9f2; border-radius: 4px; }
#link-quality-area svg.lqa-step-curve { width: 100%; height: 120px; background: #f6f8fb; border: 1px solid #e3e9f2; border-radius: 4px; margin-bottom: 4px; }
#link-quality-area svg.lqa-step-curve text { font-size: 9px; }
</style>
<h2>链路质量（实测 PER 时间线 / 档位-PER）</h2>
<p class="lqa-status" id="lqa-status">输入运行标识（run_id）查看该运行的实测链路数据（GET /api/link_quality，只读）。</p>
<p>
  <input type="text" id="lqa-run-id" placeholder="运行标识 run_id" aria-label="运行标识">
  <button type="button" id="lqa-load-btn">查询</button>
</p>
<div id="lqa-body">
  <div class="link-quality-card" id="lqa-timeline-card" hidden>
    <h3>实测 PER 时间线（真串口源样本，散点/折线）</h3>
    <svg class="lqa-timeline" id="lqa-timeline-svg" viewBox="0 0 600 120" preserveAspectRatio="none"></svg>
  </div>
  <div class="link-quality-card" id="lqa-step-card" hidden>
    <h3>档位-PER 曲线/表（按 power_step 档位窗对齐聚合）</h3>
    <svg class="lqa-step-curve" id="lqa-step-svg" viewBox="0 0 600 120" preserveAspectRatio="none"></svg>
    <table id="lqa-step-table"></table>
  </div>
</div>
<script>
(function () {
  var statusLine = document.getElementById('lqa-status');
  var runInput = document.getElementById('lqa-run-id');
  var loadBtn = document.getElementById('lqa-load-btn');
  var timelineCard = document.getElementById('lqa-timeline-card');
  var timelineSvg = document.getElementById('lqa-timeline-svg');
  var stepCard = document.getElementById('lqa-step-card');
  var stepSvg = document.getElementById('lqa-step-svg');
  var stepTable = document.getElementById('lqa-step-table');
  if (!statusLine || !loadBtn) { return; }
  var say = function (text, isError) {
    statusLine.textContent = text;
    statusLine.className = isError ? 'lqa-error' : 'lqa-status';
  };
  var fmt = function (value) {
    return (typeof value === 'number' && isFinite(value)) ? String(value) : '—';
  };
  var esc = function (text) {
    return String(text).replace(/[<>&"']/g, function (ch) {
      return { '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;', "'": '&#39;' }[ch];
    });
  };
  var drawTimeline = function (samples) {
    var pts = samples.filter(function (s) { return typeof s.ts === 'number' && typeof s.per === 'number'; });
    if (!timelineSvg) { return; }
    timelineSvg.textContent = '';
    if (!pts.length) { return; }
    var xs = pts.map(function (p) { return p.ts; });
    var minX = Math.min.apply(null, xs), maxX = Math.max.apply(null, xs);
    var spanX = (maxX - minX) || 1;
    var W = 600, H = 120, PAD = 6;
    var toX = function (t) { return PAD + ((t - minX) / spanX) * (W - 2 * PAD); };
    var toY = function (per) { return H - PAD - per * (H - 2 * PAD); };
    pts.sort(function (a, b) { return a.ts - b.ts; });
    var markup = '<polyline fill="none" stroke="#2c5aa0" stroke-width="1.5" points="' +
      pts.map(function (p) { return toX(p.ts).toFixed(1) + ',' + toY(p.per).toFixed(1); }).join(' ') + '" />';
    pts.forEach(function (p) {
      markup += '<circle cx="' + toX(p.ts).toFixed(1) + '" cy="' + toY(p.per).toFixed(1) +
        '" r="3" fill="#1e7a35"><title>ts=' + esc(p.ts) + ' per=' + esc(p.per) + ' link=' + esc(p.link) + '</title></circle>';
    });
    timelineSvg.innerHTML = markup;  // SVG 元素 innerHTML 同源解析（零外链、无命名空间字面量）
  };
  var drawStepCurve = function (byStep) {
    // 档位-PER 曲线（B90 处置②a）：横轴=档位序（by_step 行序）、纵轴=per_mean
    // 折线+逐点标注（per_mean 数值+step 档签+title 悬停明细）；与下方案位表
    // 信息等价双呈现——数据同源端点 by_step 既有聚合（零变），空 by_step 不画。
    if (!stepSvg) { return; }
    stepSvg.textContent = '';
    var pts = byStep.filter(function (r) {
      return r && typeof r.per_mean === 'number' && isFinite(r.per_mean);
    });
    if (!pts.length) { return; }
    var W = 600, H = 120, PAD = 14, BASE = H - 16;
    var spanX = (pts.length - 1) || 1;
    var toX = function (i) { return pts.length === 1 ? W / 2 : PAD + (i / spanX) * (W - 2 * PAD); };
    var toY = function (per) { return BASE - per * (BASE - PAD); };
    var markup = '';
    if (pts.length > 1) {
      markup += '<polyline fill="none" stroke="#2c5aa0" stroke-width="1.5" points="' +
        pts.map(function (p, i) { return toX(i).toFixed(1) + ',' + toY(p.per_mean).toFixed(1); }).join(' ') + '" />';
    }
    pts.forEach(function (p, i) {
      var x = toX(i), y = toY(p.per_mean);
      markup += '<circle cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="3" fill="#1e7a35"><title>step=' +
        esc(p.step) + ' per_mean=' + esc(p.per_mean) + ' n=' + esc(p.n) + ' target_db=' + esc(p.target_db) + '</title></circle>';
      markup += '<text x="' + x.toFixed(1) + '" y="' + (y - 5).toFixed(1) + '" text-anchor="middle" fill="#1e7a35">' +
        esc(p.per_mean) + '</text>';
      markup += '<text x="' + x.toFixed(1) + '" y="' + (BASE + 10) + '" text-anchor="middle" fill="#6b7486">step=' +
        esc(p.step) + '</text>';
    });
    stepSvg.innerHTML = markup;  // 与时间线同款 innerHTML 同源解析（零外链）
  };
  var renderStepTable = function (byStep) {
    if (!stepTable) { return; }
    stepTable.textContent = '';
    var head = document.createElement('tr');
    ['档位 step', 'target_db (dBm)', '实测 PER 均值', '样本量 n'].forEach(function (name) {
      var th = document.createElement('th'); th.textContent = name; head.appendChild(th);
    });
    stepTable.appendChild(head);
    byStep.forEach(function (row) {
      var tr = document.createElement('tr');
      [String(row.step), fmt(row.target_db), fmt(row.per_mean), String(row.n)].forEach(function (cell) {
        var td = document.createElement('td'); td.textContent = cell; tr.appendChild(td);
      });
      stepTable.appendChild(tr);
    });
  };
  var load = function () {
    var runId = runInput && runInput.value ? String(runInput.value).trim() : '';
    if (!runId) { say('请输入运行标识（run_id）再查询。', true); return; }
    say('链路数据查询中……（GET /api/link_quality?run_id=' + runId + '，只读）');
    fetch('/api/link_quality?run_id=' + encodeURIComponent(runId)).then(function (resp) {
      if (!resp.ok) { throw new Error('HTTP ' + resp.status + ' ' + resp.statusText); }
      return resp.json();
    }).then(function (data) {
      var samples = data.samples || [];
      if (timelineCard) { timelineCard.hidden = false; }
      if (stepCard) { stepCard.hidden = false; }
      drawTimeline(samples);
      renderStepTable(data.by_step || []);
      drawStepCurve(data.by_step || []);  // 档位-PER 曲线与表并存（同源 by_step 数据）
      if (!samples.length) {
        say('该运行无实测链路数据');
        return;
      }
      say('实测链路数据已载入：' + (data.note || ''));
    }).catch(function (err) { say('链路数据查询失败: ' + err.message, true); });
  };
  loadBtn.addEventListener('click', load);
  if (runInput) { runInput.addEventListener('keydown', function (ev) { if (ev.key === 'Enter') { load(); } }); }
})();
</script>
</section>
"""
