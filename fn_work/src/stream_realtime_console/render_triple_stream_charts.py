"""三路 Canvas 图区：KPI 曲线/频谱瀑布/事件时间线三图布局与 /ws 帧消费渲染资产（断线横幅+自动重连续画）——重写规约与签名意图详见 fn_docs/responsibility.md。

产出口径（R58 render_triple_stream_charts：纯静态区块资产 HTML+内联 JS，
原生 JS+Canvas 2D，零外部依赖零 Vue 依赖，区块 id=triple-stream-charts）：
- 三 canvas：chart-kpi（KPI 折线，滚动窗口最近 N 点）、chart-spectrum（频谱
  瀑布，每帧一行、最新行在顶旧行向下滚动、功率 dB→色带映射）、chart-events
  （事件时间线，竖线+标签追加；急停帧红标）；
- /ws 连接沿用 index 运行页 connectWS 同源构造（location.protocol https→
  wss 否则 ws，拼 '//' + location.host + '/ws'）；断线→区块顶"已断线，重连中"
  横幅（hidden 出现/消失）+2s 自动重连，缓冲留在内存、重连成功后续画；
- 未知帧类型（含缺 type/坏 JSON）→区块角 skipped 计数，不中断流；
- window.__TSCHARTS_STATS__={kpi,spectrum,events,skipped} 每类帧消费计数
  （R58 接线申报的最小 window 计数器——e2e 断言钩子，不影响渲染行为）；
- 帧协议（push_realtime_kpi 帧为通用 dict：仅定义 emergency_stop 控制帧/
  emergency_stopped 通知帧并给全部广播帧盖 sent_ms 发送戳，无三路分类字段
  ——三路 type 分类为本区块约定，登记在 JS 顶部注释，stream_realtime_console
  接线时按此协议推帧）：
    KPI 帧     {'type': 'kpi',      'ts_ms': number, 'metrics': {名: number, ...}}
    频谱帧     {'type': 'spectrum', 'ts_ms': number, 'powers_db': [number, ...]}
    事件帧     {'type': 'event',    'ts_ms': number, 'label': str}
    急停通知帧 {'type': 'emergency_stopped', ...}（push_realtime_kpi 既有控制帧族）
    其余 type → 跳过计数；ts_ms 缺省回退 sent_ms，再缺省回退 Date.now()。
"""
import html
import json

__all__ = ["CHARTS_SECTION_ID", "render_triple_stream_charts"]

#: 区块根 id（serve_console 装配期注入 index 运行页，stream_realtime_console 挂图区）。
CHARTS_SECTION_ID = "triple-stream-charts"

#: 缺省配置（config=None 时逐项采用；键集即合法键集——未知键属非法形状）。
_DEFAULT_CONFIG = {
    "kpi_title": "KPI 曲线（实时）",
    "spectrum_title": "频谱瀑布（实时）",
    "events_title": "事件时间线（实时）",
    "kpi_buffer": 600,  # KPI 折线滚动窗口：最近 N 点
    "spectrum_rows": 128,  # 瀑布保留行数（超出丢最旧行）
    "events_buffer": 40,  # 时间线保留标记数
    "kpi_height": 220,  # 三画布高度（px，固定宽 920）
    "spectrum_height": 260,
    "events_height": 140,
}

_TITLE_KEYS = ("kpi_title", "spectrum_title", "events_title")
_BUFFER_KEYS = ("kpi_buffer", "spectrum_rows", "events_buffer")
_HEIGHT_KEYS = ("kpi_height", "spectrum_height", "events_height")

