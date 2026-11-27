"""报告查看区页面区块：reports 页 report-view 挂载点消费 ?run=<id> 的纯静态资产（HTML+内联 JS）——重写规约与签名意图详见 fn_docs/responsibility.md（R60 报告页视图区）。

产出口径（R60，纯静态资产，原生 fetch 自足，不依赖页面 Vue 实例——沿用 R57
edit_scenario_ui / R58 build_realtime_charts 的 serve_console 缺省装配注入模式）：
- 从 URL 参数 ``?run=<run 目录名>`` 取运行号→GET /api/runs/{id}/report 取服务端
  渲染 HTML（含溯源结论徽标 #traceability-badge 与 plots 端点图引用）注入
  #report-html 上屏；
- plots 图列表：从已渲染报告的 <img> 提取（服务端已把 plots/xxx.png 改写为
  /api/runs/{id}/plots/xxx.png 端点引用）成链接清单；
- files 下载链接：白名单文件（与 serve_run_artifacts.FILES_WHITELIST 对齐的
  数据文件子集）逐个成下载链接；
- 溯源结论徽标：随报告 HTML 服务端注入（#traceability-badge，data-passed=
  true/false/none），区块只负责透显；**「重新校验」按钮（R125）**：徽标旁
  按钮→POST /api/runs/{id}/reverify 只读复算（不写产物）→徽标刷新（绿→红
  翻转随复算结论）+mismatches 点名行（第 N 行+上下文）；生成时快照默认
  行为保留——打开页面不重算，仅点击才走复算端点；
- 未带 ?run= 参数：提示用法并列出 GET /api/runs 运行清单（run-list 挂载点
  消费，链接回本页 ?run=<name>）；请求失败（404 运行不存在/400 非法名/500
  渲染失败）如实入区块错误行，不静默。
- 零外链：仅同源相对路径 fetch/链接（/api/runs/…、/pages/reports），无任何
  http(s) 外部资源引用（R56/R60 断网全可用口径）。
"""


def build_report_view_area() -> str:
    """报告查看区页面区块（纯静态资产 str，serve_console 缺省装配注入 reports 页）。

    Returns:
        ``<section id="report-view-area">``+内联 <style>/<script> 的区块资产
        str——JS 填充 reports 骨架页的 #report-view 挂载点（?run=<id> 驱动）；
        零外链（站内相对路径自足）。
    """
    return _BLOCK_TEMPLATE


