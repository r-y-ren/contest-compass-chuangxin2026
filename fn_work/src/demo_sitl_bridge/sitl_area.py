"""仪表页 SITL 桥演示页区：instruments 页注入的纯静态资产（HTML+内联 JS）——
重写规约与签名意图详见 fn_docs/responsibility.md（R72 SITL 桥演示页区）。

产出口径（R72，纯静态资产，原生 fetch 自足，不依赖页面 Vue 实例——沿用 R70
build_calibration_status_area / R71 build_ledger_audit_area 的 serve_console
缺省装配注入模式）：

- 近期运行下拉（GET /api/runs/summaries 可选同步）+ run_id 输入 + 「生成映射预览」
  按钮 → POST ``/api/demo/sitl``（body ``{'run_id': str}``，dry_run 纯计算秒级回）；
- KPI 摘要卡 + HiDPI 双轴 Canvas 图表（按真实 CSS 像素×DPR 自适应重绘不拉伸，
  含 PER/丢包率 % vs 注入时延 ms + 饱和区间阴影）+ MAVLink 注入语义卡 +
  注入映射表（SITL_INJECTION_CLASS='sitl-injection-row'）；SITL 不在位
  （sitl_available=False）→ skip_note 跳过标注如实上屏（R53 口径）；
- 错误（运行无 KPI 数据等 400）→错误信息原样上屏（不静默）；
- 零外链：仅同源相对路径 fetch（/api/demo/sitl、/api/runs/summaries），无任何 http(s)
  外部资源引用（R56 断网全可用口径）。
"""

#: 注入映射表条目 class（页区协作锚点；模板内字面引用与此常量同值）。
SITL_INJECTION_CLASS = "sitl-injection-row"


def build_sitl_bridge_area() -> str:
    """仪表页 SITL 桥演示页区（纯静态资产 str，serve_console 缺省装配注入）。"""
    return _BLOCK_TEMPLATE


