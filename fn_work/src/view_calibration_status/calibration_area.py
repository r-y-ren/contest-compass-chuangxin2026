"""仪表页标定看板区：instruments 页的纯静态资产（HTML+内联 JS）。

产出口径（R70，原生 fetch 自足，不依赖页面 Vue 实例）：

- 只读标定表：载入即 GET ``/api/calibration``，按目录里的文件给每张表一张卡
  （在表并写出条目数 / 空表 / 缺失 / 读不出）。约定五表始终占位：增益、
  自泄漏、链路损耗、天线补偿、相对增益；目录里另有的 ``*.json`` 接在后面。
  不预写测量数字；
- 「脚本规则检查」按钮 → GET ``/api/calibration?demo=1``：写好的规则只在临时
  目录里核对增益表三条分支，不跑场景，不写入 ``fn_work/calibrations/``；
- 零外链：仅同源相对路径 fetch（/api/calibration）。
"""

#: 看板表状态卡元素 class（页区协作锚点；模板内字面引用与此常量同值）。
CALIBRATION_CARD_CLASS = "calibration-table-card"


def build_calibration_status_area() -> str:
    """仪表页标定看板区（纯静态资产 str，serve_console 缺省装配注入 instruments 页）。

    Returns:
        ``<section id="calibration-status-area">``+内联 <style>/<script> 的区块
        资产 str。零外链（站内相对路径自足）。
    """
    return _BLOCK_TEMPLATE