#: 区块模板（纯静态，无令牌注入——运行号运行期从 URL 取；r 前缀保 JS 原样）。
_BLOCK_TEMPLATE = r"""<section id="report-view-area" aria-label="报告查看区">
<style>
#report-view-area { margin: 0; padding: 18px 20px; border: 1px solid #dce4f0; border-radius: 10px; background: #fff; }
#report-view-area h2 { font-size: 16px; color: #0f2a4a; margin: 0 0 8px; }
#report-view-area .rva-status { color: #64748b; font-size: 13px; margin: 4px 0 8px; }
#report-view-area .rva-error { color: #b91c1c; font-size: 13.5px; margin: 4px 0 8px; font-weight: 600; }
#report-view-area #report-html { border: 1px solid #e2e8f0; border-radius: 8px; padding: 16px 20px; margin: 10px 0; background: #fcfdff; overflow-x: auto; }
#report-view-area #report-html img { max-width: 100%; height: auto; border: 1px solid #e2e8f0; border-radius: 6px; margin: 8px 0; }
#report-view-area #report-html table { border-collapse: collapse; margin: 10px 0; font-size: 13px; width: 100%; }
#report-view-area #report-html th, #report-view-area #report-html td { border: 1px solid #cbd5e1; padding: 6px 8px; text-align: left; }
#report-view-area #report-html th { background: #f1f5f9; color: #0f2a4a; }
#report-view-area #traceability-badge { display: inline-block; margin: 6px 0; padding: 5px 14px; border-radius: 999px; font-size: 13px; font-weight: 700; border: 1px solid #94a3b8; background: #f1f5f9; }
#report-view-area #traceability-badge[data-passed="true"] { border-color: #16a34a; background: #dcfce7; color: #166534; }
#report-view-area #traceability-badge[data-passed="false"] { border-color: #dc2626; background: #fee2e2; color: #991b1b; }
#report-view-area #rva-reverify { margin: 6px 0 6px 10px; padding: 5px 14px; border: none; border-radius: 6px; background: #0f2a4a; color: #ffffff; font-weight: 600; cursor: pointer; font-size: 13px; }
#report-view-area #rva-reverify:disabled { opacity: 0.5; cursor: not-allowed; }
#report-view-area #rva-mismatches { margin: 6px 0; padding-left: 22px; font-size: 13px; color: #b91c1c; }
#report-view-area h3 { font-size: 14px; color: #0f2a4a; margin: 14px 0 6px; }
#report-view-area ul { margin: 4px 0; padding-left: 20px; font-size: 13px; display: flex; flex-wrap: wrap; gap: 8px 16px; list-style: none; padding-left: 0; }
#report-view-area ul a { display: inline-block; padding: 3px 10px; border-radius: 6px; background: #f8fafc; border: 1px solid #cbd5e1; color: #1d4ed8; text-decoration: none; font-size: 12.5px; }
#report-view-area ul a:hover { background: #eff6ff; border-color: #1d4ed8; }
</style>
<h2>报告详情与溯源防伪核验</h2>
<p class="rva-status" id="rva-status">在上方列表中点击任一运行的「查看报告」，即可在此查看完整实测报告、曲线图与一键溯源核验。</p>
<script>
(function () {
  // 与 serve_run_artifacts.FILES_WHITELIST 对齐的数据文件子集（下载链接清单）。
  var FILES = ['kpi.csv', 'events.jsonl', 'monitor.csv', 'result.json', 'run.log',
               'scenario.yaml', 'report.md'];
  var mount = document.getElementById('report-view');
  var section = document.getElementById('report-view-area');
  var statusLine = document.getElementById('rva-status');
  if (!mount) { return; }
  if (section && mount.parentNode && section !== mount.parentNode) {
    mount.parentNode.insertBefore(section, mount);
    section.appendChild(mount);
  }
  var say = function (text, isError) {
    if (!statusLine) { return; }
    statusLine.textContent = text;
    statusLine.className = isError ? 'rva-error' : 'rva-status';
  };
  var runId = new URLSearchParams(window.location.search).get('run');
  if (section && runId) { section.style.order = '-1'; }  // 指定查看某轮报告时自动置顶展示

  if (!runId) {
    // 未指定运行：拉运行清单（run-list 挂载点），链接回本页 ?run=<name>。
    // R148·域三十四（B83）：运行清单职能归 list_run_summaries 表格区（同页
    // run-list 挂载点本体——本区旧"全量链接列表"分支为被表格覆盖的重复写者，
    // 随批移除；此处仅留指引）。报告主路径（?run= 钻取）零变。
    say('未指定运行——请带 ?run=<运行目录名> 访问，或使用下方运行列表（可搜索/翻页）。');
    return;
  }

  var base = '/api/runs/' + encodeURIComponent(runId);
  say('加载报告中：' + runId);
  fetch(base + '/report').then(function (resp) {
    if (!resp.ok) { throw new Error('HTTP ' + resp.status); }
    return resp.text();
  }).then(function (htmlText) {
    mount.textContent = '';
    // 服务端渲染产物整体上屏：消毒在渲染层完成（render_report_html 对源文本
    // HTML 转义+属性级 URL 方案守卫——标签形态恒为纯文本、危险方案恒为不可
    // 导航占位），零外链断言只是外链口径的补充而非 XSS 安全依据（B25 C-1）。
    // 正文+曲线图（端点引用）+溯源结论徽标一并就位。
    var box = document.createElement('div');
    box.id = 'report-html';
    box.innerHTML = htmlText;
    mount.appendChild(box);

    // R125「重新校验」按钮：徽标旁插入（报告 HTML 内联按钮不随正文消毒——由
    // 本区块 JS 动态创建，事件处理器原生绑定）；点击→POST reverify 端点只读
    // 复算→徽标刷新（data-passed 翻转随复算结论）+mismatches 点名行；生成时
    // 快照默认行为保留（打开页面不重算，仅点击触发）。
    var badge = box.querySelector('#traceability-badge');
    if (badge) {
      var reverifyBtn = document.createElement('button');
      reverifyBtn.id = 'rva-reverify';
      reverifyBtn.type = 'button';
      reverifyBtn.textContent = '重新校验';
      var mismatchList = document.createElement('ul');
      mismatchList.id = 'rva-mismatches';
      mismatchList.style.display = 'none';
      badge.parentNode.insertBefore(reverifyBtn, badge.nextSibling);
      reverifyBtn.parentNode.insertBefore(mismatchList, reverifyBtn.nextSibling);
      var renderReverify = function (data) {
        // 复算结论回写徽标（data-passed 翻转）+mismatches 点名行重建。
        var passed = data && data.passed === true;
        badge.setAttribute('data-passed', passed ? 'true' : 'false');
        var parts = ['溯源校验：' + (passed ? '通过' : '未通过')];
        if (data && typeof data.n_traced === 'number' &&
            typeof data.n_numbers === 'number') {
          parts.push('可溯 ' + data.n_traced + '/' + data.n_numbers);
        }
        var mismatches = (data && data.mismatches) || [];
        parts.push('差异 ' + mismatches.length + ' 条');
        if (data && data.status === 'unverifiable') {
          parts.push('（不可验证：' + (data.error || '无法重算') + '）');
        }
        badge.textContent = parts.join(' · ');
        mismatchList.textContent = '';
        mismatches.forEach(function (m) {
          var li = document.createElement('li');
          li.textContent = '第 ' + (m.line_no !== undefined ? m.line_no : '?') +
            ' 行：' + (m.context || '') +
            (m.value !== undefined && m.value !== null ? '（' + m.value + (m.unit || '') + '）' : '');
          mismatchList.appendChild(li);
        });
        mismatchList.style.display = mismatches.length ? '' : 'none';
      };
      reverifyBtn.addEventListener('click', function () {
        reverifyBtn.disabled = true;
        say('重新校验中：' + runId + '（只读复算，不写产物）');
        fetch(base + '/reverify', { method: 'POST' }).then(function (resp) {
          if (!resp.ok) { throw new Error('HTTP ' + resp.status); }
          return resp.json();
        }).then(function (data) {
          renderReverify(data);
          say('重新校验完成：运行 ' + runId + '——' + badge.textContent);
        }).catch(function (err) {
          say('重新校验失败（' + runId + '）：' + err.message +
              '——404=运行/报告不存在，400=非法运行名', true);
        }).then(function () {
          reverifyBtn.disabled = false;
        });
      });
    }

    // plots 图列表：从已渲染报告提取 img（服务端已改写为 plots 端点引用）。
    var imgs = Array.prototype.slice.call(box.querySelectorAll('img'));
    var plotBox = document.createElement('div');
    plotBox.id = 'plot-list';
    var ph = document.createElement('h3');
    ph.textContent = '曲线图（' + imgs.length + ' 张）';
    plotBox.appendChild(ph);
    var pul = document.createElement('ul');
    imgs.forEach(function (img) {
      var li = document.createElement('li');
      var a = document.createElement('a');
      a.href = img.getAttribute('src');
      a.textContent = img.getAttribute('alt') || img.getAttribute('src');
      li.appendChild(a);
      pul.appendChild(li);
    });
    plotBox.appendChild(pul);
    mount.appendChild(plotBox);

    // files 下载链接（白名单数据文件）。
    var fileBox = document.createElement('div');
    fileBox.id = 'files-list';
    var fh = document.createElement('h3');
    fh.textContent = '原始数据文件下载';
    fileBox.appendChild(fh);
    var ful = document.createElement('ul');
    FILES.forEach(function (fname) {
      var li = document.createElement('li');
      var a = document.createElement('a');
      a.href = base + '/files/' + fname;
      a.textContent = fname;
      li.appendChild(a);
      ful.appendChild(li);
    });
    fileBox.appendChild(ful);
    mount.appendChild(fileBox);
    say('运行 ' + runId + ' 的报告已载入（渲染 HTML+曲线图+溯源结论+数据下载）。');
  }).catch(function (err) {
    say('报告加载失败（' + runId + '）：' + err.message +
        '——404=运行不存在，400=非法运行名，500=报告渲染失败', true);
  });
})();
</script>
</section>
"""