# 区块模板（str.replace 令牌注入——不用 format：JS 花括号与 format 语法冲突；
# r 前缀：JS 字符串里的 '\n' 须原样落在产出资产中，不得被 Python 转义）。
_BLOCK_TEMPLATE = r"""<section id="triple-stream-charts" aria-label="实时三路曲线">
<style>
#triple-stream-charts {
  max-width: 1320px;
  margin: 0 auto 16px;
  padding: 16px 20px;
  background: #ffffff;
  border: 1px solid #dce4f0;
  border-radius: 10px;
  box-shadow: 0 2px 8px rgba(15, 42, 74, 0.04);
  position: relative;
}
#triple-stream-charts h2 { font-size: 15px; color: #0f2a4a; margin: 0 0 10px; }
#triple-stream-charts h3 { font-size: 13px; color: #0f2a4a; margin: 0 0 6px; }
#triple-stream-charts .tscharts-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
#triple-stream-charts .tscharts-full { grid-column: 1 / -1; }
@media (max-width: 960px) {
  #triple-stream-charts .tscharts-grid { grid-template-columns: 1fr; }
}
#triple-stream-charts canvas { display: block; width: 100%; background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 8px; }
#tscharts-banner { box-sizing: border-box; width: 100%; margin: 0 0 10px; padding: 8px 12px; border: 1px solid #fecaca; background: #fef2f2; color: #b91c1c; font-size: 13px; font-weight: bold; border-radius: 6px; text-align: center; }
#tscharts-banner[hidden] { display: none; }
#tscharts-skipped { position: absolute; top: 16px; right: 20px; font-size: 12px; color: #64748b; background: #f1f5f9; padding: 2px 8px; border-radius: 999px; }
#tscharts-run-tag { display: inline-block; margin: 0 0 8px; font-size: 12px; color: #0f766e; background: #f0fdfa; border: 1px solid #ccfbf1; padding: 2px 9px; border-radius: 999px; }
#tscharts-run-tag[hidden] { display: none; }
.tscharts-spec-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 6px; padding: 5px 8px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; font-size: 11.5px; color: #475569; }
.tscharts-spec-bar input[type="range"] { flex: 1 1 120px; accent-color: #2563eb; cursor: pointer; }
.tscharts-spec-bar select, .tscharts-spec-bar button { font-size: 11px; padding: 2px 7px; border-radius: 4px; border: 1px solid #cbd5e1; background: #ffffff; color: #1e293b; cursor: pointer; }
.tscharts-spec-bar button.active { background: #eff6ff; border-color: #3b82f6; color: #1d4ed8; font-weight: 600; }
</style>
<h2>实时三路曲线（KPI / 频谱瀑布 / 事件时间线）</h2>
<span id="tscharts-run-tag" hidden></span>
<div id="tscharts-banner" role="alert" hidden>已断线，重连中</div>
<span id="tscharts-skipped">未跳过未知帧</span>
<div class="tscharts-grid">
  <div>
    <h3>__KPI_TITLE__</h3>
    <canvas id="chart-kpi" width="920" height="__KPI_HEIGHT__" aria-label="KPI 曲线"></canvas>
  </div>
  <div>
    <h3>__SPECTRUM_TITLE__</h3>
    <canvas id="chart-spectrum" width="920" height="__SPECTRUM_HEIGHT__" aria-label="频谱瀑布"></canvas>
    <div id="spec-controls" class="tscharts-spec-bar">
      <label for="spec-scroll">时窗滑动</label>
      <input id="spec-scroll" type="range" min="0" max="0" value="0" aria-label="瀑布图时间滑动">
      <span id="spec-range-text">0 帧</span>
      <select id="spec-win-size" aria-label="瀑布图显示行数">
        <option value="64">64 帧</option>
        <option value="128" selected>128 帧</option>
        <option value="256">256 帧</option>
        <option value="0">全部</option>
      </select>
      <button id="spec-follow-btn" type="button" class="active">跟随最新</button>
    </div>
  </div>
  <div class="tscharts-full">
    <h3>__EVENTS_TITLE__</h3>
    <canvas id="chart-events" width="920" height="__EVENTS_HEIGHT__" aria-label="事件时间线"></canvas>
  </div>
</div>

<script>
// 帧协议：{（经 push_realtime_kpi→/ws hub 广播的帧均带 sent_ms 毫秒发送戳）
//   KPI 帧     {'type':'kpi',      'ts_ms':number, 'metrics':{'<指标名>':number,...}}  → chart-kpi 折线（滚动窗口最近 N 点）
//   频谱帧     {'type':'spectrum', 'ts_ms':number, 'powers_db':[number,...]}           → chart-spectrum 瀑布（每帧一行，最新在顶向下滚动，功率→色带）
//   事件帧     {'type':'event',    'ts_ms':number, 'label':str}                        → chart-events 时间线（竖线+标签追加）
//   急停通知帧 {'type':'emergency_stopped',...}（push_realtime_kpi 既有控制帧族）      → 时间线急停红标
//   其余 type（含缺 type/坏 JSON）→ 跳过计数 skipped+1（区块角 #tscharts-skipped）；
//   ts_ms 缺省回退 sent_ms，再缺省回退 Date.now()。 }
window.__TSCHARTS_CONFIG__ = __CONFIG_JSON__;
(function () {
  'use strict';
  var section = document.getElementById('triple-stream-charts');
  if (!section || section.dataset.booted) { return; }
  section.dataset.booted = '1';
  var editorEl = document.getElementById('scenario-editor');
  if (editorEl && editorEl.parentNode === section.parentNode) {
    section.parentNode.insertBefore(section, editorEl);  // 实时曲线置于工作台与编辑器之间，便于答辩同屏查看
  }
  var CFG = window.__TSCHARTS_CONFIG__ || { kpi_buffer: 600, spectrum_rows: 128, events_buffer: 40 };
  window.__TSCHARTS_CONFIG__ = null;  // 一次性配置：消费后置空防篡改（重复注入走缺省兜底）
  var STATS = window.__TSCHARTS_STATS__ = { kpi: 0, spectrum: 0, events: 0, skipped: 0 };  // 每类帧计数（e2e 断言钩子）
  var banner = document.getElementById('tscharts-banner');
  var skippedBox = document.getElementById('tscharts-skipped');
  var runTag = document.getElementById('tscharts-run-tag');
  var kpiCanvas = document.getElementById('chart-kpi');
  var specCanvas = document.getElementById('chart-spectrum');
  var evCanvas = document.getElementById('chart-events');
  var specScroll = document.getElementById('spec-scroll');
  var specRangeTxt = document.getElementById('spec-range-text');
  var specWinSel = document.getElementById('spec-win-size');
  var specFollowBtn = document.getElementById('spec-follow-btn');

  var kpiBuf = [];   // KPI 滚动窗口（按 ts 升序去重，最近 kpi_buffer 点）
  var rows = [];     // 瀑布全量历史（{ts, bins, meanDb, peakDb}，rows[0] 最新，最多 specHistoryCap 行）
  var events = [];   // 时间线标记（按 ts 升序去重，最近 events_buffer 个）
  var stepEventsCache = [];  // 功率阶梯/失效/停测完整留档，防止超过 events_buffer=40 淘汰早期档位
  var skipped = 0;
  var specMin = null;  // 瀑布平滑功率下界（抗突发尖峰引起全局突变）
  var specMax = null;  // 瀑布平滑功率上界
  var specViewSize = CFG.spectrum_rows || 128;  // 0 表示显示全部已收帧
  var specOffset = 0;  // 0 = 锁定最新顶部帧；>0 = 向下回看历史偏移
  var specFollow = true;
  var specHistoryCap = Math.max((CFG.spectrum_rows || 128) * 8, 1024);
  if (specWinSel) {
    var hasPreset = Array.prototype.some.call(specWinSel.options, function (opt) {
      return Number(opt.value) === specViewSize;
    });
    if (hasPreset) { specWinSel.value = String(specViewSize); }
  }
  var showingRestored = false;
  var liveArrived = false;
  var seenRestored = {};
  var PALETTE = ['#2c5aa0', '#c0392b', '#1e7a35', '#8e5aa0', '#b8860b', '#0f7f8b'];

  function pushLimited(arr, item, limit) {
    arr.push(item);
    while (arr.length > limit) { arr.shift(); }
  }

  function upsertTimed(arr, item, limit, dupFn) {
    var ts = Number(item.ts);
    for (var i = arr.length - 1; i >= 0; i--) {
      if (dupFn(arr[i], item)) {
        arr[i] = item;
        return;
      }
    }
    arr.push(item);
    if (isFinite(ts)) {
      arr.sort(function (a, b) { return (Number(a.ts) || 0) - (Number(b.ts) || 0); });
    }
    while (arr.length > limit) { arr.shift(); }
  }

  function makeSpecRow(ts, powers) {
    var bins = powers.map(Number);
    var sum = 0, cnt = 0, peak = -Infinity;
    for (var i = 0; i < bins.length; i++) {
      var v = bins[i];
      if (!isFinite(v)) { continue; }
      sum += v;
      cnt += 1;
      if (v > peak) { peak = v; }
    }
    return {
      ts: isFinite(ts) ? ts : Date.now(),
      bins: bins,
      meanDb: cnt ? (sum / cnt) : -100,
      peakDb: isFinite(peak) ? peak : -100
    };
  }

  function sameKpiMetrics(a, b) {
    if (!a || !b) { return false; }
    if (Math.abs((Number(a.ts) || 0) - (Number(b.ts) || 0)) >= 1e-6) { return false; }
    var ma = a.metrics || {}, mb = b.metrics || {};
    var ka = Object.keys(ma), kb = Object.keys(mb);
    if (ka.length !== kb.length) { return false; }
    for (var i = 0; i < ka.length; i++) {
      var k = ka[i];
      if (ma[k] !== mb[k]) { return false; }
    }
    return true;
  }

  function upsertSpecRow(rowObj) {
    var ts = Number(rowObj.ts);
    for (var i = 0; i < rows.length; i++) {
      if (
        Math.abs((Number(rows[i].ts) || 0) - ts) < 1e-6
        && Math.abs((Number(rows[i].meanDb) || 0) - (Number(rowObj.meanDb) || 0)) < 1e-6
        && (rows[i].bins || []).length === (rowObj.bins || []).length
      ) {
        rows[i] = rowObj;
        return;
      }
    }
    var prevTopTs = rows.length ? Number(rows[0].ts) : -Infinity;
    rows.push(rowObj);
    rows.sort(function (a, b) { return (Number(b.ts) || 0) - (Number(a.ts) || 0); });  // rows[0] 最新在顶
    if (!specFollow && specOffset > 0 && ts > prevTopTs) {
      specOffset += 1;  // 回看历史时顶部新增新帧，保持当前所看历史位置不跳动
    }
    while (rows.length > specHistoryCap) { rows.pop(); }
  }

  function resolveFailureTriggerTs(stepIdx, reportTs) {
    // 失效上报常在协议收尾才落事件。空心触发点应对齐同一档 power_step 的时刻。
    // 不能取下一档时间戳：档位菱形就画在各档 power_step 上，取下一档会把
    // 「触发失效#N」画到「档位#N+1」正上方。
    if (stepIdx === null || stepIdx === undefined || !isFinite(reportTs)) { return null; }
    var powerSteps = [];
    var srcEvents = stepEventsCache.length ? stepEventsCache : events;
    srcEvents.forEach(function (ev) {
      var m = String(ev.label || '').match(/^power_step\s+step=(\d+)/);
      if (m) { powerSteps.push({ step: Number(m[1]), ts: Number(ev.ts) }); }
    });
    powerSteps.sort(function (a, b) { return a.ts - b.ts; });
    var startTs = null;
    for (var i = 0; i < powerSteps.length; i++) {
      if (powerSteps[i].step === stepIdx) { startTs = powerSteps[i].ts; break; }
    }
    if (startTs === null || !isFinite(startTs)) { return null; }
    if (startTs < reportTs - 200) { return startTs; }
    return reportTs;
  }

  function recordStepEventIfRelevant(ev) {
    var s = String(ev && ev.label || '');
    if (
      s.indexOf('power_step') === 0
      || s.indexOf('failure_level') === 0
      || s.indexOf('ladder_stop') === 0
      || s.indexOf('急停') >= 0
    ) {
      upsertTimed(stepEventsCache, ev, 240,
        function (a, b) { return Math.abs((Number(a.ts) || 0) - (Number(b.ts) || 0)) < 1 && a.label === b.label; });
    }
  }

  function computeTimeDomain() {
    var allTs = [];
    kpiBuf.forEach(function (p) { if (isFinite(p.ts)) { allTs.push(p.ts); } });
    rows.forEach(function (r) { if (isFinite(r.ts)) { allTs.push(r.ts); } });
    events.forEach(function (e) { if (isFinite(e.ts)) { allTs.push(e.ts); } });
    if (!allTs.length) { return { t0: 0, t1: 1, med: 0 }; }
    var sorted = allTs.slice().sort(function (a, b) { return a - b; });
    var med = sorted[Math.floor(sorted.length / 2)];
    var inliers = allTs.filter(function (v) { return Math.abs(v - med) < 3.6e7; });
    var t0 = inliers.length ? Math.min.apply(null, inliers) : sorted[0];
    var t1 = inliers.length ? Math.max.apply(null, inliers) : sorted[sorted.length - 1];
    return { t0: t0, t1: t1, med: med };
  }

  function extractStepEvents() {
    var out = [];
    var srcEvents = stepEventsCache.length ? stepEventsCache : events;
    srcEvents.forEach(function (ev) {
      var s = String(ev.label || '');
      var m;
      if (s.indexOf('power_step') === 0) {
        var lvl = '';
        if ((m = s.match(/target_db=([^\s]+)/))) { lvl = m[1] + 'dBm'; }
        else if ((m = s.match(/step=(\d+)/))) { lvl = '#' + m[1]; }
        out.push({ ts: ev.ts, tag: lvl || '阶梯', fail: false });
      } else if (s.indexOf('ladder_stop') === 0) {
        out.push({ ts: ev.ts, tag: '停发射', fail: false, stop: true });
      } else if (s.indexOf('failure_level') === 0) {
        var fStep = (m = s.match(/step=(\d+)/)) ? Number(m[1]) : null;
        var trigTs = resolveFailureTriggerTs(fStep, Number(ev.ts));
        var useTs = (trigTs !== null && trigTs < ev.ts - 200) ? trigTs : ev.ts;
        out.push({ ts: useTs, tag: fStep !== null ? ('触发失效#' + fStep) : '失效', fail: true });
      } else if (s.indexOf('急停') >= 0) {
        out.push({ ts: ev.ts, tag: '急停', fail: true });
      }
    });
    return out;
  }

  function syncCanvas(canvas) {
    if (!canvas.dataset.baseHeight) {
      canvas.dataset.baseHeight = String(parseInt(canvas.getAttribute('height'), 10) || 200);
    }
    var targetCssH = parseInt(canvas.dataset.baseHeight, 10) || 200;
    if (canvas.style.height !== targetCssH + 'px') {
      canvas.style.height = targetCssH + 'px';
    }
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    var cssW = canvas.clientWidth || 920;
    var cssH = canvas.clientHeight || targetCssH;
    var bw = Math.max(120, Math.round(cssW * dpr));
    var bh = Math.max(60, Math.round(cssH * dpr));
    if (canvas.width !== bw || canvas.height !== bh) {
      canvas.width = bw;
      canvas.height = bh;
    }
    var ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx: ctx, W: cssW, H: cssH };
  }

  function idleText(canvas, text) {
    var s = syncCanvas(canvas);
    var ctx = s.ctx, W = s.W, H = s.H;
    ctx.clearRect(0, 0, W, H);
    ctx.fillStyle = '#64748b';
    ctx.font = '12.5px sans-serif';
    ctx.fillText(text, 14, Math.max(18, H / 2 + 4));
  }

  function fmtNum(v) {
    return Math.abs(v) >= 100 ? v.toFixed(0) : v.toFixed(2);
  }

  // ---- 图一：KPI 折线（PER 独立左轴 0–100%，次指标 retries/rssi 独立右轴，零挤压） ----
  function drawKpi() {
    var s = syncCanvas(kpiCanvas);
    var ctx = s.ctx, W = s.W, H = s.H;
    ctx.clearRect(0, 0, W, H);
    if (!kpiBuf.length) { idleText(kpiCanvas, '等待 KPI 帧…'); return; }
    var names = [];
    kpiBuf.forEach(function (p) {
      Object.keys(p.metrics).forEach(function (k) {
        if (names.indexOf(k) < 0) { names.push(k); }
      });
    });
    var ratioNames = names.filter(function (n) { return n === 'per' || n === 'judge_per'; });
    var otherNames = names.filter(function (n) { return n !== 'per' && n !== 'judge_per'; });
    if (!ratioNames.length) {
      ratioNames = otherNames;
      otherNames = [];
    }
    var isPctPrimary = ratioNames.some(function (n) { return n === 'per' || n === 'judge_per'; });
    var lo = 0, hi = 1;
    if (!isPctPrimary) {
      lo = Infinity; hi = -Infinity;
      kpiBuf.forEach(function (p) {
        ratioNames.forEach(function (n) {
          var v = Number(p.metrics[n]);
          if (isFinite(v)) { if (v < lo) { lo = v; } if (v > hi) { hi = v; } }
        });
      });
      if (!isFinite(lo) || !isFinite(hi)) { idleText(kpiCanvas, 'KPI 帧无有效数值…'); return; }
      if (hi === lo) { hi = lo + 1; }
    }
    var secLo = Infinity, secHi = -Infinity;
    otherNames.forEach(function (n) {
      kpiBuf.forEach(function (p) {
        var v = Number(p.metrics[n]);
        if (isFinite(v)) { if (v < secLo) { secLo = v; } if (v > secHi) { secHi = v; } }
      });
    });
    var hasSec = otherNames.length > 0 && isFinite(secLo) && isFinite(secHi);
    if (hasSec && secHi === secLo) { secHi = secLo + 1; }

    var padL = 44, padR = hasSec ? 44 : 16, padT = 30, padB = 22;
    var plotW = Math.max(40, W - padL - padR), plotH = Math.max(30, H - padT - padB);
    ctx.strokeStyle = '#e2e8f0';
    ctx.lineWidth = 1;
    ctx.fillStyle = '#475569';
    ctx.font = '10.5px sans-serif';
    [0, 0.25, 0.5, 0.75, 1].forEach(function (f) {
      var y = Math.round(padT + plotH * f) + 0.5;
      ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(W - padR, y); ctx.stroke();
      var lv = hi - (hi - lo) * f;
      var ltxt = isPctPrimary ? Math.round(lv * 100) + '%' : fmtNum(lv);
      ctx.fillText(ltxt, padL - ctx.measureText(ltxt).width - 6, y + 3);
      if (hasSec) {
        var rv = secHi - (secHi - secLo) * f;
        ctx.fillStyle = '#94a3b8';
        ctx.fillText(fmtNum(rv), W - padR + 5, y + 3);
        ctx.fillStyle = '#475569';
      }
    });
    if (isPctPrimary) {
      var y10 = Math.round(padT + plotH * 0.9) + 0.5;
      ctx.save();
      ctx.setLineDash([4, 3]);
      ctx.strokeStyle = '#d97706';
      ctx.beginPath(); ctx.moveTo(padL, y10); ctx.lineTo(W - padR, y10); ctx.stroke();
      ctx.restore();
    }

    var dom = computeTimeDomain();
    var t0 = dom.t0, t1 = dom.t1, med = dom.med;
    var hasTimeAxis = (t1 > t0) && kpiBuf.some(function (p) { return isFinite(p.ts); });

    // 阶梯竖线标注：让功率步进与 KPI 跃迁直接对齐
    var stepMarks = extractStepEvents();
    stepMarks.forEach(function (sm) {
      if (!hasTimeAxis || Math.abs(sm.ts - med) >= 3.6e7) { return; }
      var sx = padL + ((sm.ts - t0) / (t1 - t0)) * plotW;
      if (sx < padL || sx > padL + plotW) { return; }
      ctx.save();
      ctx.setLineDash([2, 3]);
      ctx.strokeStyle = sm.fail ? 'rgba(220, 38, 38, 0.55)' : 'rgba(37, 99, 235, 0.25)';
      ctx.beginPath(); ctx.moveTo(sx, padT); ctx.lineTo(sx, padT + plotH); ctx.stroke();
      ctx.restore();
      if (sm.tag) {
        ctx.font = '9px sans-serif';
        var tagW = ctx.measureText(sm.tag).width;
        var tx = Math.min(sx + 2, padL + plotW - tagW - 4);
        var ty = sm.fail ? (padT + 22) : (padT + 10);
        if (sm.fail) {
          ctx.fillStyle = 'rgba(254, 242, 242, 0.92)';
          ctx.fillRect(tx - 2, ty - 9, tagW + 4, 11);
          ctx.fillStyle = '#dc2626';
        } else {
          ctx.fillStyle = '#64748b';
        }
        ctx.fillText(sm.tag, tx, ty);
      }
    });

    function plotLine(name, cLo, cHi, color, dashed) {
      ctx.save();
      ctx.strokeStyle = color;
      ctx.lineWidth = dashed ? 1.4 : 2.1;
      if (dashed) { ctx.setLineDash([4, 3]); }
      ctx.beginPath();
      var drawn = false;
      var pts = [];
      kpiBuf.forEach(function (p, i) {
        var v = Number(p.metrics[name]);
        if (!isFinite(v)) { return; }
        var x;
        if (hasTimeAxis && isFinite(p.ts) && Math.abs(p.ts - med) < 3.6e7) {
          x = padL + ((p.ts - t0) / (t1 - t0)) * plotW;
        } else {
          x = padL + (kpiBuf.length === 1 ? plotW / 2 : (i / (kpiBuf.length - 1)) * plotW);
        }
        var norm = Math.max(0, Math.min(1, (v - cLo) / (cHi - cLo)));
        var y = padT + plotH - norm * plotH;
        pts.push([x, y]);
        if (!drawn) { ctx.moveTo(x, y); drawn = true; } else { ctx.lineTo(x, y); }
      });
      ctx.stroke();
      ctx.restore();
      if (!dashed && pts.length <= 60) {
        ctx.fillStyle = color;
        pts.forEach(function (pt) {
          ctx.beginPath(); ctx.arc(pt[0], pt[1], 2.5, 0, Math.PI * 2); ctx.fill();
        });
      }
    }

    var primaryColors = ['#2563eb', '#059669', '#dc2626'];
    var secColors = ['#64748b', '#8b5cf6', '#d97706'];
    var legendItems = [];
    ratioNames.forEach(function (name, idx) {
      var col = primaryColors[idx % primaryColors.length];
      plotLine(name, lo, hi, col, false);
      legendItems.push({ name: name, col: col, pct: isPctPrimary });
    });
    if (hasSec) {
      otherNames.forEach(function (name, idx) {
        var col = secColors[idx % secColors.length];
        plotLine(name, secLo, secHi, col, true);
        legendItems.push({ name: name, col: col, pct: false });
      });
    }

    // 顶部图例（带色块与最新读数，永不压轴）
    ctx.font = '11px sans-serif';
    var lx = padL;
    var lastFrame = kpiBuf[kpiBuf.length - 1];
    legendItems.forEach(function (item) {
      var val = lastFrame && lastFrame.metrics ? Number(lastFrame.metrics[item.name]) : NaN;
      var valStr = isFinite(val) ? (item.pct ? ' ' + (val * 100).toFixed(1) + '%' : ' ' + fmtNum(val)) : '';
      var label = item.name + valStr;
      var wNeeded = 14 + ctx.measureText(label).width + 14;
      if (lx + wNeeded > W - 8) { return; }
      ctx.fillStyle = item.col;
      ctx.fillRect(lx, 8, 8, 8);
      ctx.fillStyle = '#1e293b';
      ctx.fillText(label, lx + 12, 16);
      lx += wNeeded;
    });

    // 底部时间跨度刻度（与事件轴同源 t0..t1 对齐）
    var kSpanS = t1 > t0 ? ((t1 - t0) / 1000).toFixed(1) + 's' : '0.0s';
    ctx.fillStyle = '#64748b';
    ctx.font = '10px sans-serif';
    ctx.fillText('0.0s', padL, H - 6);
    var endTxt = '+' + kSpanS + '（' + kpiBuf.length + ' 帧）';
    ctx.fillText(endTxt, W - padR - ctx.measureText(endTxt).width, H - 6);
  }

  // ---- 图二：频谱瀑布（离屏像素缓冲 + 峰值降采样 + 固定行槽位，零撕裂高频渲染） ----
  var COLOR_STOPS = [
    [0.0, 11, 28, 58], [0.25, 20, 80, 142], [0.5, 30, 158, 138],
    [0.75, 224, 195, 65], [1.0, 226, 84, 59]
  ];
  function powerRgb(t) {
    var x = Math.max(0, Math.min(1, t));
    for (var i = 1; i < COLOR_STOPS.length; i++) {
      if (x <= COLOR_STOPS[i][0]) {
        var a = COLOR_STOPS[i - 1], b = COLOR_STOPS[i];
        var f = (x - a[0]) / (b[0] - a[0] || 1);
        return [
          Math.round(a[1] + (b[1] - a[1]) * f),
          Math.round(a[2] + (b[2] - a[2]) * f),
          Math.round(a[3] + (b[3] - a[3]) * f)
        ];
      }
    }
    return [226, 84, 59];
  }
  function powerColor(t) {
    var rgb = powerRgb(t);
    return 'rgb(' + rgb[0] + ',' + rgb[1] + ',' + rgb[2] + ')';
  }
  var specOff = document.createElement('canvas');
  var specOffCtx = specOff.getContext('2d');
  function updateSpecControls(visLen) {
    var total = rows.length;
    var win = specViewSize > 0 ? Math.min(total, specViewSize) : total;
    var maxOff = Math.max(0, total - win);
    if (specFollow) { specOffset = 0; }
    if (specOffset > maxOff) { specOffset = maxOff; }
    if (specOffset < 0) { specOffset = 0; }
    if (specScroll) {
      specScroll.max = String(maxOff);
      specScroll.value = String(specOffset);
      specScroll.disabled = maxOff <= 0;
    }
    if (specRangeTxt) {
      if (!total) {
        specRangeTxt.textContent = '0 帧';
      } else {
        var s0 = specOffset + 1;
        var s1 = specOffset + Math.max(1, visLen || win);
        specRangeTxt.textContent = '第 ' + s0 + '–' + Math.min(total, s1) + ' / ' + total + ' 帧';
      }
    }
    if (specFollowBtn) {
      if (specFollow && specOffset === 0) {
        specFollowBtn.classList.add('active');
        specFollowBtn.textContent = '跟随最新';
      } else {
        specFollowBtn.classList.remove('active');
        specFollowBtn.textContent = '回最新顶部';
      }
    }
  }

  function drawSpectrum() {
    var s = syncCanvas(specCanvas);
    var ctx = s.ctx, W = s.W, H = s.H;
    ctx.clearRect(0, 0, W, H);
    if (!rows.length) {
      updateSpecControls(0);
      idleText(specCanvas, '等待频谱帧…');
      return;
    }
    var winSize = specViewSize > 0 ? Math.min(rows.length, specViewSize) : rows.length;
    var maxOff = Math.max(0, rows.length - winSize);
    if (specFollow) { specOffset = 0; }
    if (specOffset > maxOff) { specOffset = maxOff; }
    var visRows = rows.slice(specOffset, specOffset + winSize);
    updateSpecControls(visRows.length);

    var sampleVals = [];
    var maxBins = 0;
    // 用全量历史 rows 统计色域基准（滑块滑动/切换 64..全部 时颜色保持恒定不跳变）
    rows.forEach(function (rowObj) {
      var rbins = rowObj.bins || [];
      if (rbins.length > maxBins) { maxBins = rbins.length; }
      var stride = Math.max(1, Math.floor(rbins.length / 48));
      for (var i = 0; i < rbins.length; i += stride) {
        var n = Number(rbins[i]);
        if (isFinite(n)) { sampleVals.push(n); }
      }
    });
    if (!sampleVals.length || maxBins <= 0) { idleText(specCanvas, '频谱帧无有效功率…'); return; }
    sampleVals.sort(function (a, b) { return a - b; });
    var qLo = sampleVals[Math.floor(sampleVals.length * 0.08)];
    var qHi = sampleVals[Math.min(sampleVals.length - 1, Math.floor(sampleVals.length * 0.995))];
    if (!(qHi - qLo >= 20)) { qLo = qHi - 20; }
    // 平滑色标包络（突发脉冲升慢降，不让单个尖峰导致全部历史行瞬时变暗突变）
    if (specMin === null || specMax === null || !isFinite(specMin) || !isFinite(specMax)) {
      specMin = qLo;
      specMax = qHi;
    } else {
      specMin = specMin + (qLo - specMin) * 0.10;
      var alphaHi = qHi > specMax ? 0.35 : 0.04;
      specMax = specMax + (qHi - specMax) * alphaHi;
      if (specMax - specMin < 20) { specMin = specMax - 20; }
    }
    var dMin = specMin;
    var dMax = specMax;

    var profW = 24;
    var padL = 56, padR = 82 + profW, padT = 22, padB = 20;
    var plotW = Math.max(40, Math.round(W - padL - padR));
    var plotH = Math.max(40, Math.round(H - padT - padB));
    ctx.fillStyle = '#0b1c3a';
    ctx.fillRect(padL, padT, plotW, plotH);

    // 仅以当前窗口有效行数作离屏高度并铺满整个 plotH，同时支持滑动条/滚轮查看全量历史
    var drawRows = visRows.length;
    var imgW = Math.min(Math.max(maxBins, 1), 512);
    var imgH = Math.max(drawRows, 1);
    if (specOff.width !== imgW || specOff.height !== imgH) {
      specOff.width = imgW;
      specOff.height = imgH;
    }
    var imgData = specOffCtx.createImageData(imgW, imgH);
    var pxBuf = imgData.data;
    for (var p = 0; p < pxBuf.length; p += 4) {
      pxBuf[p] = 11; pxBuf[p + 1] = 28; pxBuf[p + 2] = 58; pxBuf[p + 3] = 255;
    }
    var invSpan = 1 / Math.max(1e-6, dMax - dMin);
    for (var r = 0; r < drawRows; r++) {
      var rbins = visRows[r].bins || [];
      var bins = rbins.length;
      if (!bins) { continue; }
      var rowOff = r * imgW * 4;
      for (var px = 0; px < imgW; px++) {
        var b0 = Math.floor(px * bins / imgW);
        var b1 = Math.max(b0 + 1, Math.floor((px + 1) * bins / imgW));
        var peak = -Infinity;
        for (var b = b0; b < b1; b++) {
          var v = Number(rbins[b]);
          if (isFinite(v) && v > peak) { peak = v; }
        }
        if (!isFinite(peak)) { continue; }
        var rgb = powerRgb((peak - dMin) * invSpan);
        var idx = rowOff + px * 4;
        pxBuf[idx] = rgb[0];
        pxBuf[idx + 1] = rgb[1];
        pxBuf[idx + 2] = rgb[2];
        pxBuf[idx + 3] = 255;
      }
    }
    specOffCtx.putImageData(imgData, 0, 0);
    ctx.save();
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(specOff, 0, 0, imgW, imgH, padL, padT, plotW, plotH);
    ctx.restore();

    // 纵轴时间刻度 + 按实际帧时间戳逐行插值对齐功率阶梯标定线（消除不同采样密度下的偏移跳变）
    var dom = computeTimeDomain();
    var specNewest = Number(visRows[0].ts);
    var specOldest = Number(visRows[drawRows - 1].ts);
    ctx.fillStyle = '#64748b';
    ctx.font = '10px sans-serif';
    if (isFinite(specNewest) && isFinite(specOldest)) {
      var topRel = Math.max(0, (specNewest - dom.t0) / 1000).toFixed(1) + 's';
      var botRel = Math.max(0, (specOldest - dom.t0) / 1000).toFixed(1) + 's';
      ctx.fillText('+' + topRel, 6, padT + 10);
      ctx.fillText('+' + botRel, 6, padT + plotH - 2);
    }
    function rowFracForTs(ts) {
      if (!drawRows || !isFinite(ts) || !isFinite(specNewest) || !isFinite(specOldest)) { return null; }
      if (ts > specNewest || ts < specOldest) { return null; }
      if (drawRows === 1) { return 0.5; }
      for (var ri = 1; ri < drawRows; ri++) {
        var tHi = Number(visRows[ri - 1].ts);
        var tLo = Number(visRows[ri].ts);
        if (ts >= tLo) {
          var seg = tHi > tLo ? (tHi - ts) / (tHi - tLo) : 0.0;
          var exactIdx = (ri - 1) + Math.max(0, Math.min(1, seg));
          return (exactIdx + 0.5) / drawRows;
        }
      }
      return (drawRows - 0.5) / drawRows;
    }
    var rowSpan = specNewest > specOldest ? (specNewest - specOldest) : 0;
    if (rowSpan > 0) {
      var stepMarks = extractStepEvents();
      var placedBoxes = [];
      stepMarks.forEach(function (sm) {
        var frac = rowFracForTs(sm.ts);
        if (frac === null) { return; }
        var sy = Math.round(padT + frac * plotH) + 0.5;
        ctx.save();
        ctx.setLineDash(sm.stop ? [6, 3] : [4, 3]);
        ctx.strokeStyle = sm.fail
          ? 'rgba(248, 113, 113, 0.92)'
          : (sm.stop ? 'rgba(251, 191, 36, 0.85)' : 'rgba(255, 255, 255, 0.58)');
        ctx.beginPath(); ctx.moveTo(padL, sy); ctx.lineTo(padL + plotW, sy); ctx.stroke();
        ctx.restore();
        if (sm.tag) {
          var ty = Math.min(Math.max(padT + 14, sy + 3), padT + plotH - 4);
          ctx.font = '600 9.5px sans-serif';
          var tagW = ctx.measureText(sm.tag).width + 6;
          var isStep = /^#\d+$/.test(sm.tag);
          var tx0 = sm.fail ? (padL + 68) : (padL + 3);
          var tx = tx0;
          var overlaps = function (x, y, w) {
            return placedBoxes.some(function (b) {
              return Math.abs(b.y - y) < 12 && !(x + w < b.x || x > b.x + b.w);
            });
          };
          // 档号（#0…#N）不得因纵向过近被丢弃：第 0→1 档间隔约 5s，
          // 像素距会小于 13，旧逻辑只留先到的 #0，#1 整枚消失。
          if (overlaps(tx, ty, tagW) && isStep) {
            var shift = tagW + 4;
            var guard = 0;
            while (overlaps(tx, ty, tagW) && guard < 4) {
              tx += shift;
              guard += 1;
            }
          }
          if (overlaps(tx, ty, tagW) && !sm.fail && !sm.stop && !isStep) { return; }
          placedBoxes.push({ x: tx, y: ty, w: tagW });
          ctx.fillStyle = sm.fail
            ? 'rgba(185, 28, 28, 0.88)'
            : (sm.stop ? 'rgba(180, 83, 9, 0.88)' : 'rgba(15, 23, 42, 0.78)');
          ctx.fillRect(tx, ty - 10, tagW, 13);
          ctx.fillStyle = sm.fail ? '#fecaca' : (sm.stop ? '#fef3c7' : '#93c5fd');
          ctx.fillText(sm.tag, tx + 3, ty);
        }
      });
    }

    // 右侧逐行均值功率阶梯轮廓条（直观呈现 -10 -> 0 dBm 功率抬升）
    var profX = padL + plotW + 4;
    ctx.fillStyle = '#f1f5f9';
    ctx.fillRect(profX, padT, profW - 4, plotH);
    var pLo = Infinity, pHi = -Infinity;
    for (var r = 0; r < drawRows; r++) {
      var m = visRows[r].meanDb;
      if (isFinite(m)) { if (m < pLo) { pLo = m; } if (m > pHi) { pHi = m; } }
    }
    if (isFinite(pLo) && isFinite(pHi)) {
      if (pHi - pLo < 6) { pLo = pHi - 6; }
      var rowH = plotH / drawRows;
      for (var r = 0; r < drawRows; r++) {
        var fracP = Math.max(0, Math.min(1, (visRows[r].meanDb - pLo) / (pHi - pLo)));
        var bw = Math.max(2, fracP * (profW - 6));
        ctx.fillStyle = powerColor(0.2 + 0.8 * fracP);
        ctx.fillRect(profX + 1, padT + r * rowH, bw, Math.max(1, rowH));
      }
    }

    // 顶部摘要栏与右侧功率色条（图内文字永不覆盖瀑布像素）
    var spanNote = (rowSpan > 0 ? ('｜窗 ' + (rowSpan / 1000).toFixed(1) + 's') : '');
    var headPos = specOffset === 0 ? '顶 = 最新帧' : ('历史视图 +' + specOffset);
    ctx.fillStyle = '#0f2a4a';
    ctx.font = '11px sans-serif';
    ctx.fillText(headPos + '（示 ' + visRows.length + ' / 共 ' + rows.length + ' 帧｜' + maxBins + ' bins' + spanNote + '）', padL, 15);
    var barX = padL + plotW + profW + 8, barW = 10;
    for (var py = 0; py < plotH; py += 2) {
      ctx.fillStyle = powerColor(1 - py / Math.max(1, plotH));
      ctx.fillRect(barX, padT + py, barW, 2);
    }
    ctx.strokeStyle = '#cbd5e1';
    ctx.strokeRect(barX, padT, barW, plotH);
    ctx.fillStyle = '#475569';
    ctx.font = '10px sans-serif';
    ctx.fillText(fmtNum(dMax) + ' dB', barX + barW + 4, padT + 9);
    ctx.fillText(fmtNum((dMax + dMin) / 2) + ' dB', barX + barW + 4, padT + plotH / 2 + 3);
    ctx.fillText(fmtNum(dMin) + ' dB', barX + barW + 4, padT + plotH);

    // 底部频率相对偏移标尺
    ctx.fillStyle = '#64748b';
    ctx.fillText('频窗低端', padL, H - 5);
    var midTxt = '中心频点';
    ctx.fillText(midTxt, padL + plotW / 2 - ctx.measureText(midTxt).width / 2, H - 5);
    var hiTxt = '频窗高端';
    ctx.fillText(hiTxt, padL + plotW - ctx.measureText(hiTxt).width, H - 5);
  }

  // ---- 图三：事件时间线（三泳道分层 + 中文简标 + 水平/上下错行避让，零遮挡） ----
  function classifyEvent(raw) {
    var s = String(raw || '');
    if (s.indexOf('power_step') >= 0 || s.indexOf('distance_step') >= 0 || s.indexOf('ladder_stop') >= 0) {
      return { lane: 1, color: '#2563eb', shape: 'diamond', priority: 2 };
    }
    if (s.indexOf('急停') >= 0 || s.indexOf('failure_level') >= 0 || s.indexOf('触发失效') >= 0 || s.indexOf('watchdog') >= 0 || s.indexOf('emergency') >= 0) {
      return { lane: 0, color: '#dc2626', shape: 'star', priority: 3 };
    }
    return { lane: 2, color: '#0d9488', shape: 'dot', priority: 1 };
  }
  function shortEventText(raw) {
    var s = String(raw || '').trim();
    if (s.indexOf('急停') >= 0 || s.indexOf('emergency') >= 0) { return '急停'; }
    var m;
    if ((m = s.match(/^power_step\s+step=(\d+)/))) { return '档位#' + m[1]; }
    if ((m = s.match(/^power_step\s+target_db=([^\s]+)/))) { return m[1] + 'dBm'; }
    if ((m = s.match(/^distance_step\s+d_m=([^\s]+)/))) { return m[1] + 'm'; }
    if ((m = s.match(/^failure_level\s+step=(\d+)/))) { return '上报档#' + m[1]; }
    if (s.indexOf('failure_level') === 0) { return '失效上报'; }
    if (s.indexOf('ladder_stop') === 0) { return '停发射'; }
    if (s.indexOf('protocol_start') === 0) { return '协议开始'; }
    if (s.indexOf('protocol_stop') === 0) { return '协议结束'; }
    if (s.indexOf('link_ready') === 0) { return '链路就绪'; }
    if (s.indexOf('baseline') === 0) { return '基线窗'; }
    if (s.indexOf('channel_guard') === 0) { return '信道守卫'; }
    if ((m = s.match(/^attenuation\s+target_db=([^\s]+)/))) { return '衰减' + m[1]; }
    if (s.indexOf('judge_window') === 0) { return '判据窗'; }
    return s.slice(0, 12);
  }
  function drawEvents() {
    var s = syncCanvas(evCanvas);
    var ctx = s.ctx, W = s.W, H = s.H;
    ctx.clearRect(0, 0, W, H);
    if (!events.length) { idleText(evCanvas, '等待事件帧…'); return; }

    var padL = 68, padR = 20, padT = 16, padB = 22;
    var plotW = Math.max(60, W - padL - padR);
    var plotH = Math.max(54, H - padT - padB);
    var laneLabels = ['失效/急停', '功率阶梯', '流程/判据'];
    var laneYs = [padT + plotH * 0.18, padT + plotH * 0.50, padT + plotH * 0.82];

    // 泳道底线与左侧标题
    ctx.font = '10.5px sans-serif';
    laneYs.forEach(function (ly, idx) {
      ctx.strokeStyle = '#e2e8f0';
      ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(padL, Math.round(ly) + 0.5); ctx.lineTo(W - padR, Math.round(ly) + 0.5); ctx.stroke();
      ctx.fillStyle = idx === 0 ? '#b91c1c' : (idx === 1 ? '#1d4ed8' : '#0f766e');
      ctx.fillText(laneLabels[idx], 8, ly + 4);
    });

    // 时钟域防畸变：与 KPI 曲线共享同一参考时间轴 t0..t1
    var dom = computeTimeDomain();
    var t0 = dom.t0, t1 = dom.t1, med = dom.med;
    if (!(t1 > t0)) { t1 = t0 + 1; }

    var placed = events.map(function (ev, i) {
      var cls = classifyEvent(ev.label);
      var clampedT = Math.abs(ev.ts - med) < 3.6e7 ? ev.ts : (t0 + (i / Math.max(1, events.length - 1)) * (t1 - t0));
      var x = padL + ((clampedT - t0) / (t1 - t0)) * plotW;
      return { x: x, ts: clampedT, lane: cls.lane, color: cls.color, shape: cls.shape, priority: cls.priority, text: shortEventText(ev.label), raw: ev.label, idx: i };
    });

    // 失效上报落在收尾时刻。空心触发点改画在同一档 power_step 上，虚线连到上报点。
    var failTriggers = [];
    placed.forEach(function (pt) {
      var fm = String(pt.raw || '').match(/^failure_level\s+step=(\d+)/);
      if (!fm) { return; }
      var fStep = Number(fm[1]);
      var trigTs = resolveFailureTriggerTs(fStep, pt.ts);
      if (trigTs !== null && trigTs < pt.ts - 200) {
        var tx = padL + ((trigTs - t0) / (t1 - t0)) * plotW;
        failTriggers.push({ tx: tx, fx: pt.x, text: '触发失效#' + fStep });
      }
    });
    failTriggers.forEach(function (ft) {
      var ly0 = laneYs[0];
      ctx.save();
      ctx.setLineDash([4, 3]);
      ctx.strokeStyle = 'rgba(220, 38, 38, 0.75)';
      ctx.lineWidth = 1.4;
      ctx.beginPath(); ctx.moveTo(ft.tx, ly0); ctx.lineTo(ft.fx, ly0); ctx.stroke();
      ctx.restore();
      ctx.beginPath();
      ctx.arc(ft.tx, ly0, 5.0, 0, Math.PI * 2);
      ctx.fillStyle = '#fef2f2';
      ctx.fill();
      ctx.lineWidth = 2;
      ctx.strokeStyle = '#dc2626';
      ctx.stroke();
      ctx.font = 'bold 10px sans-serif';
      var ftw = ctx.measureText(ft.text).width;
      var ftx = Math.min(Math.max(padL, ft.tx - ftw / 2), W - padR - ftw);
      ctx.fillStyle = '#fef2f2';
      ctx.fillRect(ftx - 2, ly0 - 17, ftw + 4, 12);
      ctx.fillStyle = '#b91c1c';
      ctx.fillText(ft.text, ftx, ly0 - 8);
    });

    // 先画全部事件标记点（零丢失）
    placed.forEach(function (pt) {
      var ly = laneYs[pt.lane];
      ctx.fillStyle = pt.color;
      if (pt.shape === 'star') {
        ctx.beginPath(); ctx.arc(pt.x, ly, 4.8, 0, Math.PI * 2); ctx.fill();
        ctx.strokeStyle = '#fecaca'; ctx.lineWidth = 2; ctx.stroke();
      } else if (pt.shape === 'diamond') {
        ctx.beginPath();
        ctx.moveTo(pt.x, ly - 4); ctx.lineTo(pt.x + 4, ly);
        ctx.lineTo(pt.x, ly + 4); ctx.lineTo(pt.x - 4, ly);
        ctx.closePath(); ctx.fill();
      } else {
        ctx.beginPath(); ctx.arc(pt.x, ly, 2.8, 0, Math.PI * 2); ctx.fill();
      }
    });

    // 按泳道从高优先级到低优先级水平+上下错行避让放文字标签（零重叠）
    ctx.font = '10px sans-serif';
    [0, 1, 2].forEach(function (laneIdx) {
      var ly = laneYs[laneIdx];
      var items = placed.filter(function (p) { return p.lane === laneIdx; });
      items.sort(function (a, b) { return (b.priority - a.priority) || (a.x - b.x); });
      var occupiedTop = [];
      var occupiedBot = [];
      items.forEach(function (pt) {
        if (pt.text === '判据窗' || pt.text.indexOf('衰减') === 0) { return; }  // 密集辅助点仅留标点，不挤文字
        var tw = ctx.measureText(pt.text).width;
        var tx = Math.min(Math.max(padL, pt.x - tw / 2), W - padR - tw);
        var x1 = tx - 4, x2 = tx + tw + 4;
        var clashTop = occupiedTop.some(function (rng) { return !(x2 < rng[0] || x1 > rng[1]); });
        var textY, boxY;
        if (!clashTop) {
          occupiedTop.push([x1, x2]);
          textY = ly - 8;
          boxY = ly - 17;
        } else {
          var clashBot = occupiedBot.some(function (rng) { return !(x2 < rng[0] || x1 > rng[1]); });
          if (clashBot) { return; }
          occupiedBot.push([x1, x2]);
          textY = ly + 15;
          boxY = ly + 6;
        }
        ctx.fillStyle = pt.lane === 0 ? '#fef2f2' : '#f8fafc';
        ctx.fillRect(tx - 2, boxY, tw + 4, 12);
        ctx.fillStyle = pt.color;
        ctx.fillText(pt.text, tx, textY);
      });
    });

    // 底部相对时间轴（若协议阶梯已停/结束，明确标注以便区分后续采集与报告期）
    ctx.fillStyle = '#64748b';
    ctx.font = '10px sans-serif';
    var durS = ((t1 - t0) / 1000).toFixed(1);
    var protoEnded = events.some(function (ev) {
      return ev.label.indexOf('protocol_stop') === 0 || ev.label.indexOf('ladder_stop') === 0;
    });
    ctx.fillText('0.0s', padL, H - 5);
    var midS = '+' + ((t1 - t0) / 2000).toFixed(1) + 's';
    ctx.fillText(midS, padL + plotW / 2 - ctx.measureText(midS).width / 2, H - 5);
    var endS = '+' + durS + 's｜' + (protoEnded ? '协议已收尾' : '阶梯进行中') + '（共 ' + events.length + ' 条）';
    ctx.fillText(endS, W - padR - ctx.measureText(endS).width, H - 5);
  }

  // ---- 三路分发（type 关键字）与未知帧跳过计数 ----
  function markSkipped() {
    skipped += 1;
    STATS.skipped += 1;
    skippedBox.textContent = '已跳过未知帧 ×' + skipped;
  }
  function tsOf(frame) {
    var n = Number(frame.ts_ms !== undefined ? frame.ts_ms : frame.sent_ms);
    return isFinite(n) ? n : Date.now();
  }
  function frameSig(frame) {
    return String(frame.type || '') + '|' + String(tsOf(frame)) + '|' + String(frame.label || '');
  }
  function resetBuffers() {
    kpiBuf = [];
    rows = [];
    events = [];
    stepEventsCache = [];
    specMin = null;
    specMax = null;
    specOffset = 0;
    specFollow = true;
    seenRestored = {};
    redrawAll();
  }
  function seedRestoredFrame(frame) {
    if (!frame || typeof frame !== 'object') { return; }
    var t = frame.type;
    seenRestored[frameSig(frame)] = true;
    if (t === 'kpi' && frame.metrics && typeof frame.metrics === 'object') {
      upsertTimed(kpiBuf, { ts: tsOf(frame), metrics: frame.metrics }, CFG.kpi_buffer, sameKpiMetrics);
    } else if (t === 'spectrum' && Array.isArray(frame.powers_db)) {
      upsertSpecRow(makeSpecRow(tsOf(frame), frame.powers_db));
    } else if (t === 'event') {
      var evObj = { ts: tsOf(frame), label: String(frame.label || '事件') };
      recordStepEventIfRelevant(evObj);
      upsertTimed(events, evObj, CFG.events_buffer,
        function (a, b) { return Math.abs((Number(a.ts) || 0) - (Number(b.ts) || 0)) < 1 && a.label === b.label; });
    } else if (t === 'emergency_stopped') {
      var emObj = { ts: tsOf(frame), label: '急停' };
      recordStepEventIfRelevant(emObj);
      upsertTimed(events, emObj, CFG.events_buffer,
        function (a, b) { return Math.abs((Number(a.ts) || 0) - (Number(b.ts) || 0)) < 1 && a.label === b.label; });
    }
  }
  function dispatchFrame(frame) {
    if (!frame || typeof frame !== 'object') { markSkipped(); return; }
    var t = frame.type;
    var isLiveValid = (t === 'kpi' && frame.metrics && typeof frame.metrics === 'object')
      || (t === 'spectrum' && Array.isArray(frame.powers_db))
      || t === 'event'
      || t === 'emergency_stopped';
    if (!isLiveValid) { markSkipped(); return; }
    liveArrived = true;
    if (showingRestored && t === 'event' && String(frame.label || '').indexOf('protocol_start') === 0) {
      resetBuffers();
      showingRestored = false;
      if (runTag) { runTag.hidden = false; runTag.textContent = '实时运行中…'; }
    }
    var sig = frameSig(frame);
    if (seenRestored[sig]) {
      delete seenRestored[sig];
      return;
    }
    if (t === 'kpi') {
      upsertTimed(kpiBuf, { ts: tsOf(frame), metrics: frame.metrics }, CFG.kpi_buffer, sameKpiMetrics);
      STATS.kpi += 1;
      drawKpi();
    } else if (t === 'spectrum') {
      upsertSpecRow(makeSpecRow(tsOf(frame), frame.powers_db));
      STATS.spectrum += 1;
      drawSpectrum();
    } else if (t === 'event') {
      var lbl = String(frame.label || '事件');
      var liveEv = { ts: tsOf(frame), label: lbl };
      recordStepEventIfRelevant(liveEv);
      upsertTimed(events, liveEv, CFG.events_buffer,
        function (a, b) { return Math.abs((Number(a.ts) || 0) - (Number(b.ts) || 0)) < 1 && a.label === b.label; });
      STATS.events += 1;
      drawEvents();
      if (lbl.indexOf('power_step') === 0 || lbl.indexOf('failure_level') === 0 || lbl.indexOf('ladder_stop') === 0) {
        if (kpiBuf.length) { drawKpi(); }
        if (rows.length) { drawSpectrum(); }
      }
    } else if (t === 'emergency_stopped') {
      var liveEm = { ts: tsOf(frame), label: '急停' };
      recordStepEventIfRelevant(liveEm);
      upsertTimed(events, liveEm, CFG.events_buffer,
        function (a, b) { return Math.abs((Number(a.ts) || 0) - (Number(b.ts) || 0)) < 1 && a.label === b.label; });
      STATS.events += 1;
      drawEvents();
    }
  }

  function restoreLatest() {
    fetch('/api/realtime/latest').then(function (resp) {
      return resp.ok ? resp.json() : null;
    }).then(function (data) {
      if (!data || !data.has_run) { return; }
      var frames = Array.isArray(data.frames) ? data.frames : [];
      if (!liveArrived && frames.length && !kpiBuf.length && !rows.length && !events.length) {
        frames.forEach(seedRestoredFrame);
        var isRunning = Boolean(data.run && data.run.status === 'running');
        showingRestored = !isRunning;
        if (!isRunning && rows.length > (CFG.spectrum_rows || 128)) {
          specViewSize = 0;  // 已完成运行恢复时默认展示全部档位全过程，仍支持下拉缩放到局部滑动
          if (specWinSel) { specWinSel.value = '0'; }
        }
        redrawAll();
        var label = data.dir_id || (data.run && data.run.run_id) || '';
        if (runTag && label) {
          runTag.hidden = false;
          runTag.textContent = (isRunning ? '恢复实时运行：' : '已保留上次运行结果：') + label;
        }
      }
    }).catch(function () { /* 恢复失败静默维持等待态 */ });
  }

  window.addEventListener('console-run-starting', function () {
    showingRestored = false;
    liveArrived = false;
    specViewSize = CFG.spectrum_rows || 128;
    if (specWinSel) { specWinSel.value = String(specViewSize); }
    resetBuffers();
    if (runTag) { runTag.hidden = false; runTag.textContent = '实时运行中…'; }
  });

  // ---- /ws 连接（沿用 index 运行页 connectWS 同源构造）+断线横幅+自动重连续画 ----
  function connectWS() {
    var proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    var sock = new WebSocket(proto + '//' + location.host + '/ws');
    sock.onopen = function () {
      banner.hidden = true;  // 重连成功→横幅消失，缓冲数据续画
    };
    sock.onmessage = function (ev) {
      var frame;
      try { frame = JSON.parse(ev.data); } catch (err) { markSkipped(); return; }
      dispatchFrame(frame);
    };
    sock.onclose = function () {
      banner.hidden = false;  // 断线→区块顶横幅出现
      setTimeout(connectWS, 2000);  // 自动重连（期间缓冲留内存，重连后续画）
    };
  }

  function redrawAll() {
    if (kpiBuf.length) { drawKpi(); } else { idleText(kpiCanvas, '等待 KPI 帧…'); }
    if (rows.length) { drawSpectrum(); } else { idleText(specCanvas, '等待频谱帧…'); }
    if (events.length) { drawEvents(); } else { idleText(evCanvas, '等待事件帧…'); }
  }
  if (typeof ResizeObserver !== 'undefined') {
    var ro = new ResizeObserver(function () { redrawAll(); });
    ro.observe(section);
  }
  if (specScroll) {
    specScroll.addEventListener('input', function () {
      specOffset = Number(specScroll.value) || 0;
      specFollow = (specOffset === 0);
      if (rows.length) { drawSpectrum(); }
    });
  }
  if (specWinSel) {
    specWinSel.addEventListener('change', function () {
      specViewSize = Number(specWinSel.value) || 0;
      if (rows.length) { drawSpectrum(); }
    });
  }
  if (specFollowBtn) {
    specFollowBtn.addEventListener('click', function () {
      specOffset = 0;
      specFollow = true;
      if (rows.length) { drawSpectrum(); }
    });
  }
  if (specCanvas) {
    specCanvas.addEventListener('wheel', function (ev) {
      if (!rows.length) { return; }
      var win = specViewSize > 0 ? Math.min(rows.length, specViewSize) : rows.length;
      var maxOff = Math.max(0, rows.length - win);
      if (maxOff <= 0) { return; }
      ev.preventDefault();
      var delta = ev.deltaY > 0 ? 6 : -6;
      specOffset = Math.max(0, Math.min(maxOff, specOffset + delta));
      specFollow = (specOffset === 0);
      drawSpectrum();
    }, { passive: false });
  }
  window.addEventListener('resize', redrawAll);
  redrawAll();
  restoreLatest();
  connectWS();
})();
</script>
</section>
"""


