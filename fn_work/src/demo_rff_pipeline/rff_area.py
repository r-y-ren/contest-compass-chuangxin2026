"""仪表页 RFF 管道演示页区：instruments 页注入的纯静态资产（HTML+内联 JS）——
重写规约与签名意图详见 fn_docs/responsibility.md（R74 RFF 管道演示页区）。

产出口径（R74，纯静态资产，原生 fetch 自足，不依赖页面 Vue 实例——沿用
R70-R73 的 serve_console 缺省装配注入模式）：

- 「运行 smoke」按钮 → POST ``/api/demo/rff``（body 可空——小样本固定参数，
  同步演示秒级回）；
- 横向四阶段流水线进度条（取数→谱特征→分组 CV→部署模拟，保留 RFF_STAGE_CLASS=
  'rff-stage-row' 阶段表）+ 防泄漏体检徽章 + 混淆矩阵热力图 + HiDPI 自适应
  逐折准确率柱图 Canvas + 产物清单（model/evaluation/deployment 行）；macro_f1/
  参数量/latency_note 缺位申报如实回显；
- 数据不足拒跑（400 TrainError 原文）→拒跑提示原样上屏并给出操作引导（不静默）；
- R118：提交非 ok（400 {'detail': {'field','error'}}）读响应体解析 detail
  （str 或 {field,error} dict 两形态）服务端原文上屏错误行；解析失败兜底
  HTTP 状态码；
- 零外链：仅同源相对路径 fetch（/api/demo/rff）。
"""

#: 阶段进度条目 class（页区协作锚点；模板内字面引用与此常量同值）。
RFF_STAGE_CLASS = "rff-stage-row"


def build_rff_pipeline_area() -> str:
    """仪表页 RFF 管道演示页区（纯静态资产 str，serve_console 缺省装配注入）。"""
    return _BLOCK_TEMPLATE


