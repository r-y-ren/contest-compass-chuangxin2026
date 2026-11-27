"""台账页审计页区：ledger 页 audit-report/ledger-detail 挂载点消费
GET /api/ledger/audit 的纯静态资产（HTML+内联 JS）——重写规约与签名意图详见
fn_docs/responsibility.md（R71 审计页区）。

产出口径（R71，纯静态资产，原生 fetch 自足，不依赖页面 Vue 实例——沿用 R57
edit_scenario_ui / R60 build_report_view_area / R69 build_instrument_panels_area
的 serve_console 缺省装配注入模式）：

- ``#ledger-detail`` 挂载点渲染 done/total 明细（完成度+剩余条数，缺省仓库根
  锚定清单路径回显）；
- ``#audit-report`` 挂载点渲染审计报告：锚点失效清单（dead_anchor 逐条
  entry_id+detail）+其余差异（false_negative/ambiguous）+注释率（ratio/target/
  gap/meets_target）——「运行审计」按钮触发 GET ``/api/ledger/audit``（GET
  只读，无任何 POST 写口）；
- 审计失败（清单路径不存在等）→错误信息原样上屏（不静默）；
- 零外链：仅同源相对路径 fetch（/api/ledger/audit），无任何 http(s) 外部资源
  引用（R56 断网全可用口径）。
"""

#: 审计差异清单条目 class（页区协作锚点；模板内字面引用与此常量同值）。
AUDIT_ISSUE_CLASS = "ledger-audit-issue"


def build_ledger_audit_area() -> str:
    """台账页审计页区（纯静态资产 str，serve_console 缺省装配注入 ledger 页）。

    Returns:
        ``<section id="ledger-audit-area">``+内联 <style>/<script> 的区块资产
        str——JS 填充 ledger 骨架页 #ledger-detail/#audit-report 挂载点；
        零外链（站内相对路径自足）。
    """
    return _BLOCK_TEMPLATE


