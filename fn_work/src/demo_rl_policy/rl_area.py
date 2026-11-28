"""仪表页 RL 策略演示页区：instruments 页注入的纯静态资产（HTML+内联 JS）——
重写规约与签名意图详见 fn_docs/responsibility.md（R73 RL 策略演示页区）。

产出口径（R73，纯静态资产，原生 fetch 自足，不依赖页面 Vue 实例——沿用
R70/R71/R72 的 serve_console 缺省装配注入模式）：

- 轮数输入（缺省 8）+ 快捷模式预设（收敛/充分训练/单轮触发兜底）+「冒烟一轮」按钮 →
  POST ``/api/demo/rl``（body ``{'rounds': int}`` 可省，同步演示——sim 小闭环秒级回）；
- HiDPI 自适应双图可视化（按真实容器 CSS 像素×DPR 重绘不拉伸）：逐轮回报曲线
  （reward_history + 前半程/后半程均值收敛判定参考线）与末轮动作轨迹
  （action_sequence 索引 0-5 映射到 JSR -10..+15 dB 物理档位 + 10 dB 悬崖线）；
- converged/fallback 徽标——不收敛回退固定策略时 fallback_note（RL_FALLBACK_CLASS=
  'rl-fallback-note'）+ fallback_plan 动作表如实上屏（不粉饰）；
- 错误（rounds 域错等 400）→错误信息原样上屏（不静默）；
- 零外链：仅同源相对路径 fetch（/api/demo/rl）。
"""

#: 回退标注行 class（页区协作锚点；模板内字面引用与此常量同值）。
RL_FALLBACK_CLASS = "rl-fallback-note"


def build_rl_policy_area() -> str:
    """仪表页 RL 策略演示页区（纯静态资产 str，serve_console 缺省装配注入）。"""
    return _BLOCK_TEMPLATE