#: 区块模板（纯静态，无令牌注入——演示数据运行期 fetch；r 前缀保 JS 原样）。
_BLOCK_TEMPLATE = r"""<section id="rff-pipeline-area" aria-label="RFF 管道演示（smoke）">
<style>
#rff-pipeline-area { margin: 0 0 14px; padding: 16px 18px 16px; border: 1px solid #dce4f0; border-top: 3px solid #0d9488; border-radius: 10px; background: #fff; }
#rff-pipeline-area .rfa-kicker { margin: 0; font-size: 12px; font-weight: 700; letter-spacing: 0.04em; color: #0f766e; }
#rff-pipeline-area h2 { font-size: 18px; color: #0f2a4a; margin: 2px 0 6px; line-height: 1.3; }
#rff-pipeline-area h3 { font-size: 14px; color: #0f2a4a; margin: 12px 0 6px; }
#rff-pipeline-area .rfa-lead { color: #475569; font-size: 13px; line-height: 1.5; margin: 0 0 10px; max-width: 84ch; }
#rff-pipeline-area .rfa-status { color: #64748b; font-size: 13px; margin: 6px 0 8px; overflow-wrap: anywhere; }
#rff-pipeline-area .rfa-error { margin: 8px 0; padding: 10px 12px; border-radius: 8px; border: 1px solid #fecaca; background: #fef2f2; color: #b91c1c; font-size: 13px; font-weight: 600; overflow-wrap: anywhere; }
#rff-pipeline-area .rfa-tip { margin: 8px 0; padding: 8px 12px; border-radius: 8px; border: 1px solid #cbd5e1; background: #f8fafc; color: #334155; font-size: 12.5px; line-height: 1.5; }
#rff-pipeline-area .rfa-controls { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; padding: 10px 12px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; }
#rff-pipeline-area select { padding: 6px 8px; border: 1px solid #cbd5e1; border-radius: 6px; font-size: 13px; background: #fff; color: #0f2a4a; max-width: 100%; }
#rff-pipeline-area .rfa-styles { display: flex; flex-wrap: wrap; gap: 8px 14px; margin: 8px 0 4px; }
#rff-pipeline-area .rfa-styles label, #rff-pipeline-area .rfa-controls label { font-size: 12.5px; color: #0f2a4a; font-weight: 650; }
#rff-pipeline-area .rfa-hint { margin: 0 0 8px; color: #64748b; font-size: 12px; line-height: 1.45; }
#rff-pipeline-area button { margin: 0; padding: 7px 16px; border: none; border-radius: 6px; background: #0d9488; color: #fff; font-weight: 700; cursor: pointer; font-size: 13px; }
#rff-pipeline-area button:hover { background: #0f766e; }
#rff-pipeline-area .rfa-stepper { display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap: 10px; margin: 10px 0; }
#rff-pipeline-area .rfa-step-card { padding: 10px 12px; border: 1px solid #99f6e4; border-radius: 8px; background: #f0fdfa; }
#rff-pipeline-area .rfa-step-head { display: flex; justify-content: space-between; align-items: center; gap: 6px; margin-bottom: 4px; }
#rff-pipeline-area .rfa-step-head b { color: #0f2a4a; font-size: 13px; }
#rff-pipeline-area .rfa-step-ok { padding: 1px 7px; border-radius: 999px; font-size: 11px; font-weight: 700; background: #dcfce7; color: #166534; }
#rff-pipeline-area .rfa-step-card p { margin: 0; font-size: 12px; color: #334155; line-height: 1.45; }
#rff-pipeline-area .rfa-metrics { display: grid; grid-template-columns: repeat(auto-fit, minmax(145px, 1fr)); gap: 8px; margin: 10px 0; }
#rff-pipeline-area .rfa-metric { padding: 8px 10px; border-radius: 8px; border: 1px solid #e2e8f0; background: #f8fafc; }
#rff-pipeline-area .rfa-metric b { display: block; color: #0f2a4a; font-size: 17px; font-variant-numeric: tabular-nums; }
#rff-pipeline-area .rfa-metric span { color: #64748b; font-size: 12px; }
#rff-pipeline-area .rfa-badges { display: flex; flex-wrap: wrap; gap: 8px; margin: 8px 0 12px; }
#rff-pipeline-area .rfa-pill { padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 700; }
#rff-pipeline-area .rfa-pill.ok { background: #dcfce7; color: #166534; }
#rff-pipeline-area .rfa-pill.warn { background: #fef3c7; color: #92400e; }
#rff-pipeline-area .rfa-pill.bad { background: #fee2e2; color: #991b1b; }
#rff-pipeline-area .rfa-eval-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 12px; margin: 8px 0; }
#rff-pipeline-area .rfa-panel { padding: 12px 14px; border: 1px solid #dce4f0; border-radius: 8px; background: #ffffff; overflow-x: auto; }
#rff-pipeline-area table.rfa-cm { border-collapse: collapse; font-size: 12.5px; width: 100%; text-align: center; border-radius: 6px; overflow: hidden; }
#rff-pipeline-area table.rfa-cm th, #rff-pipeline-area table.rfa-cm td { border: 1px solid #cbd5e1; padding: 8px 10px; }
#rff-pipeline-area table.rfa-cm th { background: #f8fafc; color: #0f2a4a; font-weight: 700; }
#rff-pipeline-area canvas.rfa-canvas { width: 100%; height: 220px; display: block; border-radius: 6px; }
#rff-pipeline-area table.rfa-table { border-collapse: collapse; font-size: 12.5px; margin: 8px 0; width: 100%; }
#rff-pipeline-area table.rfa-table th, #rff-pipeline-area table.rfa-table td { border: 1px solid #e2e8f0; padding: 5px 8px; text-align: left; }
#rff-pipeline-area table.rfa-table th { background: #f8fafc; color: #0f2a4a; }
#rff-pipeline-area tr.rff-stage-row td:first-child { white-space: nowrap; font-weight: 600; }
</style>
<p class="rfa-kicker">二期扩展 · 射频指纹识别</p>
<h2>射频指纹识别（RFF）管道演示</h2>
<p class="rfa-lead">读取运行录音索引（SigMF），依次执行<strong>取数检索 → STFT 平均谱特征 → 按运行批次分组防泄漏交叉验证 → 最近质心本地部署模拟</strong>。样本不足或类别不足 2 类时按口径如实拒跑。</p>
<div class="rfa-controls">
  <label for="rfa-folder">训练库</label>
  <select id="rfa-folder"><option value="">默认运行库</option></select>
  <button type="button" id="rfa-run-btn">运行 smoke</button>
  <span style="font-size:12.5px;color:#64748b;">固定小样本参数（nfft=128，min_samples=4，k=3 折防泄漏 CV）</span>
</div>
<div class="rfa-styles" id="rfa-styles"></div>
<p class="rfa-hint">勾选本次参加训练的干扰样式。目录只列出运行库本身，以及其中带 dataset-index.json 的子目录。至少保留 2 类。</p>
<p class="rfa-status" id="rfa-status">验证取数 → 谱特征 → 分组 CV → 部署模拟全链路四阶段流水线（数据不足如实拒跑）。</p>
<div id="rfa-result"></div>
<script>
(function () {
  var mount = document.getElementById('rfa-result');
  var statusLine = document.getElementById('rfa-status');
  var runBtn = document.getElementById('rfa-run-btn');
  var folderSelect = document.getElementById('rfa-folder');
  var styleBox = document.getElementById('rfa-styles');
  if (!mount || !runBtn) { return; }
  var resizeObs = null;
  var CHART_H = 220;
  var FONT = '"Noto Sans CJK SC", "Microsoft YaHei", system-ui, -apple-system, sans-serif';
  var STAGE_NAMES = {
    fetch: '1. 数据检索 (fetch)',
    features: '2. STFT 谱特征 (features)',
    grouped_cv: '3. 分组防泄漏评测 (grouped_cv)',
    deploy: '4. 本地推理部署 (deploy)'
  };
  var say = function (text, isError) {
    if (!statusLine) { return; }
    statusLine.textContent = text;
    statusLine.className = isError ? 'rfa-error' : 'rfa-status';
  };
  // R118：非 ok 响应体 detail 透出——AppError→400 JSON {'detail': {'field',
  // 'error'}}，detail 也可能是 str；逐层解析取服务端原文，解析失败兜底
  // 'HTTP <status>'。
  var detailText = function (status, body) {
    var detail = body ? body.detail : null;
    if (typeof detail === 'string' && detail) { return { text: detail, hasDetail: true }; }
    if (detail && typeof detail === 'object') {
      var msg = detail.error || detail.message;
      if (typeof msg === 'string' && msg) {
        return { text: (detail.field ? '[' + detail.field + '] ' : '') + msg, hasDetail: true };
      }
    }
    return { text: 'HTTP ' + status, hasDetail: false };
  };
  var makeTable = function (headers, rows, rowClass) {
    var table = document.createElement('table');
    table.className = 'rfa-table';
    var thead = document.createElement('tr');
    headers.forEach(function (h) {
      var th = document.createElement('th'); th.textContent = h; thead.appendChild(th);
    });
    table.appendChild(thead);
    rows.forEach(function (row) {
      var tr = document.createElement('tr');
      if (rowClass) { tr.className = rowClass; }
      row.forEach(function (cell) {
        var td = document.createElement('td'); td.textContent = String(cell); tr.appendChild(td);
      });
      table.appendChild(tr);
    });
    return table;
  };
  var makeMetric = function (val, label) {
    var d = document.createElement('div'); d.className = 'rfa-metric';
    var b = document.createElement('b'); b.textContent = val; d.appendChild(b);
    var s = document.createElement('span'); s.textContent = label; d.appendChild(s);
    return d;
  };
  var drawConfusion = function (cm) {
    var panel = document.createElement('div'); panel.className = 'rfa-panel';
    var h3 = document.createElement('h3'); h3.style.marginTop = '0';
    h3.textContent = '分组交叉验证混淆矩阵（行=真实，列=预测）';
    panel.appendChild(h3);
    if (!cm || !cm.labels || !cm.matrix || !cm.labels.length) {
      var empty = document.createElement('p'); empty.className = 'rfa-status'; empty.textContent = '无混淆矩阵数据。';
      panel.appendChild(empty); return panel;
    }
    var maxVal = 1;
    cm.matrix.forEach(function (row) { row.forEach(function (v) { if (v > maxVal) { maxVal = v; } }); });
    var table = document.createElement('table'); table.className = 'rfa-cm';
    var headTr = document.createElement('tr');
    var corner = document.createElement('th'); corner.textContent = '真实 \\ 预测'; headTr.appendChild(corner);
    cm.labels.forEach(function (lbl) {
      var th = document.createElement('th'); th.textContent = lbl; headTr.appendChild(th);
    });
    table.appendChild(headTr);
    cm.matrix.forEach(function (row, ri) {
      var tr = document.createElement('tr');
      var rth = document.createElement('th'); rth.textContent = cm.labels[ri] || String(ri); tr.appendChild(rth);
      row.forEach(function (val, ci) {
        var td = document.createElement('td');
        td.textContent = String(val);
        var ratio = maxVal ? (val / maxVal) : 0;
        if (ri === ci) {
          td.style.background = 'rgba(13, 148, 136, ' + (0.14 + ratio * 0.44).toFixed(2) + ')';
          td.style.fontWeight = '700';
          td.style.color = '#0f2a4a';
        } else if (val > 0) {
          td.style.background = 'rgba(225, 29, 72, ' + (0.12 + ratio * 0.36).toFixed(2) + ')';
          td.style.fontWeight = '700';
          td.style.color = '#991b1b';
        } else {
          td.style.color = '#94a3b8';
        }
        tr.appendChild(td);
      });
      table.appendChild(tr);
    });
    panel.appendChild(table);
    return panel;
  };
  var buildFoldCard = function (folds) {
    var panel = document.createElement('div'); panel.className = 'rfa-panel';
    var h3 = document.createElement('h3'); h3.style.marginTop = '0';
    h3.textContent = '逐折准确率（按运行批次分组防泄漏）';
    panel.appendChild(h3);
    var canvas = document.createElement('canvas');
    canvas.className = 'rfa-canvas'; canvas.style.height = CHART_H + 'px';
    panel.appendChild(canvas);

    var draw = function () {
      var rect = canvas.getBoundingClientRect();
      var W = Math.max(320, Math.floor(rect.width || panel.clientWidth - 28 || 460));
      var H = CHART_H;
      var dpr = Math.min(window.devicePixelRatio || 1, 3);
      canvas.width = Math.round(W * dpr);
      canvas.height = Math.round(H * dpr);
      var ctx = canvas.getContext('2d');
      if (!ctx || !folds || !folds.length) { return; }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      var pL = 46, pR = 68, pT = 26, pB = 42;
      var pw = W - pL - pR, ph = H - pT - pB;
      ctx.clearRect(0, 0, W, H);
      ctx.fillStyle = '#f8fafc'; ctx.fillRect(pL, pT, pw, ph);

      ctx.font = '11px ' + FONT;
      [0, 0.25, 0.5, 0.75, 1.0].forEach(function (v) {
        var y = Math.round(pT + ph - v * ph) + 0.5;
        ctx.save();
        ctx.strokeStyle = v === 0 ? '#cbd5e1' : '#e2e8f0'; ctx.lineWidth = 1;
        if (v > 0) { ctx.setLineDash([4, 4]); }
        ctx.beginPath(); ctx.moveTo(pL, y); ctx.lineTo(pL + pw, y); ctx.stroke();
        ctx.restore();
        ctx.fillStyle = '#64748b'; ctx.textAlign = 'right';
        ctx.fillText(Math.round(v * 100) + '%', pL - 7, y + 4);
      });

      var n = folds.length;
      var slot = pw / n;
      var bw = Math.min(54, Math.max(20, slot * 0.48));
      folds.forEach(function (f, i) {
        var acc = Math.max(0, Math.min(1, Number(f.accuracy) || 0));
        var bh = acc * ph;
        var x = pL + slot * i + (slot - bw) / 2;
        var y = pT + ph - bh;
        var grad = ctx.createLinearGradient(0, y, 0, pT + ph);
        if (acc >= 0.85) {
          grad.addColorStop(0, '#14b8a6');
          grad.addColorStop(1, '#0d9488');
        } else {
          grad.addColorStop(0, '#fbbf24');
          grad.addColorStop(1, '#d97706');
        }
        ctx.fillStyle = grad;
        ctx.beginPath();
        if (typeof ctx.roundRect === 'function') {
          ctx.roundRect(x, y, bw, bh, [5, 5, 0, 0]);
        } else {
          ctx.rect(x, y, bw, bh);
        }
        ctx.fill();

        ctx.fillStyle = '#0f2a4a'; ctx.font = '700 11.5px ' + FONT; ctx.textAlign = 'center';
        ctx.fillText((acc * 100).toFixed(0) + '%', x + bw / 2, y - 6);

        ctx.fillStyle = '#334155'; ctx.font = '600 11px ' + FONT;
        ctx.fillText('Fold ' + (f.fold !== undefined ? f.fold : (i + 1)), x + bw / 2, H - 22);
        ctx.fillStyle = '#64748b'; ctx.font = '10.5px ' + FONT;
        ctx.fillText('测试 ' + (f.n_test || 0) + ' / 训练 ' + (f.n_train || 0), x + bw / 2, H - 7);
      });

      // 0.85 目标线画在柱图之上并把标签放到右侧留白区
      var yTgt = pT + ph - 0.85 * ph;
      ctx.save();
      ctx.strokeStyle = '#0f2a4a'; ctx.setLineDash([5, 3]); ctx.lineWidth = 1.4;
      ctx.beginPath(); ctx.moveTo(pL, yTgt); ctx.lineTo(pL + pw, yTgt); ctx.stroke();
      ctx.font = '600 10.5px ' + FONT;
      var lbl = '目标 85%';
      var lw = ctx.measureText(lbl).width + 10;
      ctx.fillStyle = 'rgba(15, 42, 74, 0.9)';
      if (typeof ctx.roundRect === 'function') {
        ctx.beginPath(); ctx.roundRect(pL + pw + 6, yTgt - 9, lw, 18, 4); ctx.fill();
      } else {
        ctx.fillRect(pL + pw + 6, yTgt - 9, lw, 18);
      }
      ctx.fillStyle = '#ffffff'; ctx.textAlign = 'left';
      ctx.fillText(lbl, pL + pw + 11, yTgt + 3.5);
      ctx.restore();
    };
    return { node: panel, draw: draw };
  };
  var render = function (data) {
    if (resizeObs) { resizeObs.disconnect(); resizeObs = null; }
    mount.textContent = '';
    var ev = data.evaluation || {};
    var meta = data.model_meta || {};
    var stages = data.stages || [];

    // 1. 流水线步进卡
    var h3s = document.createElement('h3'); h3s.textContent = '阶段进度（' + data.stage_progress + '）'; mount.appendChild(h3s);
    var stepper = document.createElement('div'); stepper.className = 'rfa-stepper';
    stages.forEach(function (s) {
      var card = document.createElement('div'); card.className = 'rfa-step-card';
      var head = document.createElement('div'); head.className = 'rfa-step-head';
      var b = document.createElement('b'); b.textContent = STAGE_NAMES[s.stage] || s.stage;
      var badge = document.createElement('span'); badge.className = 'rfa-step-ok'; badge.textContent = s.status;
      head.appendChild(b); head.appendChild(badge); card.appendChild(head);
      var p = document.createElement('p'); p.textContent = s.detail; card.appendChild(p);
      stepper.appendChild(card);
    });
    mount.appendChild(stepper);

    // 2. KPI 指标与防泄漏体检
    var metrics = document.createElement('div'); metrics.className = 'rfa-metrics';
    metrics.appendChild(makeMetric(ev.macro_f1 !== undefined ? Number(ev.macro_f1).toFixed(4) : '—', 'Macro-F1'));
    metrics.appendChild(makeMetric(String(data.n_samples) + ' / 跳 ' + String(data.skipped), '有效样本 / 跳段'));
    metrics.appendChild(makeMetric(String(meta.n_centroids || 0) + ' 类', '覆盖调制样式'));
    metrics.appendChild(makeMetric(String(meta.n_params || 0), '质心参数量'));
    metrics.appendChild(makeMetric(String(ev.effective_k || (ev.per_fold || []).length || '—') + ' 折', '实际分组折数'));
    mount.appendChild(metrics);

    var badges = document.createElement('div'); badges.className = 'rfa-badges';
    var addPill = function (cls, text) {
      var p = document.createElement('span'); p.className = 'rfa-pill ' + cls; p.textContent = text;
      badges.appendChild(p);
    };
    addPill(ev.leak_suspect ? 'bad' : 'ok', ev.leak_suspect ? '存在段级泄漏嫌疑 (leak_suspect)' : '防泄漏自检通过 (无泄漏嫌疑)');
    addPill(ev.fold_class_starvation ? 'warn' : 'ok', ev.fold_class_starvation ? '存在折内类饥饿' : '各折类别覆盖完整');
    addPill(ev.below_target ? 'warn' : 'ok', ev.below_target ? 'Macro-F1 低于 0.85 目标线' : 'Macro-F1 达到 0.85 目标');
    mount.appendChild(badges);

    // 3. 混淆矩阵 + 逐折柱图
    var evalGrid = document.createElement('div'); evalGrid.className = 'rfa-eval-grid';
    evalGrid.appendChild(drawConfusion(ev.confusion));
    var foldCtrl = buildFoldCard(ev.per_fold || []);
    evalGrid.appendChild(foldCtrl.node);
    mount.appendChild(evalGrid);
    foldCtrl.draw();
    if (typeof ResizeObserver === 'function') {
      resizeObs = new ResizeObserver(function () { foldCtrl.draw(); });
      resizeObs.observe(evalGrid);
    }

    // 4. 保留表格形式阶段明细与产物清单
    var h3 = document.createElement('h3'); h3.textContent = '阶段明细表'; mount.appendChild(h3);
    mount.appendChild(makeTable(['阶段', '状态', '明细'],
      stages.map(function (s) { return [s.stage, s.status, s.detail]; }),
      'rff-stage-row'));

    h3 = document.createElement('h3'); h3.textContent = '产物清单'; mount.appendChild(h3);
    mount.appendChild(makeTable(['产物', '类型', '明细'],
      (data.artifacts || []).map(function (a) {
        if (a.name === 'model') {
          return [a.name, a.kind, 'labels=' + (a.labels || []).join('/') + '，参数量 ' + a.n_params];
        }
        if (a.name === 'evaluation') {
          return [a.name, a.kind, 'macro_f1=' + a.macro_f1 + '，折数 ' + a.n_folds];
        }
        return [a.name, a.kind, 'endpoint=' + a.endpoint + '，latency_note=' + a.latency_note];
      })));

    var note = document.createElement('p'); note.className = 'rfa-status';
    note.textContent = data.note || ''; mount.appendChild(note);
  };
  var paintStyles = function (styles) {
    if (!styleBox) { return; }
    styleBox.textContent = '';
    (styles || []).forEach(function (item) {
      var label = document.createElement('label');
      var input = document.createElement('input');
      input.type = 'checkbox';
      input.value = item.name;
      input.checked = true;
      label.appendChild(input);
      label.appendChild(document.createTextNode(' ' + item.name + '（' + item.count + '）'));
      styleBox.appendChild(label);
    });
  };
  var loadOptions = function (folderId) {
    var query = folderId ? ('?folder=' + encodeURIComponent(folderId)) : '';
    fetch('/api/demo/rff/options' + query).then(function (resp) {
      if (!resp.ok) { throw new Error('HTTP ' + resp.status); }
      return resp.json();
    }).then(function (data) {
      if (folderSelect && !folderId) {
        folderSelect.textContent = '';
        (data.folders || []).forEach(function (folder) {
          var option = document.createElement('option');
          option.value = folder.id || '';
          option.textContent = folder.label || folder.id || '默认运行库';
          folderSelect.appendChild(option);
        });
      }
      paintStyles(data.styles || []);
    }).catch(function () {
      paintStyles([
        { name: 'tone', count: 0 }, { name: 'sweep', count: 0 },
        { name: 'chirp', count: 0 }, { name: 'bandlimited_noise', count: 0 },
        { name: 'partial_band', count: 0 }, { name: 'pulse', count: 0 }
      ]);
    });
  };
  if (folderSelect) {
    folderSelect.addEventListener('change', function () { loadOptions(folderSelect.value); });
  }
  loadOptions('');
  var run = function () {
    var styles = [];
    if (styleBox) {
      styleBox.querySelectorAll('input[type="checkbox"]:checked').forEach(function (input) {
        styles.push(input.value);
      });
    }
    if (styles.length < 2) { say('至少勾选 2 类干扰样式。', true); return; }
    var body = { styles: styles };
    if (folderSelect && folderSelect.value) { body.folder = folderSelect.value; }
    say('管道 smoke 运行中……（POST /api/demo/rff）');
    fetch('/api/demo/rff', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    }).then(function (resp) {
      if (!resp.ok) {
        // R118：读响应体取 detail 原文（str 或 {field,error} dict）上屏；体
        // 不可读兜底 HTTP 状态——不再 JSON.stringify（整串 JSON 包裹噪声大、无 [field] 前缀）。
        return resp.json().catch(function () { return null; }).then(function (body) {
          var info = detailText(resp.status, body);
          var err = new Error(info.text);
          err.detailShown = info.hasDetail;
          throw err;
        });
      }
      return resp.json();
    }).then(function (data) {
      render(data);
      say('smoke 完成（有效样本 ' + data.n_samples + '，跳段 ' + data.skipped +
          '，macro_f1=' + data.evaluation.macro_f1 + '）——部署时延为缺位申报（simulated）。');
    }).catch(function (err) {
      mount.textContent = '';
      var tip = document.createElement('div'); tip.className = 'rfa-tip';
      tip.textContent = '前置条件提示：RFF 分组防泄漏评估要求录音库中至少包含 2 种以上不同样式、跨多次运行录制的有效 SigMF IQ 样本（>=4 段）。可先在「运行」页勾选录制跑通不同样式，再到「数据」页重建索引后重试。';
      mount.appendChild(tip);
      say(err.detailShown ? err.message : ('管道 smoke 拒跑: ' + err.message + '（样本或类别不足）'), true);
    });
  };
  runBtn.addEventListener('click', run);
})();
</script>
</section>
"""