#: 区块模板（纯静态，无令牌注入——审计数据运行期 fetch；r 前缀保 JS 原样）。
_BLOCK_TEMPLATE = r"""<section id="ledger-audit-area" aria-label="台账审计（只读）">
<style>
#ledger-audit-area { margin: 0; padding: 18px 20px; border: 1px solid #dce4f0; border-radius: 10px; background: #fff; }
#ledger-audit-area .laa-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 6px; }
#ledger-audit-area h2 { font-size: 16px; color: #0f2a4a; margin: 0; }
#ledger-audit-area .laa-status { color: #64748b; font-size: 13px; margin: 4px 0; overflow-wrap: anywhere; }
#ledger-audit-area .laa-error { color: #b91c1c; font-size: 13px; margin: 4px 0; font-weight: 600; overflow-wrap: anywhere; }
#ledger-audit-area button { margin: 0; padding: 6px 16px; border: none; border-radius: 6px; background: #0f2a4a; color: #fff; font-weight: 600; cursor: pointer; font-size: 13px; }
#ledger-audit-area .laa-grid { display: grid; grid-template-columns: minmax(280px, 1fr) minmax(320px, 1.3fr); gap: 16px; margin-top: 12px; }
@media (max-width: 880px) { #ledger-audit-area .laa-grid { grid-template-columns: 1fr; } }
#ledger-audit-area #ledger-detail, #ledger-audit-area #audit-report { border: 1px solid #e2e8f0; border-radius: 8px; padding: 14px 16px; background: #fcfdff; }
#ledger-audit-area #ledger-detail h2, #ledger-audit-area #audit-report h2 { font-size: 14px; color: #0f2a4a; margin: 0 0 10px; border-bottom: 1px solid #eef2f7; padding-bottom: 6px; }
#ledger-audit-area table.laa-table { border-collapse: collapse; font-size: 13px; width: 100%; margin: 6px 0; background: #fff; }
#ledger-audit-area table.laa-table th, #ledger-audit-area table.laa-table td { border: 1px solid #e2e8f0; padding: 6px 10px; text-align: left; }
#ledger-audit-area table.laa-table th { background: #f8fafc; color: #334155; }
#ledger-audit-area ul.ledger-audit-issues { margin: 4px 0; padding-left: 20px; font-size: 12.5px; }
#ledger-audit-area li.ledger-audit-issue { color: #b91c1c; margin: 3px 0; overflow-wrap: anywhere; }
#ledger-audit-area pre.laa-ratio { margin: 8px 0; padding: 8px 10px; background: #f1f5f9; border-radius: 6px; font-size: 12.5px; white-space: pre-wrap; overflow-wrap: anywhere; }
</style>
<div class="laa-head">
  <h2>全功能台账与代码一致性审计（只读防误写）</h2>
  <button type="button" id="laa-run-btn">重新执行审计（只读）</button>
</div>
<p class="laa-status" id="laa-status">载入台账审计结果中……</p>
<div class="laa-grid" id="laa-grid"></div>
<script>
(function () {
  var detailMount = document.getElementById('ledger-detail');
  var reportMount = document.getElementById('audit-report');
  var section = document.getElementById('ledger-audit-area');
  var gridSlot = document.getElementById('laa-grid');
  var statusLine = document.getElementById('laa-status');
  var runBtn = document.getElementById('laa-run-btn');
  if (!detailMount || !reportMount) { return; }
  if (section && detailMount.parentNode && section !== detailMount.parentNode) {
    detailMount.parentNode.insertBefore(section, detailMount);
    if (gridSlot) {
      gridSlot.appendChild(detailMount);
      gridSlot.appendChild(reportMount);
    }
  }
  var say = function (text, isError) {
    if (!statusLine) { return; }
    statusLine.textContent = text;
    statusLine.className = isError ? 'laa-error' : 'laa-status';
  };
  var renderDetail = function (data) {
    detailMount.textContent = '';
    var title = document.createElement('h2');
    title.textContent = 'done/total 明细';
    detailMount.appendChild(title);
    var s = data.summary || {};
    var table = document.createElement('table');
    table.className = 'laa-table';
    [['done（完成条目）', s.done], ['total（总条目）', s.total], ['remaining（未完成）', s.remaining]].forEach(function (row) {
      var tr = document.createElement('tr');
      var th = document.createElement('th'); th.textContent = row[0];
      var td = document.createElement('td'); td.textContent = String(row[1]);
      tr.appendChild(th); tr.appendChild(td); table.appendChild(tr);
    });
    detailMount.appendChild(table);
    var path = document.createElement('p');
    path.className = 'laa-status';
    path.textContent = '清单: ' + data.ledger_path + '（代码树: ' + data.code_root + '）';
    detailMount.appendChild(path);
  };
  var renderReport = function (data) {
    reportMount.textContent = '';
    var title = document.createElement('h2');
    title.textContent = '审计报告（锚点失效清单+注释率）';
    reportMount.appendChild(title);
    var cleanLine = document.createElement('p');
    cleanLine.className = data.clean ? 'laa-status' : 'laa-error';
    cleanLine.textContent = data.clean ? 'clean=true——无差异条目' :
        'clean=false——差异 ' + (data.issues || []).length + ' 条（锚点失效 ' + (data.anchor_failures || []).length + ' 条）';
    reportMount.appendChild(cleanLine);
    (data.anchor_failures || []).forEach(function (issue) {
      var ul = document.createElement('ul'); ul.className = 'ledger-audit-issues';
      var li = document.createElement('li'); li.className = 'ledger-audit-issue';
      li.textContent = issue.entry_id + ' [' + issue.kind + ']: ' + issue.detail;
      ul.appendChild(li); reportMount.appendChild(ul);
    });
    var others = (data.issues || []).filter(function (issue) { return issue.kind !== 'dead_anchor'; });
    others.forEach(function (issue) {
      var ul = document.createElement('ul'); ul.className = 'ledger-audit-issues';
      var li = document.createElement('li'); li.className = 'ledger-audit-issue';
      li.textContent = issue.entry_id + ' [' + issue.kind + ']: ' + issue.detail;
      ul.appendChild(li); reportMount.appendChild(ul);
    });
    var ratio = data.comment_ratio || {};
    var pre = document.createElement('pre');
    pre.className = 'laa-ratio';
    pre.textContent = '注释率: ' + ratio.ratio + '（target ' + ratio.target +
        '，gap ' + ratio.gap + '，meets_target ' + ratio.meets_target + '）';
    reportMount.appendChild(pre);
    var note = document.createElement('p');
    note.className = 'laa-status';
    note.textContent = data.note || '';
    reportMount.appendChild(note);
  };
  var run = function () {
    say('审计执行中……（GET /api/ledger/audit，只读）');
    fetch('/api/ledger/audit').then(function (resp) {
      if (!resp.ok) { return resp.json().then(function (err) {
        throw new Error('HTTP ' + resp.status + ' ' + JSON.stringify(err));
      }); }
      return resp.json();
    }).then(function (data) {
      renderDetail(data);
      renderReport(data);
      say('台账审计完成（done ' + data.summary.done + '/' + data.summary.total +
          '，clean=' + data.clean + '）——只读，未写清单。');
    }).catch(function (err) { say('台账审计失败: ' + err.message, true); });
  };
  if (runBtn) { runBtn.addEventListener('click', run); }
  run();
})();
</script>
</section>
"""