def _validate_config(config: object) -> dict:
    """形状校验并回填缺省：config 非 dict/未知键/标题非 str/缓冲与高度非正整数
    →ValueError（非法形状显式拒，不静默吞键）。"""
    if config is None:
        return dict(_DEFAULT_CONFIG)
    if not isinstance(config, dict):
        raise ValueError(
            f"config 必须为 dict|None（标题/缓冲长度/画布高度），实际 "
            f"{type(config).__name__}: {config!r}"
        )
    merged = dict(_DEFAULT_CONFIG)
    for key, value in config.items():
        if key not in _DEFAULT_CONFIG:
            raise ValueError(
                f"config 含未知键 {key!r}（合法键：{sorted(_DEFAULT_CONFIG)}）"
            )
        merged[key] = value
    for key in _TITLE_KEYS:
        if not isinstance(merged[key], str) or not merged[key].strip():
            raise ValueError(
                f"config[{key!r}] 必须为非空 str（图标题），实际 {merged[key]!r}"
            )
    for key in _BUFFER_KEYS:
        v = merged[key]
        if isinstance(v, bool) or not isinstance(v, int) or v <= 0:
            raise ValueError(
                f"config[{key!r}] 必须为正整数（缓冲长度），实际 {v!r}"
            )
    for key in _HEIGHT_KEYS:
        v = merged[key]
        if isinstance(v, bool) or not isinstance(v, int) or v <= 0:
            raise ValueError(
                f"config[{key!r}] 必须为正整数（画布高度 px），实际 {v!r}"
            )
    return merged


