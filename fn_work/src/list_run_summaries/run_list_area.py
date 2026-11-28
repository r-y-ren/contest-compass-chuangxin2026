"""报告中心运行列表页区：reports 页 run-list 挂载点消费 GET /api/runs/summaries 的
纯静态资产（HTML+内联 JS）——重写规约与签名意图详见 fn_docs/responsibility.md（R61
报告中心页区）。

产出口格（R61，纯静态资产，原生 fetch 自足，不依赖页面 Vue 实例——沿用 R57
edit_scenario_ui / R58 build_realtime_charts / R60 build_report_view_area 的
serve_console 缺省装配注入模式）：

- 载入即 fetch ``/api/runs/summaries`` → 元数据表格上屏 ``#run-list`` 挂载点
  （新建在前，服务端已排序）：列=选择（复选框，供 R62 对比页区勾选）/时间
  （started_at，UTC）/场景/样式/后端/状态/失效电平/操作（「查看报告」链接）；
- 「查看报告」链接仅在 ``report_relpath`` 在位时给出 → ``/pages/reports?run=<run_id>``
  （R60 报告查看区同页钻取——共页协作）；
- no_result 行如实标注（状态列 data-status='no_result'、时间/退出码 '—'——
  不虚构不剔除）；
- 与 R60 报告查看区共页协作：其无 ``?run=`` 参数分支也会写 #run-list（运行名
  清单）——本区块以 MutationObserver 守护表格归属（被覆写即重挂，最终稳定为
  元数据表格；R60 分支为一次性 fetch，无循环竞争）；
- 零外链：仅同源相对路径 fetch/链接（/api/runs/summaries、/pages/reports），
  无任何 http(s) 外部资源引用（R56/R61 断网全可用口径）。
"""

#: 元数据表格元素 id（e2e/区块协作锚点；MutationObserver 守护判定亦用——模板内
#: 三处字面引用与此常量同值）。
RUN_SUMMARY_TABLE_ID = "run-summary-table"


def build_run_list_area() -> str:
    """报告中心运行列表页区（纯静态资产 str，serve_console 缺省装配注入 reports 页）。

    Returns:
        ``<section id="run-list-area">``+内联 <style>/<script> 的区块资产 str
        ——JS 填充 reports 骨架页的 #run-list 挂载点；零外链（站内相对路径自足）。
    """
    return _BLOCK_TEMPLATE