#: 区块模板（纯静态，无令牌注入——演示数据运行期 fetch；r 前缀保 JS 原样）。
_BLOCK_TEMPLATE = r"""<section id="rl-policy-area" aria-label="RL 策略演示（sim 小闭环冒烟）">
<style>
#rl-policy-area { margin: 0 0 14px; padding: 16px 18px 16px; border: 1px solid #dce4f0; border-top: 3px solid #0d9488; border-radius: 10px; background: #fff; }
#rl-policy-area .rla-kicker { margin: 0; font-size: 12px; font-weight: 700; letter-spacing: 0.04em; color: #0f766e; }
#rl-policy-area h2 { font-size: 18px; color: #0f2a4a; margin: 2px 0 6px; line-height: 1.3; }
#rl-policy-area h3 { font-size: 14px; color: #0f2a4a; margin: 4px 0 6px; }
#rl-policy-area .rla-lead { color: #475569; font-size: 13px; line-height: 1.5; margin: 0 0 10px; max-width: 84ch; }
#rl-policy-area .rla-status { color: #64748b; font-size: 13px; margin: 6px 0 8px; overflow-wrap: anywhere; }
#rl-policy-area .rla-error { margin: 8px 0; padding: 8px 12px; border-radius: 8px; border: 1px solid #fecaca; background: #fef2f2; color: #b91c1c; font-size: 13px; font-weight: 600; overflow-wrap: anywhere; }
#rl-policy-area p.rl-fallback-note { margin: 8px 0; padding: 8px 12px; border-radius: 8px; border: 1px solid #fde68a; background: #fffbeb; color: #92400e; font-size: 13px; font-weight: 600; overflow-wrap: anywhere; }
#rl-policy-area .rla-controls { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 10px; padding: 10px 12px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; }
#rl-policy-area .rla-levels { display: flex; flex-wrap: wrap; gap: 8px 14px; margin: 8px 0 4px; }
#rl-policy-area .rla-levels label { font-size: 12.5px; color: #0f2a4a; font-weight: 650; }
#rl-policy-area .rla-hint { margin: 0 0 8px; color: #64748b; font-size: 12px; line-height: 1.45; }
#rl-policy-area .rla-controls label { font-size: 12.5px; color: #334155; font-weight: 700; margin: 0; }
#rl-policy-area input { width: 5.5em; padding: 6px 9px; border: 1px solid #cbd5e1; border-radius: 6px; font-size: 13px; background: #fff; color: #0f2a4a; }
#rl-policy-area button { margin: 0; padding: 7px 14px; border: none; border-radius: 6px; background: #0d9488; color: #fff; font-weight: 700; cursor: pointer; font-size: 13px; }
#rl-policy-area button:hover { background: #0f766e; }
#rl-policy-area button.rla-preset { background: #fff; color: #0f2a4a; border: 1px solid #cbd5e1; font-size: 12px; padding: 6px 10px; }
#rl-policy-area button.rla-preset:hover { background: #f1f5f9; border-color: #94a3b8; }
#rl-policy-area .rla-metrics { display: grid; grid-template-columns: repeat(auto-fit, minmax(145px, 1fr)); gap: 8px; margin: 12px 0; }
#rl-policy-area .rla-metric { padding: 8px 10px; border-radius: 8px; border: 1px solid #e2e8f0; background: #f8fafc; }
#rl-policy-area .rla-metric b { display: block; color: #0f2a4a; font-size: 17px; font-variant-numeric: tabular-nums; }
#rl-policy-area .rla-metric span { color: #64748b; font-size: 12px; }
#rl-policy-area .rla-charts { display: grid; grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); gap: 12px; margin: 10px 0; }
#rl-policy-area .rla-chart-card { padding: 12px 14px; border: 1px solid #dce4f0; border-radius: 8px; background: #ffffff; }
#rl-policy-area .rla-legend { display: flex; flex-wrap: wrap; gap: 6px 10px; margin: 0 0 8px; font-size: 11.5px; color: #475569; }
#rl-policy-area .rla-legend-item { display: inline-flex; align-items: center; gap: 5px; padding: 2px 8px; border-radius: 999px; background: #f8fafc; border: 1px solid #e2e8f0; }
#rl-policy-area .rla-dot { display: inline-block; width: 9px; height: 9px; border-radius: 3px; flex: 0 0 auto; }
#rl-policy-area canvas.rla-canvas { width: 100%; height: 220px; display: block; border-radius: 6px; }
#rl-policy-area .rla-badge-ok { display: inline-block; padding: 4px 10px; border-radius: 999px; background: #dcfce7; color: #166534; font-weight: 700; font-size: 12.5px; margin: 4px 0; }
#rl-policy-area .rla-badge-fb { display: inline-block; padding: 4px 10px; border-radius: 999px; background: #fef3c7; color: #92400e; font-weight: 700; font-size: 12.5px; margin: 4px 0; }
#rl-policy-area table.rla-table { border-collapse: collapse; font-size: 12.5px; margin: 8px 0; width: 100%; }
#rl-policy-area table.rla-table th, #rl-policy-area table.rla-table td { border: 1px solid #e2e8f0; padding: 5px 8px; text-align: left; }
#rl-policy-area table.rla-table th { background: #f8fafc; color: #0f2a4a; }
#rl-policy-area pre.rla-seq { margin: 8px 0; padding: 9px 12px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; color: #334155; }
</style>
<p class="rla-kicker">二期扩展 · 智能自适应策略</p>
<h2>RL 干扰策略器仿真闭环演示</h2>
<p class="rla-lead">以 6 档干信比（JSR = -10、-5、0、+5、+10、+15 dB）为离散动作空间运行 Q-learning 小闭环：目标是用尽量低的干信比将链路打过 <code>PER ≥ 10%</code> 失效门限（未失效得 0，失效后干信比越低回报越高）；若后半程平均回报未高于前半程，自动安全回退到固定国标阶梯策略（仅 sim，不开放辐射）。</p>
<div class="rla-controls">
  <label for="rla-rounds-input">训练轮数</label>
  <input id="rla-rounds-input" type="number" min="1" max="64" value="8" placeholder="8" />
  <button type="button" id="rla-run-btn">冒烟一轮</button>
  <button type="button" class="rla-preset" data-rounds="8">默认收敛 (8轮)</button>
  <button type="button" class="rla-preset" data-rounds="24">充分探索 (24轮)</button>
  <button type="button" class="rla-preset" data-rounds="1">触发回退兜底 (1轮)</button>
</div>
<div class="rla-levels" id="rla-levels"></div>
<p class="rla-hint">本演示不读录音目录。勾选参加学习的干信比档，至少 2 档。干扰样式不改变这条误包率曲线，所以这里不能按样式筛选。</p>
<p class="rla-status" id="rla-status">点击「冒烟一轮」或右侧快捷预设，查看策略收敛曲线与 JSR 档位决策轨迹。</p>
<div id="rla-result"></div>
<script>
(function () {
  var mount = document.getElementById('rla-result');
  var statusLine = document.getElementById('rla-status');
  var runBtn = document.getElementById('rla-run-btn');
  var roundsInput = document.getElementById('rla-rounds-input');
  var section = document.getElementById('rl-policy-area');
  if (!mount || !runBtn || !roundsInput) { return; }
  var resizeObs = null;
  var CHART_H = 220;
  var JS_LEVELS = [-10, -5, 0, 5, 10, 15];
  var levelBox = document.getElementById('rla-levels');
  if (levelBox) {
    JS_LEVELS.forEach(function (db) {
      var label = document.createElement('label');
      var input = document.createElement('input');
      input.type = 'checkbox';
      input.value = String(db);
      input.checked = true;
      label.appendChild(input);
      label.appendChild(document.createTextNode(' ' + (db > 0 ? '+' : '') + db + ' dB'));
      levelBox.appendChild(label);
    });
  }
  var selectedLevels = function () {
    var picked = [];
    if (!levelBox) { return JS_LEVELS.slice(); }
    levelBox.querySelectorAll('input[type="checkbox"]:checked').forEach(function (input) {
      picked.push(Number(input.value));
    });
    return picked;
  };
  var FONT = '"Noto Sans CJK SC", "Microsoft YaHei", system-ui, -apple-system, sans-serif';
  var fmtDb = function (v) { return (v > 0 ? '+' : '') + v + ' dB'; };
  var say = function (text, isError) {
    if (!statusLine) { return; }
    statusLine.textContent = text;
    statusLine.className = isError ? 'rla-error' : 'rla-status';
  };
  var detailText = function (status, body) {
    var detail = body ? body.detail : null;
    if (typeof detail === 'string' && detail) { return detail; }
    if (detail && typeof detail === 'object') {
      var msg = detail.error || detail.message;
      if (typeof msg === 'string' && msg) {
        return (detail.field ? '[' + detail.field + '] ' : '') + msg;
      }
    }
    return 'HTTP ' + status;
  };
  var makeTable = function (headers, rows) {
    var table = document.createElement('table');
    table.className = 'rla-table';
    var thead = document.createElement('tr');
    headers.forEach(function (h) {
      var th = document.createElement('th'); th.textContent = h; thead.appendChild(th);
    });
    table.appendChild(thead);
    rows.forEach(function (row) {
      var tr = document.createElement('tr');
      row.forEach(function (cell) {
        var td = document.createElement('td'); td.textContent = String(cell); tr.appendChild(td);
      });
      table.appendChild(tr);
    });
    return table;
  };
  var makeMetric = function (val, label) {
    var d = document.createElement('div'); d.className = 'rla-metric';
    var b = document.createElement('b'); b.textContent = val; d.appendChild(b);
    var s = document.createElement('span'); s.textContent = label; d.appendChild(s);
    return d;
  };
  var setupCanvas = function (canvas, card) {
    var rect = canvas.getBoundingClientRect();
    var W = Math.max(320, Math.floor(rect.width || card.clientWidth - 28 || 480));
    var H = CHART_H;
    var dpr = Math.min(window.devicePixelRatio || 1, 3);
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(H * dpr);
    var ctx = canvas.getContext('2d');
    if (ctx) { ctx.setTransform(dpr, 0, 0, dpr, 0, 0); }
    return { ctx: ctx, W: W, H: H };
  };
  var drawTag = function (ctx, x, y, text, bg, fg, align) {
    ctx.save();
    ctx.font = '600 10.5px ' + FONT;
    var tw = ctx.measureText(text).width;
    var pw = tw + 10, ph = 16;
    var bx = align === 'right' ? (x - pw) : x;
    ctx.fillStyle = bg;
    ctx.beginPath();
    if (typeof ctx.roundRect === 'function') { ctx.roundRect(bx, y - ph / 2, pw, ph, 4); }
    else { ctx.rect(bx, y - ph / 2, pw, ph); }
    ctx.fill();
    ctx.fillStyle = fg; ctx.textAlign = 'left';
    ctx.fillText(text, bx + 5, y + 3.5);
    ctx.restore();
  };
  var buildRewardCard = function (history) {
    var card = document.createElement('div'); card.className = 'rla-chart-card';
    var h3 = document.createElement('h3'); h3.textContent = '逐轮回报曲线（reward_history）'; card.appendChild(h3);
    var leg = document.createElement('div'); leg.className = 'rla-legend';
    [
      ['#0d9488', '单轮总回报 (∑R)'],
      ['#94a3b8', '前半程均值'],
      ['#0f2a4a', '后半程均值']
    ].forEach(function (item) {
      var sp = document.createElement('span'); sp.className = 'rla-legend-item';
      var dot = document.createElement('span'); dot.className = 'rla-dot'; dot.style.background = item[0];
      sp.appendChild(dot); sp.appendChild(document.createTextNode(item[1]));
      leg.appendChild(sp);
    });
    card.appendChild(leg);
    var canvas = document.createElement('canvas');
    canvas.className = 'rla-canvas'; canvas.style.height = CHART_H + 'px';
    card.appendChild(canvas);

    var draw = function () {
      var st = setupCanvas(canvas, card);
      var ctx = st.ctx, W = st.W, H = st.H;
      if (!ctx || !history || !history.length) { return; }
      var pL = 46, pR = 18, pT = 22, pB = 30;
      var pw = W - pL - pR, ph = H - pT - pB;
      var lo = Math.min.apply(null, history), hi = Math.max.apply(null, history);
      var span = Math.max(0.6, hi - lo);
      lo = Math.floor((lo - span * 0.18) * 10) / 10;
      hi = Math.ceil((hi + span * 0.20) * 10) / 10;
      var n = history.length;
      var xAt = function (i) { return n === 1 ? (pL + pw / 2) : (pL + (i / (n - 1)) * pw); };
      var yAt = function (v) { return pT + ph - ((v - lo) / (hi - lo)) * ph; };

      ctx.clearRect(0, 0, W, H);
      ctx.fillStyle = '#f8fafc'; ctx.fillRect(pL, pT, pw, ph);

      ctx.font = '11px ' + FONT;
      for (var k = 0; k <= 4; k++) {
        var val = lo + (hi - lo) * (k / 4);
        var y = Math.round(yAt(val)) + 0.5;
        ctx.save();
        ctx.strokeStyle = k === 0 ? '#cbd5e1' : '#e2e8f0'; ctx.lineWidth = 1;
        if (k > 0) { ctx.setLineDash([4, 4]); }
        ctx.beginPath(); ctx.moveTo(pL, y); ctx.lineTo(pL + pw, y); ctx.stroke();
        ctx.restore();
        ctx.fillStyle = '#64748b'; ctx.textAlign = 'right';
        ctx.fillText(val.toFixed(1), pL - 7, y + 4);
      }
      ctx.fillStyle = '#64748b'; ctx.textAlign = 'center';
      var stepMod = Math.max(1, Math.ceil(n / 8));
      history.forEach(function (_, i) {
        if (i === 0 || i === n - 1 || i % stepMod === 0) {
          ctx.fillText('R' + (i + 1), xAt(i), H - 10);
        }
      });

      // 前后半程均值对比线
      if (n >= 2) {
        var mid = Math.floor(n / 2);
        var h1 = history.slice(0, mid), h2 = history.slice(mid);
        var avg = function (arr) { return arr.reduce(function (a, b) { return a + b; }, 0) / arr.length; };
        var m1 = avg(h1), m2 = avg(h2);
        var splitX = (xAt(mid - 1) + xAt(mid)) / 2;
        ctx.save(); ctx.setLineDash([5, 3]); ctx.lineWidth = 1.6;
        ctx.strokeStyle = '#94a3b8';
        ctx.beginPath(); ctx.moveTo(pL, yAt(m1)); ctx.lineTo(splitX, yAt(m1)); ctx.stroke();
        ctx.strokeStyle = '#0f2a4a';
        ctx.beginPath(); ctx.moveTo(splitX, yAt(m2)); ctx.lineTo(pL + pw, yAt(m2)); ctx.stroke();
        ctx.restore();
        drawTag(ctx, pL + 4, pT + 10,
            '前半均值 ' + m1.toFixed(2), 'rgba(226,232,240,0.94)', '#334155', 'left');
        drawTag(ctx, pL + pw - 4, pT + 10,
            '后半均值 ' + m2.toFixed(2), 'rgba(15,42,74,0.9)', '#ffffff', 'right');
      }

      // 填充区域
      if (n > 1) {
        var grad = ctx.createLinearGradient(0, pT, 0, pT + ph);
        grad.addColorStop(0, 'rgba(13, 148, 136, 0.22)');
        grad.addColorStop(1, 'rgba(13, 148, 136, 0.01)');
        ctx.fillStyle = grad;
        ctx.beginPath();
        ctx.moveTo(xAt(0), pT + ph);
        history.forEach(function (r, i) { ctx.lineTo(xAt(i), yAt(r)); });
        ctx.lineTo(xAt(n - 1), pT + ph);
        ctx.closePath();
        ctx.fill();
      }
      // 折线与白色描边圆点
      ctx.save();
      ctx.strokeStyle = '#0d9488'; ctx.lineWidth = 2.4;
      ctx.lineJoin = 'round'; ctx.lineCap = 'round';
      ctx.beginPath();
      history.forEach(function (r, i) {
        var x = xAt(i), y = yAt(r);
        if (i === 0) { ctx.moveTo(x, y); } else { ctx.lineTo(x, y); }
      });
      ctx.stroke();
      history.forEach(function (r, i) {
        var x = xAt(i), y = yAt(r);
        ctx.fillStyle = '#ffffff';
        ctx.beginPath(); ctx.arc(x, y, 5.0, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = '#0d9488';
        ctx.beginPath(); ctx.arc(x, y, 3.6, 0, Math.PI * 2); ctx.fill();
      });
      ctx.restore();
    };
    return { node: card, draw: draw };
  };
  var buildActionCard = function (seq, levels) {
    var card = document.createElement('div'); card.className = 'rla-chart-card';
    var h3 = document.createElement('h3'); h3.textContent = '末轮动作序列轨迹（action_sequence → JSR dB）'; card.appendChild(h3);
    var leg = document.createElement('div'); leg.className = 'rla-legend';
    [
      ['#0d9488', '低干扰区 (<10 dB)'],
      ['#e11d48', '悬崖失效区 (>=10 dB)']
    ].forEach(function (item) {
      var sp = document.createElement('span'); sp.className = 'rla-legend-item';
      var dot = document.createElement('span'); dot.className = 'rla-dot'; dot.style.background = item[0];
      sp.appendChild(dot); sp.appendChild(document.createTextNode(item[1]));
      leg.appendChild(sp);
    });
    card.appendChild(leg);
    var canvas = document.createElement('canvas');
    canvas.className = 'rla-canvas'; canvas.style.height = CHART_H + 'px';
    card.appendChild(canvas);

    var draw = function () {
      var st = setupCanvas(canvas, card);
      var ctx = st.ctx, W = st.W, H = st.H;
      if (!ctx || !seq || !seq.length) { return; }
      var pL = 54, pR = 18, pT = 22, pB = 30;
      var pw = W - pL - pR, ph = H - pT - pB;
      var ladder = (levels && levels.length) ? levels : JS_LEVELS;
      var n = seq.length;
      var span = Math.max(1, ladder.length - 1);
      var xAt = function (i) { return n === 1 ? (pL + pw / 2) : (pL + (i / (n - 1)) * pw); };
      var yIdx = function (idx) { return pT + ph - (Math.max(0, Math.min(span, idx)) / span) * ph; };

      ctx.clearRect(0, 0, W, H);
      ctx.fillStyle = '#f8fafc'; ctx.fillRect(pL, pT, pw, ph);

      var cliffAt = -1;
      ladder.forEach(function (db, idx) { if (cliffAt < 0 && db >= 10) { cliffAt = idx; } });
      if (cliffAt >= 0) {
        var yCliff = yIdx(cliffAt);
        ctx.fillStyle = 'rgba(225, 29, 72, 0.08)';
        ctx.fillRect(pL, pT, pw, Math.max(0, yCliff - pT));
        ctx.save();
        ctx.strokeStyle = '#e11d48'; ctx.setLineDash([5, 3]); ctx.lineWidth = 1.4;
        ctx.beginPath(); ctx.moveTo(pL, yCliff); ctx.lineTo(pL + pw, yCliff); ctx.stroke();
        ctx.restore();
        drawTag(ctx, pL + pw - 4, pT + 11, '悬崖阈值 +10 dB', 'rgba(254,226,226,0.92)', '#991b1b', 'right');
      }

      ctx.font = '11px ' + FONT;
      ladder.forEach(function (db, idx) {
        var y = Math.round(yIdx(idx)) + 0.5;
        ctx.save();
        ctx.strokeStyle = idx === 0 ? '#cbd5e1' : '#e2e8f0'; ctx.lineWidth = 1;
        if (idx > 0) { ctx.setLineDash([4, 4]); }
        ctx.beginPath(); ctx.moveTo(pL, y); ctx.lineTo(pL + pw, y); ctx.stroke();
        ctx.restore();
        ctx.fillStyle = db >= 10 ? '#be123c' : '#64748b'; ctx.textAlign = 'right';
        ctx.fillText(fmtDb(db), pL - 7, y + 4);
      });

      ctx.fillStyle = '#64748b'; ctx.textAlign = 'center';
      seq.forEach(function (_, i) { ctx.fillText('步' + (i + 1), xAt(i), H - 10); });

      ctx.save();
      ctx.strokeStyle = '#0f2a4a'; ctx.lineWidth = 2.2;
      ctx.lineJoin = 'round'; ctx.lineCap = 'round';
      ctx.beginPath();
      seq.forEach(function (idx, i) {
        var x = xAt(i), y = yIdx(idx);
        if (i === 0) { ctx.moveTo(x, y); } else { ctx.lineTo(x, y); }
      });
      ctx.stroke();
      seq.forEach(function (idx, i) {
        var x = xAt(i), y = yIdx(idx);
        ctx.fillStyle = '#ffffff';
        ctx.beginPath(); ctx.arc(x, y, 5.6, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = ladder[idx] >= 10 ? '#e11d48' : '#0d9488';
        ctx.beginPath(); ctx.arc(x, y, 4.1, 0, Math.PI * 2); ctx.fill();
      });
      ctx.restore();
    };
    return { node: card, draw: draw };
  };
  var render = function (data) {
    if (resizeObs) { resizeObs.disconnect(); resizeObs = null; }
    mount.textContent = '';
    var badge = document.createElement('p');
    badge.className = data.fallback_used ? 'rla-badge-fb' : 'rla-badge-ok';
    badge.textContent = data.fallback_used
        ? '未收敛 → 已安全回退固定策略（policy=' + data.policy + '）'
        : '已收敛（policy=' + data.policy + '，末半程平均回报改善）';
    mount.appendChild(badge);
    if (data.fallback_note) {
      var fb = document.createElement('p');
      fb.className = 'rl-fallback-note';
      fb.textContent = data.fallback_note;
      mount.appendChild(fb);
    }
    var metrics = document.createElement('div'); metrics.className = 'rla-metrics';
    metrics.appendChild(makeMetric(String(data.rounds) + ' 轮', '训练轮数 (rounds)'));
    metrics.appendChild(makeMetric(String(data.action_space) + ' 档', 'JSR 离散动作空间'));
    metrics.appendChild(makeMetric(String(data.n_states), '已探索 Q 表状态数'));
    metrics.appendChild(makeMetric(Number(data.final_reward_mean).toFixed(4), '末半程平均回报'));
    metrics.appendChild(makeMetric(data.policy === 'ql_table' ? 'Q-learning' : '固定回退', '生效策略口径'));
    mount.appendChild(metrics);

    var charts = document.createElement('div'); charts.className = 'rla-charts';
    var c1 = buildRewardCard(data.reward_history || []);
    var c2 = buildActionCard(data.action_sequence || [], data.levels);
    charts.appendChild(c1.node);
    charts.appendChild(c2.node);
    mount.appendChild(charts);
    c1.draw();
    c2.draw();
    if (typeof ResizeObserver === 'function') {
      resizeObs = new ResizeObserver(function () { c1.draw(); c2.draw(); });
      resizeObs.observe(charts);
    }

    var ladder = (data.levels && data.levels.length) ? data.levels : JS_LEVELS;
    var seqText = (data.action_sequence || []).map(function (idx) {
      var db = ladder[idx];
      return idx + (typeof db === 'number' ? ' (' + fmtDb(db) + ')' : '');
    }).join(' → ') || '（无）';
    var seqPre = document.createElement('pre'); seqPre.className = 'rla-seq';
    seqPre.textContent = '末轮动作序列（索引 → 物理 JSR）：' + seqText;
    mount.appendChild(seqPre);

    if (data.fallback_used && (data.fallback_plan || []).length) {
      var h3 = document.createElement('h3'); h3.textContent = '固定策略回退动作表（fallback_plan）'; mount.appendChild(h3);
      mount.appendChild(makeTable(['step', 'target_db', 'action', 'style'],
        (data.fallback_plan || []).map(function (act) {
          return [act.step, act.target_db, act.action, act.style];
        })));
    }
    var note = document.createElement('p'); note.className = 'rla-status';
    note.textContent = data.note || ''; mount.appendChild(note);
  };
  var execute = function (roundsVal) {
    var body = {};
    if (roundsVal !== null && roundsVal !== undefined && String(roundsVal).trim() !== '') {
      var n = Number(roundsVal);
      if (!Number.isInteger(n) || n < 1) { say('轮数必须为正整数（1-64）', true); return; }
      body.rounds = n;
    }
    var levels = selectedLevels();
    if (levels.length < 2) { say('至少勾选 2 个干信比档。', true); return; }
    body.levels = levels;
    say('sim 小闭环冒烟中……（POST /api/demo/rl）');
    fetch('/api/demo/rl', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    }).then(function (resp) {
      if (!resp.ok) {
        return resp.json().catch(function () { return null; }).then(function (errBody) {
          throw new Error(detailText(resp.status, errBody));
        });
      }
      return resp.json();
    }).then(function (data) {
      render(data);
      say('冒烟完成：' + data.rounds + ' 轮，policy=' + data.policy +
          '，converged=' + data.converged + '，末半程均值 ' + Number(data.final_reward_mean).toFixed(4));
    }).catch(function (err) { say('RL 演示失败: ' + err.message, true); });
  };
  runBtn.addEventListener('click', function () { execute(roundsInput.value); });
  if (section) {
    section.querySelectorAll('button.rla-preset').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var r = btn.getAttribute('data-rounds') || '8';
        roundsInput.value = r;
        execute(r);
      });
    });
  }
})();
</script>
</section>
"""