def render_triple_stream_charts(config: dict | None = None) -> str:
    """三路 Canvas 图区：KPI 曲线/频谱瀑布/事件时间线三图布局与 /ws 帧消费渲染资产（详见 fn_docs/responsibility.md 功能块）。

    Args:
        config: 可选配置（缺省合理值）——kpi_title/spectrum_title/events_title
            （三图标题 str）、kpi_buffer（KPI 折线滚动窗口最近 N 点，缺省 600）、
            spectrum_rows（瀑布保留行数，缺省 128）、events_buffer（时间线保留
            标记数，缺省 40）、kpi_height/spectrum_height/events_height（三画布
            高度 px，缺省 220/260/140）。

    Returns:
        纯静态区块资产 str（<section id="triple-stream-charts"> + 三个 canvas
        chart-kpi/chart-spectrum/chart-events + 内联 JS——原生 JS+Canvas 2D，
        零外部依赖零 Vue 依赖）：连 /ws 按帧 type 字段分发三图，未知帧跳过计数
        （区块角 #tscharts-skipped），断线→区块顶"已断线，重连中"横幅+2s 自动
        重连续画。帧协议登记于 JS 顶部注释（stream_realtime_console 接线依据）。

    Raises:
        ValueError: config 非 dict/含未知键/标题非非空 str/缓冲长度或画布高度
            非正整数（bool 不算整数）。
    """
    cfg = _validate_config(config)
    # 标题经 html.escape（含引号/尖括号也不破标签）；缓冲配置 JSON 注入 JS。
    titles = {key: html.escape(cfg[key], quote=True) for key in _TITLE_KEYS}
    buffers = {key: cfg[key] for key in _BUFFER_KEYS}
    buffers_json = json.dumps(buffers, ensure_ascii=False).replace("</", "<\\/")
    block = (
        _BLOCK_TEMPLATE.replace("__KPI_TITLE__", titles["kpi_title"])
        .replace("__SPECTRUM_TITLE__", titles["spectrum_title"])
        .replace("__EVENTS_TITLE__", titles["events_title"])
        .replace("__KPI_HEIGHT__", str(cfg["kpi_height"]))
        .replace("__SPECTRUM_HEIGHT__", str(cfg["spectrum_height"]))
        .replace("__EVENTS_HEIGHT__", str(cfg["events_height"]))
        .replace("__CONFIG_JSON__", buffers_json)
    )
    return block