#: 区块模板（纯静态，无令牌注入——数据运行期 fetch；r 前缀保 JS 原样）。
_BLOCK_TEMPLATE = r"""<section id="run-list-area" aria-label="运行报告列表">
<style>
#run-list-area { margin: 0; padding: 18px 20px; border: 1px solid #dce4f0; border-radius: 10px; background: #fff; }
#run-list-area h2 { font-size: 16px; color: #0f2a4a; margin: 0 0 8px; }
#run-list-area .rla-status { color: #64748b; font-size: 13px; margin: 4px 0 10px; }
#run-list-area .rla-error { color: #b91c1c; font-size: 13.5px; margin: 4px 0 10px; font-weight: 600; }
#run-list-area .rla-controls { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 12px; }
#run-list-area #rla-search { flex: 1 1 240px; max-width: 420px; padding: 6px 10px; border: 1px solid #cbd5e1; border-radius: 6px; font-size: 13px; }
#run-list-area .rla-tz-wrap { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; color: #334155; }
#run-list-area #rla-tz { padding: 5px 8px; border: 1px solid #cbd5e1; border-radius: 6px; background: #f8fafc; color: #1e293b; font-size: 13px; cursor: pointer; }
#run-list-area .rla-pager { display: flex; align-items: center; gap: 8px; margin: 0; font-size: 13px; color: #475569; }
#run-list-area .rla-pager button { padding: 4px 12px; border: 1px solid #cbd5e1; border-radius: 6px; background: #f8fafc; color: #1e293b; cursor: pointer; }
#run-list-area .rla-pager button:disabled { opacity: 0.45; cursor: not-allowed; }
#run-list-area #run-list { overflow-x: auto; }
#run-list-area table { border-collapse: collapse; width: 100%; font-size: 13px; background: #fff; }
#run-list-area th, #run-list-area td { border: 1px solid #e2e8f0; padding: 7px 10px; text-align: left; }
#run-list-area th { background: #f8fafc; color: #0f2a4a; font-weight: 700; white-space: nowrap; }
#run-list-area tbody tr:hover { background: #f8fafc; }
#run-list-area td[data-status="completed"] { color: #15803d; font-weight: 600; }
#run-list-area td[data-status="failed"] { color: #b91c1c; font-weight: 600; }
#run-list-area td[data-status="no_result"] { color: #b45309; background: #fef3c7; }
#run-list-area a.view-report-link { display: inline-block; padding: 2px 10px; border-radius: 999px; background: #eff6ff; color: #1d4ed8; text-decoration: none; font-weight: 600; font-size: 12px; }
#run-list-area a.view-report-link:hover { background: #dbeafe; }
</style>
<h2>运行报告列表</h2>
<p class="rla-status" id="rla-status">载入运行摘要中……</p>
<div class="rla-controls">
  <input type="search" id="rla-search" placeholder="搜索运行编号 / 场景 / 干扰样式…" aria-label="搜索运行">
  <label class="rla-tz-wrap" for="rla-tz">
    <span>时间时区</span>
    <select id="rla-tz" aria-label="选择显示时区">
      <option value="Asia/Shanghai">北京时间 (UTC+8)</option>
      <option value="UTC">协调世界时 (UTC)</option>
      <option value="local">浏览器本地时间</option>
      <option value="Asia/Tokyo">东京时间 (UTC+9)</option>
      <option value="Europe/London">伦敦时间 (London)</option>
      <option value="America/New_York">美东时间 (New York)</option>
      <option value="America/Los_Angeles">美西时间 (Los Angeles)</option>
    </select>
  </label>
  <p class="rla-pager" id="rla-pager">
    <button id="rla-prev" disabled>上一页</button>
    <span id="rla-range"></span>
    <button id="rla-next" disabled>下一页</button>
  </p>
</div>
<script>
(function () {
  var TABLE_ID = 'run-summary-table';
  var mount = document.getElementById('run-list');
  var section = document.getElementById('run-list-area');
  var statusLine = document.getElementById('rla-status');
  if (!mount) { return; }
  if (section && mount.parentNode && section !== mount.parentNode) {
    mount.parentNode.insertBefore(section, mount);
    section.appendChild(mount);  // 将表格挂载点合入列表卡片，消除上下分裂与虚线占位
  }
  var say = function (text, isError) {
    if (!statusLine) { return; }
    statusLine.textContent = text;
    statusLine.className = isError ? 'rla-error' : 'rla-status';
  };
  var TZ_KEY = 'rf_console_tz';
  var TZ_LABELS = {
    'Asia/Shanghai': 'UTC+8',
    'UTC': 'UTC',
    'local': '本地',
    'Asia/Tokyo': 'UTC+9',
    'Europe/London': 'London',
    'America/New_York': 'ET',
    'America/Los_Angeles': 'PT'
  };
  var TZ_FIXED_OFFSETS = { 'Asia/Shanghai': 8, 'UTC': 0, 'Asia/Tokyo': 9 };
  var currentTz = 'Asia/Shanghai';
  try {
    var savedTz = window.localStorage && window.localStorage.getItem(TZ_KEY);
    if (savedTz && TZ_LABELS[savedTz]) { currentTz = savedTz; }
  } catch (e) {}
  var tzSelect = document.getElementById('rla-tz');
  if (tzSelect) { tzSelect.value = currentTz; }
  var pad2 = function (n) { return (n < 10 ? '0' : '') + n; };
  var fmtFixedOffset = function (ms, offsetHours, tag) {
    var d = new Date(ms + offsetHours * 3600000);
    return d.getUTCFullYear() + '-' + pad2(d.getUTCMonth() + 1) + '-' + pad2(d.getUTCDate())
      + ' ' + pad2(d.getUTCHours()) + ':' + pad2(d.getUTCMinutes()) + ':' + pad2(d.getUTCSeconds())
      + ' ' + tag;
  };
  var fmtTime = function (ts) {
    if (typeof ts !== 'number' || !isFinite(ts)) { return '—'; }
    var ms = ts * 1000;
    var tag = TZ_LABELS[currentTz] || currentTz;
    if (Object.prototype.hasOwnProperty.call(TZ_FIXED_OFFSETS, currentTz)) {
      return fmtFixedOffset(ms, TZ_FIXED_OFFSETS[currentTz], tag);
    }
    var d = new Date(ms);
    if (currentTz === 'local') {
      return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate())
        + ' ' + pad2(d.getHours()) + ':' + pad2(d.getMinutes()) + ':' + pad2(d.getSeconds())
        + ' ' + tag;
    }
    try {
      var parts = new Intl.DateTimeFormat('en-CA', {
        timeZone: currentTz,
        year: 'numeric', month: '2-digit', day: '2-digit',
        hour: '2-digit', minute: '2-digit', second: '2-digit',
        hour12: false
      }).formatToParts(d);
      var m = {};
      parts.forEach(function (p) { if (p.type !== 'literal') { m[p.type] = p.value; } });
      var hh = m.hour === '24' ? '00' : m.hour;
      return m.year + '-' + m.month + '-' + m.day + ' ' + hh + ':' + m.minute + ':' + m.second + ' ' + tag;
    } catch (err) {
      return fmtFixedOffset(ms, 0, 'UTC');
    }
  };
  var fmtLevels = function (levels) {
    if (!Array.isArray(levels) || !levels.length) { return '—'; }
    return levels.map(function (e) {
      return (e && typeof e === 'object') ? String(e.failure_level_db) : '?';
    }).join(', ');
  };
  // R150·域三十四（B83）：勾选跨页保留——分页翻页重渲染会重建 DOM，
  // checked 状态由持久集 checkedRuns 承载（buildTable 恢复+change 同步；
  // 对比区消费不变：#run-list input.run-select:checked）。
  var checkedRuns = {};
  // B83 批间门 F1：持久集挂 window——对比区（comparison_area）跨页消费源
  // （DOM :checked 只含当前页行，跨页勾选会静默丢失；此键为两区共享契约）。
  window.__RUN_LIST_CHECKED__ = checkedRuns;
  var buildTable = function (rows) {
    var table = document.createElement('table');
    table.id = TABLE_ID;
    var thead = document.createElement('thead');
    var head = document.createElement('tr');
    ['选', '时间', '场景', '样式', '后端', '状态', '失效电平(dB)', '操作'].forEach(function (title) {
      var th = document.createElement('th'); th.textContent = title; head.appendChild(th);
    });
    thead.appendChild(head); table.appendChild(thead);
    var tbody = document.createElement('tbody');
    rows.forEach(function (row) {
      var tr = document.createElement('tr');
      tr.setAttribute('data-run', row.run_id);
      var sel = document.createElement('td');
      var box = document.createElement('input');
      box.type = 'checkbox';
      box.className = 'run-select';           // R62 对比页区从此勾选运行集
      box.setAttribute('data-run', row.run_id);
      box.setAttribute('aria-label', '选择运行 ' + row.run_id);
      box.checked = !!checkedRuns[row.run_id];  // R150：跨页勾选恢复
      box.addEventListener('change', function () {
        checkedRuns[row.run_id] = box.checked;
        if (!box.checked) { delete checkedRuns[row.run_id]; }
        renderPage();  // 状态行"已勾选 N 条"随勾选即时更新
      });
      sel.appendChild(box); tr.appendChild(sel);
      [fmtTime(row.started_at), String(row.scenario_name), String(row.style),
       String(row.backend)].forEach(function (text) {
        var td = document.createElement('td'); td.textContent = text; tr.appendChild(td);
      });
      var st = document.createElement('td');
      st.setAttribute('data-status', row.status);
      st.textContent = row.status === 'no_result' ? 'no_result（无结果）' : row.status;
      tr.appendChild(st);
      var lv = document.createElement('td'); lv.textContent = fmtLevels(row.failure_levels);
      tr.appendChild(lv);
      var op = document.createElement('td');
      if (row.report_relpath) {
        var a = document.createElement('a');
        a.className = 'view-report-link';
        a.href = '/pages/reports?run=' + encodeURIComponent(row.run_id);
        a.textContent = '查看报告';
        op.appendChild(a);
      } else {
        op.textContent = '—';
      }
      tr.appendChild(op);
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    return table;
  };
  // R148·域三十四（B83）：前端分页+本地搜索——summaries 全量行在客户端，
  // 每页 20 切片渲染；搜索（run_id/场景/样式子串）命中集内翻页；翻页只重挂表格
  // 不动搜索框/控件（均在 mount 外层，textContent 清空仅作用表格容器内）。
  var PAGE = 20;
  var allRows = [];
  var filtered = [];
  var pageIdx = 0;
  var renderPage = function () {
    mount.textContent = '';
    if (!filtered.length) {
      say('（无匹配运行）——清空搜索恢复。');
      return;
    }
    var from = pageIdx * PAGE;
    mount.appendChild(buildTable(filtered.slice(from, from + PAGE)));
    var to = Math.min(from + PAGE, filtered.length);
    var picked = Object.keys(checkedRuns).filter(function (k) { return checkedRuns[k]; });
    say('第 ' + (from + 1) + '–' + to + ' 条 / 共 ' + filtered.length + ' 次运行'
      + '（新建在前' + (picked.length ? '；已勾选 ' + picked.length + ' 条（跨页保留）' : '')
      + '；勾选后可在下方跨轮对比区出对比表）。');
    document.getElementById('rla-prev').disabled = pageIdx === 0;
    document.getElementById('rla-next').disabled = to >= filtered.length;
    document.getElementById('rla-range').textContent =
      '第 ' + (from + 1) + '–' + to + ' 条 / 共 ' + filtered.length + ' 条';
  };
  var applyFilter = function (q) {
    if (!q) { filtered = allRows; }
    else {
      filtered = allRows.filter(function (r) {
        return (String(r.run_id).indexOf(q) >= 0)
          || (String(r.scenario_name || '').indexOf(q) >= 0)
          || (String(r.style || '').indexOf(q) >= 0);
      });
    }
    pageIdx = 0;
    renderPage();
  };
  fetch('/api/runs/summaries').then(function (resp) {
    if (!resp.ok) { throw new Error('HTTP ' + resp.status); }
    return resp.json();
  }).then(function (data) {
    allRows = (data && data.summaries) || [];
    if (!allRows.length) {
      say('暂无运行——发起一次运行后此处列出元数据行。');
      return;
    }
    applyFilter('');
    var searchBox = document.getElementById('rla-search');
    var debounce = null;
    if (searchBox) {
      searchBox.addEventListener('input', function () {
        if (debounce) { clearTimeout(debounce); }
        var q = searchBox.value;
        debounce = setTimeout(function () { applyFilter(q); }, 300);
      });
    }
    if (tzSelect) {
      tzSelect.addEventListener('change', function () {
        currentTz = tzSelect.value || 'Asia/Shanghai';
        try {
          if (window.localStorage) { window.localStorage.setItem(TZ_KEY, currentTz); }
        } catch (e) {}
        renderPage();
      });
    }
    document.getElementById('rla-prev').addEventListener('click', function () {
      if (pageIdx > 0) { pageIdx -= 1; renderPage(); }
    });
    document.getElementById('rla-next').addEventListener('click', function () {
      if ((pageIdx + 1) * PAGE < filtered.length) { pageIdx += 1; renderPage(); }
    });
    // 共页守护（R148 后弱化保留）：报告查看区旧分支已随批移除重复写——观察器
    // 仍防第三方覆写（兜底重挂当前页）。
    if (typeof MutationObserver !== 'undefined') {
      new MutationObserver(function () {
        if (!mount.querySelector('#' + TABLE_ID) && filtered.length) {
          renderPage();
        }
      }).observe(mount, { childList: true });
    }
  }).catch(function (err) {
    say('运行摘要载入失败: ' + err.message + '——400=report_root 未配置，500=扫描失败', true);
  });
})();
</script>
</section>
"""