#: 区块模板（纯静态，无令牌注入——演示数据运行期 fetch；r 前缀保 JS 原样）。
_BLOCK_TEMPLATE = r"""<section id="sitl-bridge-area" aria-label="SITL 桥演示（dry_run 映射预览）">
<style>
#sitl-bridge-area { margin: 0 0 14px; padding: 16px 18px 16px; border: 1px solid #dce4f0; border-top: 3px solid #0d9488; border-radius: 10px; background: #fff; }
#sitl-bridge-area .sba-kicker { margin: 0; font-size: 12px; font-weight: 700; letter-spacing: 0.04em; color: #0f766e; }
#sitl-bridge-area h2 { font-size: 18px; color: #0f2a4a; margin: 2px 0 6px; line-height: 1.3; }
#sitl-bridge-area h3 { font-size: 14px; color: #0f2a4a; margin: 12px 0 6px; }
#sitl-bridge-area .sba-lead { color: #475569; font-size: 13px; line-height: 1.5; margin: 0 0 10px; max-width: 84ch; }
#sitl-bridge-area .sba-status { color: #64748b; font-size: 13px; margin: 6px 0 8px; overflow-wrap: anywhere; }
#sitl-bridge-area .sba-skip { margin: 10px 0 6px; padding: 8px 12px; border-radius: 8px; border: 1px solid #fde68a; background: #fffbeb; color: #92400e; font-size: 13px; font-weight: 600; overflow-wrap: anywhere; }
#sitl-bridge-area .sba-error { margin: 8px 0; padding: 8px 12px; border-radius: 8px; border: 1px solid #fecaca; background: #fef2f2; color: #b91c1c; font-size: 13px; font-weight: 600; overflow-wrap: anywhere; }
#sitl-bridge-area .sba-controls { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 10px; padding: 10px 12px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; }
#sitl-bridge-area .sba-controls label { font-size: 12.5px; color: #334155; font-weight: 700; margin: 0; }
#sitl-bridge-area select, #sitl-bridge-area input { padding: 6px 10px; border: 1px solid #cbd5e1; border-radius: 6px; font-size: 13px; background: #fff; color: #0f2a4a; }
#sitl-bridge-area select { min-width: 210px; max-width: 340px; }
#sitl-bridge-area input { width: 215px; }
#sitl-bridge-area button { margin: 0; padding: 7px 14px; border: none; border-radius: 6px; background: #0d9488; color: #fff; font-weight: 700; cursor: pointer; font-size: 13px; }
#sitl-bridge-area button:hover { background: #0f766e; }
#sitl-bridge-area button.sba-ghost { background: #fff; color: #0f2a4a; border: 1px solid #cbd5e1; }
#sitl-bridge-area button.sba-ghost:hover { background: #f1f5f9; }
#sitl-bridge-area .sba-metrics { display: grid; grid-template-columns: repeat(auto-fit, minmax(145px, 1fr)); gap: 8px; margin: 12px 0; }
#sitl-bridge-area .sba-metric { padding: 8px 10px; border-radius: 8px; border: 1px solid #e2e8f0; background: #f8fafc; }
#sitl-bridge-area .sba-metric b { display: block; color: #0f2a4a; font-size: 17px; font-variant-numeric: tabular-nums; }
#sitl-bridge-area .sba-metric span { color: #64748b; font-size: 12px; }
#sitl-bridge-area .sba-callout { margin: 10px 0; padding: 10px 12px; border-radius: 8px; border: 1px solid #99f6e4; background: #f0fdfa; color: #134e4a; font-size: 12.5px; line-height: 1.5; }
#sitl-bridge-area .sba-chart-wrap { position: relative; margin: 10px 0; padding: 12px 14px; border: 1px solid #dce4f0; border-radius: 8px; background: #ffffff; }
#sitl-bridge-area .sba-legend { display: flex; flex-wrap: wrap; gap: 8px 14px; margin: 0 0 8px; font-size: 12px; color: #475569; }
#sitl-bridge-area .sba-legend-item { display: inline-flex; align-items: center; gap: 5px; padding: 2px 8px; border-radius: 999px; background: #f8fafc; border: 1px solid #e2e8f0; }
#sitl-bridge-area .sba-dot { display: inline-block; width: 10px; height: 10px; border-radius: 3px; flex: 0 0 auto; }
#sitl-bridge-area canvas.sba-canvas { width: 100%; height: 240px; display: block; border-radius: 6px; }
#sitl-bridge-area .sba-hover-readout { margin: 6px 0 0; min-height: 18px; font-size: 12px; color: #475569; font-variant-numeric: tabular-nums; }
#sitl-bridge-area details { margin-top: 8px; }
#sitl-bridge-area summary { cursor: pointer; font-size: 12.5px; color: #0f766e; font-weight: 700; padding: 4px 0; }
#sitl-bridge-area table.sba-table { border-collapse: collapse; font-size: 12.5px; margin: 6px 0; width: 100%; }
#sitl-bridge-area table.sba-table th, #sitl-bridge-area table.sba-table td { border: 1px solid #e2e8f0; padding: 5px 8px; text-align: left; }
#sitl-bridge-area table.sba-table th { background: #f8fafc; color: #0f2a4a; }
#sitl-bridge-area tr.sitl-injection-row td { font-variant-numeric: tabular-nums; }
#sitl-bridge-area .sba-tag-sat { display: inline-block; padding: 1px 7px; border-radius: 999px; font-size: 11px; font-weight: 700; background: #fee2e2; color: #991b1b; }
#sitl-bridge-area .sba-tag-ok { display: inline-block; padding: 1px 7px; border-radius: 999px; font-size: 11px; font-weight: 700; background: #dcfce7; color: #166534; }
</style>
<p class="sba-kicker">二期扩展 · 飞控半实物闭环</p>
<h2>SITL 半实物链路退化映射预览</h2>
<p class="sba-lead">读取历史运行的 PER-功率台阶，通过 <code>map_per_to_injection</code> 换算为飞控 MAVLink 注入参数（<code>SIM_PACKET_LOSS</code> 丢包率与 <code>SIM_LATENCY_MS</code> 链路时延），预览电磁干扰对无人机数传链路的等效影响（dry_run 纯计算，不直连飞控）。</p>
<div class="sba-controls">
  <label for="sba-run-select">近期运行</label>
  <select id="sba-run-select"><option value="">正在加载历史运行……</option></select>
  <label for="sba-run-input">run_id</label>
  <input id="sba-run-input" type="text" placeholder="运行目录名，如 20261128-151522" />
  <button type="button" id="sba-run-btn">生成映射预览</button>
  <button type="button" class="sba-ghost" id="sba-refresh-btn">刷新运行列表</button>
</div>
<p class="sba-status" id="sba-status">选择历史运行或输入 run_id 后点击「生成映射预览」。</p>
<div id="sba-result"></div>
<script>
(function () {
  var mount = document.getElementById('sba-result');
  var statusLine = document.getElementById('sba-status');
  var runBtn = document.getElementById('sba-run-btn');
  var refreshBtn = document.getElementById('sba-refresh-btn');
  var runSelect = document.getElementById('sba-run-select');
  var runInput = document.getElementById('sba-run-input');
  if (!mount || !runBtn || !runInput) { return; }
  var resizeObs = null;
  var CHART_H = 240;
  var FONT = '"Noto Sans CJK SC", "Microsoft YaHei", system-ui, -apple-system, sans-serif';
  var say = function (text, isError, cls) {
    if (!statusLine) { return; }
    statusLine.textContent = text;
    statusLine.className = isError ? 'sba-error' : (cls || 'sba-status');
  };
  var detailText = function (status, body) {
    var detail = body ? body.detail : null;
    if (typeof detail === 'string' && detail) { return (body.field ? '[' + body.field + '] ' : '') + detail; }
    if (detail && typeof detail === 'object') {
      var msg = detail.error || detail.message;
      if (typeof msg === 'string' && msg) {
        return (detail.field ? '[' + detail.field + '] ' : '') + msg;
      }
    }
    return 'HTTP ' + status;
  };
  var makeTable = function (headers, rows, rowClass) {
    var table = document.createElement('table');
    table.className = 'sba-table';
    var thead = document.createElement('tr');
    headers.forEach(function (h) {
      var th = document.createElement('th'); th.textContent = h; thead.appendChild(th);
    });
    table.appendChild(thead);
    rows.forEach(function (row) {
      var tr = document.createElement('tr');
      if (rowClass) { tr.className = rowClass; }
      row.forEach(function (cell) {
        var td = document.createElement('td');
        if (cell && cell.nodeType === 1) { td.appendChild(cell); }
        else { td.textContent = String(cell); }
        tr.appendChild(td);
      });
      table.appendChild(tr);
    });
    return table;
  };
  var makeMetric = function (val, label) {
    var d = document.createElement('div'); d.className = 'sba-metric';
    var b = document.createElement('b'); b.textContent = val; d.appendChild(b);
    var s = document.createElement('span'); s.textContent = label; d.appendChild(s);
    return d;
  };
  var SITL_ROW_CLASS = 'sitl-injection-row';
  var buildChartNode = function (injections) {
    var wrap = document.createElement('div'); wrap.className = 'sba-chart-wrap';
    var legend = document.createElement('div'); legend.className = 'sba-legend';
    [
      ['#0d9488', '注入丢包率 SIM_PACKET_LOSS (%)'],
      ['#334155', '实测误包率 PER (%)'],
      ['#d97706', '注入时延 SIM_LATENCY_MS (ms)'],
      ['rgba(225,29,72,0.22)', '饱和档位 (saturated)']
    ].forEach(function (item) {
      var sp = document.createElement('span'); sp.className = 'sba-legend-item';
      var dot = document.createElement('span'); dot.className = 'sba-dot'; dot.style.background = item[0];
      sp.appendChild(dot); sp.appendChild(document.createTextNode(item[1]));
      legend.appendChild(sp);
    });
    wrap.appendChild(legend);
    var canvas = document.createElement('canvas');
    canvas.className = 'sba-canvas';
    canvas.style.height = CHART_H + 'px';
    wrap.appendChild(canvas);
    var readout = document.createElement('p');
    readout.className = 'sba-hover-readout';
    readout.textContent = '鼠标悬停数据点可查看单档详细参数。';
    wrap.appendChild(readout);

    var draw = function (hoverIdx) {
      var rect = canvas.getBoundingClientRect();
      var W = Math.max(360, Math.floor(rect.width || wrap.clientWidth - 28 || 700));
      var H = CHART_H;
      var dpr = Math.min(window.devicePixelRatio || 1, 3);
      canvas.width = Math.round(W * dpr);
      canvas.height = Math.round(H * dpr);
      var ctx = canvas.getContext('2d');
      if (!ctx || !injections || !injections.length) { return; }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      var pL = 52, pR = 56, pT = 32, pB = 34;
      var pw = W - pL - pR, ph = H - pT - pB;
      var n = injections.length;
      var maxLat = 10.0;
      injections.forEach(function (inj) {
        var l = Number(inj.latency_ms) || 0;
        if (l > maxLat) { maxLat = l; }
      });
      maxLat = Math.ceil(maxLat * 1.18 / 10) * 10;
      if (maxLat < 20) { maxLat = 20; }
      var xAt = function (i) {
        return n === 1 ? (pL + pw / 2) : (pL + (i / (n - 1)) * pw);
      };
      var yPct = function (pct) { return pT + ph - (Math.max(0, Math.min(100, pct)) / 100) * ph; };
      var yLat = function (ms) { return pT + ph - (Math.max(0, ms) / maxLat) * ph; };

      ctx.clearRect(0, 0, W, H);
      // 绘图区柔和底色
      ctx.fillStyle = '#f8fafc';
      ctx.fillRect(pL, pT, pw, ph);

      // 饱和区间阴影
      var slotW = n > 1 ? pw / (n - 1) : pw * 0.4;
      var satStart = null;
      injections.forEach(function (inj, i) {
        if (inj.saturated) {
          var x0 = Math.max(pL, xAt(i) - slotW * 0.45);
          var x1 = Math.min(pL + pw, xAt(i) + slotW * 0.45);
          ctx.fillStyle = 'rgba(225, 29, 72, 0.09)';
          ctx.fillRect(x0, pT, Math.max(6, x1 - x0), ph);
          if (satStart === null) { satStart = x0; }
        }
      });
      if (satStart !== null) {
        ctx.fillStyle = '#be123c';
        ctx.font = '600 10.5px ' + FONT;
        ctx.textAlign = 'right';
        ctx.fillText('链路饱和区', pL + pw - 6, pT + 14);
      }

      // 横向虚线网格与左右轴标签
      ctx.font = '11px ' + FONT;
      [0, 25, 50, 75, 100].forEach(function (pct) {
        var y = Math.round(yPct(pct)) + 0.5;
        ctx.save();
        ctx.strokeStyle = pct === 0 ? '#cbd5e1' : '#e2e8f0';
        ctx.lineWidth = 1;
        if (pct > 0) { ctx.setLineDash([4, 4]); }
        ctx.beginPath(); ctx.moveTo(pL, y); ctx.lineTo(pL + pw, y); ctx.stroke();
        ctx.restore();
        ctx.fillStyle = '#0f766e'; ctx.textAlign = 'right';
        ctx.fillText(pct + '%', pL - 8, y + 4);
        var latVal = Math.round(maxLat * pct / 100);
        ctx.fillStyle = '#b45309'; ctx.textAlign = 'left';
        ctx.fillText(latVal + ' ms', pL + pw + 8, y + 4);
      });
      // 轴单位头
      ctx.font = '600 11px ' + FONT;
      ctx.fillStyle = '#0f766e'; ctx.textAlign = 'left';
      ctx.fillText('丢包率 / PER (%)', 4, 15);
      ctx.fillStyle = '#b45309'; ctx.textAlign = 'right';
      ctx.fillText('注入时延 (ms)', W - 4, 15);

      // X 轴标签
      ctx.font = '11px ' + FONT;
      ctx.fillStyle = '#475569'; ctx.textAlign = 'center';
      var maxTicks = Math.max(4, Math.floor(pw / 66));
      var stepModulo = Math.max(1, Math.ceil(n / maxTicks));
      injections.forEach(function (inj, i) {
        if (i === 0 || i === n - 1 || i % stepModulo === 0) {
          var x = xAt(i);
          ctx.strokeStyle = '#cbd5e1'; ctx.lineWidth = 1;
          ctx.beginPath(); ctx.moveTo(x, pT + ph); ctx.lineTo(x, pT + ph + 4); ctx.stroke();
          ctx.fillText(String(inj.level_db) + ' dB', x, H - 10);
        }
      });

      // 丢包率下方渐变填充
      var lossPts = injections.map(function (r, i) {
        return [xAt(i), yPct((Number(r.packet_loss) || 0) * 100)];
      });
      if (lossPts.length > 1) {
        var grad = ctx.createLinearGradient(0, pT, 0, pT + ph);
        grad.addColorStop(0, 'rgba(13, 148, 136, 0.20)');
        grad.addColorStop(1, 'rgba(13, 148, 136, 0.01)');
        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.moveTo(lossPts[0][0], pT + ph);
        lossPts.forEach(function (pt) { ctx.lineTo(pt[0], pt[1]); });
        ctx.lineTo(lossPts[lossPts.length - 1][0], pT + ph);
        ctx.closePath();
        ctx.fill();
      }

      var drawLine = function (vals, yFn, color, dash, width, radius) {
        ctx.save();
        ctx.strokeStyle = color; ctx.lineWidth = width;
        ctx.lineJoin = 'round'; ctx.lineCap = 'round';
        if (dash) { ctx.setLineDash(dash); }
        ctx.beginPath();
        vals.forEach(function (v, i) {
          var x = xAt(i), y = yFn(v);
          if (i === 0) { ctx.moveTo(x, y); } else { ctx.lineTo(x, y); }
        });
        ctx.stroke();
        ctx.setLineDash([]);
        vals.forEach(function (v, i) {
          var x = xAt(i), y = yFn(v);
          var r = (hoverIdx === i) ? radius + 2 : radius;
          ctx.fillStyle = '#ffffff';
          ctx.beginPath(); ctx.arc(x, y, r + 1.4, 0, Math.PI * 2); ctx.fill();
          ctx.fillStyle = color;
          ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fill();
        });
        ctx.restore();
      };

      // 悬停准星线
      if (typeof hoverIdx === 'number' && hoverIdx >= 0 && hoverIdx < n) {
        var hx = xAt(hoverIdx);
        ctx.save();
        ctx.strokeStyle = '#94a3b8'; ctx.setLineDash([3, 3]); ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(hx, pT); ctx.lineTo(hx, pT + ph); ctx.stroke();
        ctx.restore();
      }

      drawLine(injections.map(function (r) { return (Number(r.per) || 0) * 100; }), yPct, '#334155', [5, 4], 1.8, 3.0);
      drawLine(injections.map(function (r) { return (Number(r.packet_loss) || 0) * 100; }), yPct, '#0d9488', null, 2.5, 3.6);
      drawLine(injections.map(function (r) { return Number(r.latency_ms) || 0; }), yLat, '#d97706', null, 2.2, 3.3);
    };

    canvas.addEventListener('mousemove', function (ev) {
      if (!injections || !injections.length) { return; }
      var rect = canvas.getBoundingClientRect();
      var x = ev.clientX - rect.left;
      var pL = 52, pR = 56, pw = Math.max(1, rect.width - pL - pR);
      var n = injections.length;
      var frac = (x - pL) / pw;
      var idx = n === 1 ? 0 : Math.max(0, Math.min(n - 1, Math.round(frac * (n - 1))));
      var inj = injections[idx];
      readout.textContent = '档位 ' + inj.level_db + ' dB · 实测 PER=' +
          (Number(inj.per) * 100).toFixed(1) + '% · SIM_PACKET_LOSS=' +
          (Number(inj.packet_loss) * 100).toFixed(1) + '% · SIM_LATENCY_MS=' +
          Number(inj.latency_ms).toFixed(1) + ' ms' + (inj.saturated ? ' · [饱和]' : '');
      draw(idx);
    });
    canvas.addEventListener('mouseleave', function () {
      readout.textContent = '鼠标悬停数据点可查看单档详细参数。';
      draw(null);
    });

    return { node: wrap, draw: function () { draw(null); } };
  };
  var render = function (data) {
    if (resizeObs) { resizeObs.disconnect(); resizeObs = null; }
    mount.textContent = '';
    var injs = data.injections || [];
    var maxLoss = 0, maxLat = 0, satCount = 0;
    var worst = null;
    injs.forEach(function (inj) {
      var loss = Number(inj.packet_loss) || 0;
      var lat = Number(inj.latency_ms) || 0;
      if (loss >= maxLoss) { maxLoss = loss; worst = inj; }
      if (lat > maxLat) { maxLat = lat; }
      if (inj.saturated) { satCount += 1; }
    });
    var metrics = document.createElement('div'); metrics.className = 'sba-metrics';
    metrics.appendChild(makeMetric(String(injs.length) + ' 档', '映射台阶数'));
    metrics.appendChild(makeMetric((maxLoss * 100).toFixed(1) + ' %', '峰值丢包注入'));
    metrics.appendChild(makeMetric(maxLat.toFixed(1) + ' ms', '峰值时延注入'));
    metrics.appendChild(makeMetric(String(satCount) + ' 档', '退化饱和档数'));
    metrics.appendChild(makeMetric(data.sitl_available ? '已安装' : '未连接 (dry_run)', 'pymavlink 驱动'));
    mount.appendChild(metrics);

    if (worst) {
      var callout = document.createElement('div'); callout.className = 'sba-callout';
      callout.textContent = '等效飞控体感（最劣档 ' + worst.level_db + ' dB，实测 PER=' +
          (Number(worst.per) * 100).toFixed(1) + '%）：若接入 ArduPilot/PX4 SITL，将向飞控下发 ' +
          'SIM_PACKET_LOSS=' + Number(worst.packet_loss).toFixed(3) + '、SIM_LATENCY_MS=' +
          Number(worst.latency_ms).toFixed(1) + ' ms' + (worst.saturated ? '（已达退化饱和上限）' : '') + '。';
      mount.appendChild(callout);
    }

    var chartCtrl = null;
    if (injs.length) {
      var h3 = document.createElement('h3'); h3.textContent = '射频台阶 → 飞控网络退化双轴映射图'; mount.appendChild(h3);
      chartCtrl = buildChartNode(injs);
      mount.appendChild(chartCtrl.node);
      chartCtrl.draw();
      if (typeof ResizeObserver === 'function') {
        resizeObs = new ResizeObserver(function () { chartCtrl.draw(); });
        resizeObs.observe(chartCtrl.node);
      }
    }

    if (data.skip_note) {
      var p = document.createElement('p'); p.className = 'sba-skip';
      p.textContent = 'SITL 不在位提示：' + data.skip_note; mount.appendChild(p);
    }

    var h3m = document.createElement('h3'); h3m.textContent = '注入映射明细（逐档 MAVLink 参数表）'; mount.appendChild(h3m);
    mount.appendChild(makeTable(['档位 level_db', '窗均 PER', 'SIM_PACKET_LOSS', 'SIM_LATENCY_MS', '饱和态'],
      injs.map(function (inj) {
        var pill = document.createElement('span');
        pill.className = inj.saturated ? 'sba-tag-sat' : 'sba-tag-ok';
        pill.textContent = inj.saturated ? 'saturated' : 'normal';
        return [
          inj.level_db,
          Number(inj.per).toFixed(4),
          (Number(inj.packet_loss) * 100).toFixed(1) + '% (' + Number(inj.packet_loss).toFixed(3) + ')',
          Number(inj.latency_ms).toFixed(1) + ' ms',
          pill
        ];
      }),
      SITL_ROW_CLASS));

    var details = document.createElement('details');
    var sum = document.createElement('summary');
    sum.textContent = '查看原始 PER-功率台阶提取表（' + (data.steps || []).length + ' 档）';
    details.appendChild(sum);
    details.appendChild(makeTable(['档位 level_db', '窗均 PER'],
      (data.steps || []).map(function (s) { return [s.level_db, s.per]; })));
    mount.appendChild(details);

    var note = document.createElement('p'); note.className = 'sba-status';
    note.textContent = data.note || ''; mount.appendChild(note);
  };
  var loadRuns = function () {
    if (!runSelect) { return; }
    fetch('/api/runs/summaries').then(function (resp) {
      if (!resp.ok) { throw new Error('HTTP ' + resp.status); }
      return resp.json();
    }).then(function (data) {
      var rows = Array.isArray(data) ? data : (data.runs || data.summaries || []);
      runSelect.textContent = '';
      if (!rows.length) {
        var emptyOpt = document.createElement('option');
        emptyOpt.value = ''; emptyOpt.textContent = '（暂无历史运行，可先到运行页执行一次）';
        runSelect.appendChild(emptyOpt);
        return;
      }
      var placeholder = document.createElement('option');
      placeholder.value = ''; placeholder.textContent = '— 请选择历史运行（共 ' + rows.length + ' 条）—';
      runSelect.appendChild(placeholder);
      rows.forEach(function (r) {
        if (!r || !r.run_id) { return; }
        var opt = document.createElement('option');
        opt.value = r.run_id;
        opt.textContent = r.run_id + ' · ' + (r.style || '?') + ' (' + (r.status || '?') + ')';
        runSelect.appendChild(opt);
      });
      if (!runInput.value && rows[0] && rows[0].run_id) {
        runSelect.value = rows[0].run_id;
        runInput.value = rows[0].run_id;
      }
    }).catch(function () {
      if (runSelect) {
        runSelect.textContent = '';
        var fallback = document.createElement('option');
        fallback.value = ''; fallback.textContent = '（请直接在右侧输入 run_id）';
        runSelect.appendChild(fallback);
      }
    });
  };
  if (runSelect) {
    runSelect.addEventListener('change', function () {
      if (runSelect.value) { runInput.value = runSelect.value; }
    });
  }
  if (refreshBtn) { refreshBtn.addEventListener('click', loadRuns); }
  var run = function () {
    var runId = (runInput.value || '').trim();
    if (!runId) { say('请先选择或输入 run_id（运行目录名）', true); return; }
    say('映射预览生成中……（POST /api/demo/sitl，dry_run 纯计算）');
    fetch('/api/demo/sitl', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ run_id: runId })
    }).then(function (resp) {
      if (!resp.ok) {
        return resp.json().catch(function () { return null; }).then(function (body) {
          throw new Error(detailText(resp.status, body));
        });
      }
      return resp.json();
    }).then(function (data) {
      render(data);
      say('映射预览完成（' + data.n_steps + ' 档台阶；sitl_available=' + data.sitl_available + '）——dry_run 未真连 SITL。');
    }).catch(function (err) { say('映射预览失败: ' + err.message, true); });
  };
  runBtn.addEventListener('click', run);
  loadRuns();
})();
</script>
</section>
"""