#: 区块模板（纯静态，无令牌注入——看板/规则检查数据运行期 fetch；r 前缀保 JS 原样）。
_BLOCK_TEMPLATE = r"""<section id="calibration-status-area" aria-label="系统标定状态">
<style>
#calibration-status-area { display: none !important; margin: 0; padding: 18px 20px; border: 1px solid #dce4f0; border-radius: 10px; background: #fff; }
#calibration-status-area h2 { font-size: 16px; color: #0f2a4a; margin: 0; line-height: 1.35; }
#calibration-status-area .csa-lead { color: #475569; font-size: 13px; line-height: 1.5; margin: 8px 0 4px; max-width: 72ch; }
#calibration-status-area .csa-status { color: #475569; font-size: 13px; margin: 8px 0 12px; overflow-wrap: anywhere; line-height: 1.5; }
#calibration-status-area .csa-error { color: #b91c1c; font-size: 13px; margin: 8px 0 12px; font-weight: 600; overflow-wrap: anywhere; }
#calibration-status-area .csa-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 12px; align-items: stretch; }
#calibration-status-area .calibration-table-card { display: flex; flex-direction: column; min-width: 0; border: 1px solid #dce4f0; border-left-width: 3px; border-left-color: #94a3b8; border-radius: 8px; padding: 12px 14px; background: #fff; }
#calibration-status-area .calibration-table-card.ok { border-left-color: #16a34a; }
#calibration-status-area .calibration-table-card.empty { border-left-color: #64748b; background: #f8fafc; }
#calibration-status-area .calibration-table-card.missing { border-left-color: #94a3b8; background: #f8fafc; }
#calibration-status-area .calibration-table-card.error { border-left-color: #dc2626; background: #fef2f2; }
#calibration-status-area .csa-card-top { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
#calibration-status-area .calibration-table-card h3 { margin: 0; font-size: 15px; line-height: 1.3; color: #0f2a4a; }
#calibration-status-area .calibration-table-card .csa-state { flex: 0 0 auto; padding: 2px 8px; border-radius: 999px; font-size: 12px; font-weight: 700; line-height: 1.4; white-space: nowrap; }
#calibration-status-area .calibration-table-card .csa-state.ok { color: #166534; background: #dcfce7; }
#calibration-status-area .calibration-table-card .csa-state.empty,
#calibration-status-area .calibration-table-card .csa-state.missing { color: #334155; background: #e2e8f0; }
#calibration-status-area .calibration-table-card .csa-state.error { color: #b91c1c; background: #fee2e2; }
#calibration-status-area .csa-what { color: #334155; font-size: 13px; line-height: 1.45; margin: 8px 0 0; }
#calibration-status-area .csa-fact { color: #0f2a4a; font-size: 14px; font-weight: 700; margin: auto 0 0; padding-top: 10px; line-height: 1.4; }
#calibration-status-area .csa-file,
#calibration-status-area .csa-meta { color: #64748b; font-size: 12px; line-height: 1.4; margin: 2px 0 0; overflow-wrap: anywhere; }
#calibration-status-area .csa-rule { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px 16px; margin-top: 14px; padding-top: 12px; border-top: 1px solid #e2e8f0; }
#calibration-status-area .csa-rule-copy { flex: 1 1 240px; min-width: 0; }
#calibration-status-area .csa-rule-title { margin: 0; color: #0f2a4a; font-size: 14px; font-weight: 700; line-height: 1.4; }
#calibration-status-area .csa-hint { color: #475569; font-size: 13px; line-height: 1.5; margin: 4px 0 0; }
#calibration-status-area button { flex: 0 1 auto; max-width: 100%; margin: 0; padding: 8px 14px; border: none; border-radius: 6px; background: #0d9488; color: #fff; font-weight: 700; font-size: 13px; line-height: 1.35; cursor: pointer; text-align: center; }
#calibration-status-area button:disabled { opacity: 0.6; cursor: wait; }
#calibration-status-area #csa-demo { margin: 12px 0 0; padding: 12px 14px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; }
#calibration-status-area .csa-demo-lead { margin: 0 0 8px; color: #0f2a4a; font-size: 13.5px; font-weight: 650; line-height: 1.5; }
#calibration-status-area ol.csa-branches { margin: 0; padding-left: 1.25em; }
#calibration-status-area ol.csa-branches li { margin: 8px 0; font-size: 13px; line-height: 1.45; }
#calibration-status-area .csa-branch-outcome { margin-top: 2px; }
#calibration-status-area #csa-demo pre { margin: 8px 0 0; padding: 8px; background: #fff; border: 1px solid #e2e8f0; border-radius: 6px; font-size: 11.5px; max-height: 220px; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; }
#calibration-status-area #csa-demo summary { cursor: pointer; color: #475569; font-size: 12.5px; }
</style>
<h2>系统标定状态</h2>
<p class="csa-lead">读取 fn_work/calibrations/ 中的标定表，按文件标明已建表、空表、缺失或无法读取。本区为只读，不启动场景。</p>
<p class="csa-status" id="csa-status">正在读取标定表……</p>
<div class="csa-grid" id="csa-grid"></div>
<div class="csa-rule">
  <div class="csa-rule-copy">
    <p class="csa-rule-title">增益表规则核验</p>
    <p class="csa-hint">合成数据演示，只读。于临时目录核验增益表三项规则：可建表、功率非单调则拒用、测点不足则拒用。不启动场景，不写入 fn_work/calibrations/。</p>
  </div>
  <button type="button" id="csa-demo-btn">执行规则核验（不写入 fn_work/calibrations/）</button>
</div>
<div id="csa-demo" hidden></div>
<script>
(function () {
  var grid = document.getElementById('csa-grid');
  var statusLine = document.getElementById('csa-status');
  var demoBtn = document.getElementById('csa-demo-btn');
  var demoBox = document.getElementById('csa-demo');
  if (!grid) { return; }
  var say = function (text, isError) {
    if (!statusLine) { return; }
    statusLine.textContent = text;
    statusLine.className = isError ? 'csa-error' : 'csa-status';
  };
  var pretty = function (value) {
    try { return JSON.stringify(value, null, 1); } catch (err) { return String(value); }
  };
  var CARD_COPY = {
    '增益标定表': {
      title: '增益',
      file: 'gain.json',
      what: '发射端增益档位对应的输出功率（dBm）。'
    },
    '自漏标定表': {
      title: '自泄漏',
      file: 'leakage.json',
      what: '本机发射耦合至接收通道的泄漏量，按频率记录。'
    },
    '链路损耗表（L_link）': {
      title: '链路损耗',
      file: 'link_loss.json',
      what: '线缆与通路损耗（dB）。'
    },
    '天线补偿表（C_ant）': {
      title: '天线补偿',
      file: 'antenna.json',
      what: '天线因子补偿量（dB）。'
    },
    '相对增益标定表': {
      title: '相对增益',
      file: 'relative_gain.json',
      what: '相邻增益档之间的相对差值（dB），非绝对功率。'
    }
  };
  var addPara = function (parent, className, text) {
    var node = document.createElement('p');
    node.className = className;
    node.textContent = text;
    parent.appendChild(node);
    return node;
  };
  var faceOf = function (tableView, fileHint) {
    var status = tableView.status || 'missing';
    var count = tableView.entry_count;
    var hasCount = typeof count === 'number';
    var missingFact = fileHint ? ('标定目录中未找到 ' + fileHint + '。') : '标定目录中无此表。';
    if (status === 'error') {
      return { cls: 'error', badge: '无法读取', fact: '文件无法解析。' };
    }
    if (status === 'placeholder' || tableView.placeholder === true) {
      return { cls: 'missing', badge: '缺失', fact: missingFact };
    }
    if (status === 'insufficient') {
      return {
        cls: 'ok',
        badge: '已建表',
        fact: (hasCount ? (count + ' 条记录。') : '') + '表内标记为样本不足。'
      };
    }
    if (status === 'ok' && count === 0) {
      return { cls: 'empty', badge: '空表', fact: '记录数为 0。' };
    }
    if (status === 'ok' && hasCount) {
      return { cls: 'ok', badge: '已建表', fact: count + ' 条记录。' };
    }
    if (status === 'ok') {
      return { cls: 'ok', badge: '已建表', fact: '文件可读，但无可统计的记录列表。' };
    }
    return { cls: 'missing', badge: '缺失', fact: missingFact };
  };
  var renderCard = function (tableView) {
    var copy = CARD_COPY[tableView.label] || {
      title: tableView.label || '标定表',
      file: '',
      what: '标定目录中的其他表。'
    };
    var face = faceOf(tableView, copy.file);
    var box = document.createElement('div');
    box.className = 'calibration-table-card ' + face.cls;
    var top = document.createElement('div');
    top.className = 'csa-card-top';
    var head = document.createElement('h3');
    head.textContent = copy.title;
    var state = document.createElement('span');
    state.className = 'csa-state ' + face.cls;
    state.textContent = face.badge;
    top.appendChild(head);
    top.appendChild(state);
    box.appendChild(top);
    if (copy.what) { addPara(box, 'csa-what', copy.what); }
    if (face.fact) { addPara(box, 'csa-fact', face.fact); }
    if (tableView.source) {
      addPara(box, 'csa-file', String(tableView.source).split('/').pop());
    }
    if (face.cls === 'error' && tableView.note) {
      addPara(box, 'csa-meta', tableView.note);
    }
    return box;
  };
  var ORDER = ['gain', 'leakage', 'compensation', 'relative_gain'];
  var appendPiece = function (piece, view) {
    if (!view || typeof view !== 'object') { return; }
    if (piece === 'compensation' || (view.link_loss && view.antenna && !view.label)) {
      if (view.link_loss) { grid.appendChild(renderCard(view.link_loss)); }
      if (view.antenna) { grid.appendChild(renderCard(view.antenna)); }
      return;
    }
    if (view.label) { grid.appendChild(renderCard(view)); }
  };
  var load = function () {
    fetch('/api/calibration').then(function (resp) {
      if (!resp.ok) { throw new Error('HTTP ' + resp.status + ' ' + resp.statusText); }
      return resp.json();
    }).then(function (data) {
      var calibrations = data.calibrations || {};
      var keys = Object.keys(calibrations);
      var ordered = ORDER.filter(function (name) { return keys.indexOf(name) !== -1; });
      keys.slice().sort().forEach(function (name) {
        if (ordered.indexOf(name) === -1) { ordered.push(name); }
      });
      grid.textContent = '';
      ordered.forEach(function (piece) { appendPiece(piece, calibrations[piece]); });
      var dir = String(data.calibration_dir || '');
      var mark = 'fn_work/calibrations';
      var at = dir.lastIndexOf(mark);
      var shown = at === -1 ? dir : dir.slice(at);
      say((shown ? ('已读取 ' + shown + '。') : '') + '本区为只读，不启动场景。');
    }).catch(function (err) { say('标定表读取失败：' + err.message, true); });
  };
  var renderDemo = function (demo) {
    if (!demoBox) { return; }
    demoBox.hidden = false;
    demoBox.textContent = '';
    var wrote = !!(demo && demo.wrote_real_table);
    addPara(demoBox, 'csa-demo-lead', wrote
      ? '规则核验已返回，但接口标明 fn_work/calibrations/ 已被写入。请先核对后再采信本屏结果。'
      : '规则核验已完成。本次为合成数据演示，并非场景运行，且未写入 fn_work/calibrations/。');
    var titles = {
      synthetic_build: '可建表',
      non_monotonic_reject: '功率非单调',
      insufficient_reject: '测点不足'
    };
    var list = document.createElement('ol');
    list.className = 'csa-branches';
    ((demo && demo.branches) || []).forEach(function (branch) {
      var li = document.createElement('li');
      var name = document.createElement('strong');
      name.textContent = titles[branch.branch] || String(branch.branch || '分支');
      li.appendChild(name);
      var outcome = document.createElement('div');
      outcome.className = 'csa-branch-outcome';
      if (branch.rejected) {
        outcome.textContent = '已按规则拒用。' + (branch.message ? ' ' + branch.message : '');
      } else if (branch.ok && branch.reload && typeof branch.reload.entry_count === 'number') {
        outcome.textContent = '通过。回读记录 ' + branch.reload.entry_count + ' 条。';
      } else if (branch.ok) {
        outcome.textContent = '通过。';
      } else {
        outcome.textContent = '未按预期结束。' + (branch.message ? ' ' + branch.message : '');
      }
      if (branch.wrote_table === false) { outcome.textContent += ' 未写入表文件。'; }
      li.appendChild(outcome);
      list.appendChild(li);
    });
    demoBox.appendChild(list);
    var details = document.createElement('details');
    var summary = document.createElement('summary');
    summary.textContent = '接口返回原文';
    var raw = document.createElement('pre');
    raw.textContent = pretty(demo);
    details.appendChild(summary);
    details.appendChild(raw);
    demoBox.appendChild(details);
  };
  if (demoBtn) {
    demoBtn.addEventListener('click', function () {
      demoBtn.disabled = true;
      if (demoBox) {
        demoBox.hidden = false;
        demoBox.textContent = '';
        addPara(demoBox, 'csa-demo-lead', '正在执行规则核验。不启动场景，不写入 fn_work/calibrations/。');
      }
      fetch('/api/calibration?demo=1').then(function (resp) {
        if (!resp.ok) { return resp.json().then(function (err) {
          throw new Error('HTTP ' + resp.status + ' ' + JSON.stringify(err));
        }); }
        return resp.json();
      }).then(function (data) {
        renderDemo(data.demo);
        var count = (data.demo && data.demo.branches) ? data.demo.branches.length : 0;
        var wrote = !!(data.demo && data.demo.wrote_real_table);
        say(wrote
          ? '规则核验已返回，但接口标明 fn_work/calibrations/ 已被写入。'
          : '规则核验已完成，共 ' + count + ' 项。未写入 fn_work/calibrations/。');
      }).catch(function (err) {
        if (demoBox) { demoBox.textContent = ''; }
        say('规则核验失败：' + err.message, true);
      }).then(function () { demoBtn.disabled = false; });
    });
  }
  load();
})();
</script>
</section>
"""
