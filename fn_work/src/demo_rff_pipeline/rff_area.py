"""仪表页 RFF 管道演示页区：instruments 页注入的纯静态资产（HTML+内联 JS）——
重写规约与签名意图详见 fn_docs/responsibility.md（R74 RFF 管道演示页区）。

产出口径（R74，纯静态资产，原生 fetch 自足，不依赖页面 Vue 实例——沿用
R70-R73 的 serve_console 缺省装配注入模式）：

- 「运行 smoke」按钮 → POST ``/api/demo/rff``（body 可空——小样本固定参数，
  同步演示秒级回）；
- 四阶段进度（取数→谱特征→分组 CV→部署模拟）逐阶段 detail+产物清单（model/
  evaluation/deployment 行）上屏；macro_f1/参数量/latency_note 缺位申报如实
  回显；
- 数据不足拒跑（400 TrainError 原文）→拒跑提示原样上屏（不静默）；
- R118：提交非 ok（400 {'detail': {'field','error'}}）读响应体解析 detail
  （str 或 {field,error} dict 两形态）服务端原文上屏错误行——此前
  旧代码把整个 JSON 包裹串拼进错误行（结构噪声大、无字段前缀，且\n  resp.json() 无 catch——体不可读时二次报错）；解析失败兜底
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
#rff-pipeline-area { margin: 0; padding: 18px 20px; border: 1px solid #dce4f0; border-radius: 10px; background: #fff; }
#rff-pipeline-area h2 { font-size: 16px; color: #0f2a4a; margin: 0 0 8px; }
#rff-pipeline-area .rfa-status { color: #64748b; font-size: 13px; margin: 4px 0 8px; overflow-wrap: anywhere; }
#rff-pipeline-area .rfa-error { color: #b91c1c; font-size: 13px; margin: 6px 0; font-weight: 600; overflow-wrap: anywhere; }
#rff-pipeline-area button { margin: 4px 0; padding: 6px 16px; border: none; border-radius: 6px; background: #0f2a4a; color: #fff; font-weight: 600; cursor: pointer; font-size: 13px; }
#rff-pipeline-area table.rfa-table { border-collapse: collapse; font-size: 13px; margin: 8px 0; width: 100%; }
#rff-pipeline-area table.rfa-table th, #rff-pipeline-area table.rfa-table td { border: 1px solid #e2e8f0; padding: 5px 8px; text-align: left; }
#rff-pipeline-area table.rfa-table th { background: #f8fafc; color: #0f2a4a; }
#rff-pipeline-area tr.rff-stage-row td:first-child { white-space: nowrap; }
</style>
<h2>二期扩展 · 射频指纹识别管道演示</h2>
<p class="rfa-status" id="rfa-status">验证取数 → 谱特征 → 分组 CV → 部署模拟全链路四阶段流水线（数据不足如实拒跑）。</p>
<button type="button" id="rfa-run-btn">运行 smoke</button>
<div id="rfa-result"></div>
<script>
(function () {
  var mount = document.getElementById('rfa-result');
  var statusLine = document.getElementById('rfa-status');
  var runBtn = document.getElementById('rfa-run-btn');
  if (!mount || !runBtn) { return; }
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
  var render = function (data) {
    mount.textContent = '';
    var h3 = document.createElement('h3'); h3.textContent = '阶段进度（' + data.stage_progress + '）'; mount.appendChild(h3);
    mount.appendChild(makeTable(['阶段', '状态', '明细'],
      (data.stages || []).map(function (s) { return [s.stage, s.status, s.detail]; }),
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
  var run = function () {
    say('管道 smoke 运行中……（POST /api/demo/rff）');
    fetch('/api/demo/rff', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: '{}'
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
      say('管道演示拒跑/失败: ' + err.message +
          (err.detailShown ? '' : '——400=params/query 非法或数据不足拒跑'), true);
    });
  };
  runBtn.addEventListener('click', run);
})();
</script>
</section>
"""
