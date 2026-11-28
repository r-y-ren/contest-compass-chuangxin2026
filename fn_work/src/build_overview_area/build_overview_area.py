"""总览页四块真实数据区块（R104）——重写规约与签名意图详见
fn_docs/responsibility.md 域二十六。

产出口径（照 build_ledger_audit_area 先例：纯静态资产，原生 fetch 自足，
不依赖页面 Vue 实例；serve_console 缺省装配路径注入 overview 页）：

- 四块容器（``#ov-backend-block`` / ``#ov-clock-block`` / ``#ov-ledger-block`` /
  ``#ov-recent-runs-block``）分别消费同源端点：
  ① 后端链路 ``GET /api/status/backend``（只读探测——后端名/可用性/来源/备注，
     ``unavailable`` 明示）；
  ② 时钟状态 ``GET /api/status/clock``（clock_ref/来源口径——最近运行/实时/
     未记录，不冒充实时）；
  ③ 清单完成度 ``GET /api/ledger``（done/total 数字原样透显，不另算）；
  ④ 近期运行 ``GET /api/runs/summaries``（取服务端排序首行=最近一轮；
     多 run 注明总轮数，时间/场景/状态/是否失效与 API 一致）；
- 单块失败只在本块显示「不可用/无记录」，不吞并/不影响其余块；空态如实；
- XSS 防护：所有运行期数据经 ``document.createElement``+``textContent`` 上屏，
  无 innerHTML 数据注入；
- 零外链：仅同源相对路径 fetch（/api/status/*、/api/ledger、
  /api/runs/summaries），无任何 http(s) 外部资源引用（R56 断网全可用口径）；
- 范围外：页面定时自动刷新（加载即拉取；重载页面即手动刷新）。
"""

#: 区块根 id（serve_console overview 页注入锚点）。
OVERVIEW_SECTION_ID = "run-overview"

#: 五块容器 id（e2e/静态断言锚点）。
BACKEND_BLOCK_ID = "ov-backend-block"
CLOCK_BLOCK_ID = "ov-clock-block"
DUT_LINKS_BLOCK_ID = "ov-dut-links-block"
LEDGER_BLOCK_ID = "ov-ledger-block"
RECENT_RUNS_BLOCK_ID = "ov-recent-runs-block"

#: 五块数据端点（同源相对路径；模板字面与此同值）。
BACKEND_ENDPOINT = "/api/status/backend"
CLOCK_ENDPOINT = "/api/status/clock"
DUT_LINKS_ENDPOINT = "/api/status/dut-links"
LEDGER_ENDPOINT = "/api/ledger"
RECENT_RUNS_ENDPOINT = "/api/runs/summaries"

__all__ = [
    "BACKEND_BLOCK_ID",
    "BACKEND_ENDPOINT",
    "CLOCK_BLOCK_ID",
    "CLOCK_ENDPOINT",
    "DUT_LINKS_BLOCK_ID",
    "DUT_LINKS_ENDPOINT",
    "LEDGER_BLOCK_ID",
    "LEDGER_ENDPOINT",
    "OVERVIEW_SECTION_ID",
    "RECENT_RUNS_BLOCK_ID",
    "RECENT_RUNS_ENDPOINT",
    "build_overview_area",
]


def build_overview_area() -> str:
    """生成总览页四块（后端/时钟/清单完成度/近期运行）的 HTML+JS 区块。

    Returns:
        ``<section id="run-overview">``+内联 <style>+四个区块容器/脚本的静态
        资产 str——JS 载入即分别 fetch 四个同源端点；单块失败仅本块显示错误，
        零外链；不抛（数据缺失由前端如实显示）。
    """
    return (
        '<section id="run-overview" aria-label="总览（四块真实数据）">\n'
        "<style>\n"
        "#run-overview { max-width: 1320px; margin: 0 auto 16px; padding: 20px; background: #fff; border: 1px solid #dce4f0; border-radius: 10px; }\n"
        "#run-overview h2 { font-size: 16px; color: #0f2a4a; margin: 0 0 8px; }\n"
        "#run-overview .ov-quick-nav { display: flex; flex-wrap: wrap; gap: 10px; margin: 12px 0 18px; padding: 12px 14px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; align-items: center; }\n"
        "#run-overview .ov-quick-nav span { font-size: 13px; font-weight: 700; color: #0f2a4a; margin-right: 4px; }\n"
        "#run-overview .ov-quick-btn { display: inline-block; padding: 6px 14px; border-radius: 6px; background: #0f2a4a; color: #fff; text-decoration: none; font-size: 13px; font-weight: 600; }\n"
        "#run-overview .ov-quick-btn.teal { background: #0d9488; }\n"
        "#run-overview .ov-quick-btn:hover { opacity: 0.9; }\n"
        "#run-overview .ov-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }\n"
        "@media (max-width: 880px) { #run-overview .ov-grid { grid-template-columns: 1fr; } }\n"
        "#run-overview .ov-block { border: 1px solid #dce4f0; border-radius: 8px; padding: 14px 16px; background: #fcfdff; font-size: 13px; }\n"
        "#run-overview .ov-block-wide { grid-column: 1 / -1; }\n"
        "#run-overview .ov-block-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; border-bottom: 1px solid #eef2f7; padding-bottom: 6px; margin: 0 0 8px; }\n"
        "#run-overview .ov-block-head h3 { margin: 0; border-bottom: none; padding-bottom: 0; }\n"
        "#run-overview .ov-btn-group { display: flex; flex-wrap: wrap; gap: 6px; }\n"
        "#run-overview .ov-mini-btn { padding: 4px 10px; border-radius: 6px; border: 1px solid #cbd5e1; background: #fff; color: #0f2a4a; font-size: 12px; font-weight: 600; cursor: pointer; }\n"
        "#run-overview .ov-mini-btn.primary { background: #0d9488; color: #fff; border-color: #0d9488; }\n"
        "#run-overview .ov-mini-btn:disabled { opacity: 0.6; cursor: not-allowed; }\n"
        "#run-overview .ov-tag { display: inline-block; padding: 2px 9px; border-radius: 999px; font-size: 11.5px; font-weight: 700; white-space: nowrap; }\n"
        "#run-overview .ov-tag.nrf24 { background: #dbeafe; color: #1e40af; }\n"
        "#run-overview .ov-tag.esp32 { background: #dcfce7; color: #166534; }\n"
        "#run-overview .ov-tag.unprobed { background: #f1f5f9; color: #475569; }\n"
        "#run-overview .ov-tag.unknown { background: #fef3c7; color: #92400e; }\n"
        "#run-overview .ov-block h3 { margin: 0 0 8px; font-size: 14px; color: #0f2a4a; border-bottom: 1px solid #eef2f7; padding-bottom: 6px; }\n"
        "#run-overview .ov-body { overflow-wrap: anywhere; word-break: break-word; }\n"
        "#run-overview .ov-state { display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 12px; font-weight: 700; margin: 0 0 10px; }\n"
        "#run-overview .ov-state.ok { color: #166534; background: #dcfce7; }\n"
        "#run-overview .ov-state.muted { color: #92400e; background: #fef3c7; }\n"
        "#run-overview .ov-state.warn { color: #b91c1c; background: #fee2e2; }\n"
        "#run-overview table.ov-table { border-collapse: collapse; width: 100%; }\n"
        "#run-overview table.ov-table th, #run-overview table.ov-table td { border: 1px solid #e2e8f0; padding: 6px 8px; text-align: left; vertical-align: top; }\n"
        "#run-overview table.ov-table th { background: #f8fafc; color: #334155; width: 96px; white-space: nowrap; font-weight: 600; }\n"
        "#run-overview .ov-note { color: #64748b; font-size: 12px; margin: 8px 0 0; overflow-wrap: anywhere; }\n"
        "</style>\n"
        "<h2>平台运行态势总览</h2>\n"
        '<p class="ov-note">实时汇聚硬件后端、单调参考时钟、工程台账完成度与最新实测运行摘要（无设备或未记录时如实显示 unavailable）。</p>\n'
        '<div class="ov-quick-nav">'
        "<span>现场演示直达：</span>"
        '<a class="ov-quick-btn" href="/pages/index">启动压测与实时波形 →</a>'
        '<a class="ov-quick-btn teal" href="/pages/reports">查看实测对比报告 →</a>'
        '<a class="ov-quick-btn" href="/pages/ai">AI 干扰识别与评测 →</a>'
        '<a class="ov-quick-btn teal" href="/pages/instruments">实测链路质量与标定 →</a>'
        '<a class="ov-quick-btn" href="/pages/data">录音库离线回放 →</a>'
        "</div>\n"
        '<div class="ov-grid">\n'
        + _render_dut_links_block()
        + "\n"
        + _render_backend_block()
        + "\n"
        + _render_clock_block()
        + "\n"
        + _render_ledger_block()
        + "\n"
        + _render_recent_runs_block()
        + "\n</div>\n</section>"
    )


def _render_dut_links_block() -> str:
    """被测链路设备状态块（GET /api/status/dut-links）——串口枚举+按需听窗识别 NRF24/ESP32。"""
    return r"""<div class="ov-block ov-block-wide" id="ov-dut-links-block" aria-label="被测链路设备连接状态">
<div class="ov-block-head">
<h3>被测链路设备（NRF24 / ESP32 串口连接状态）</h3>
<div class="ov-btn-group">
<button type="button" class="ov-mini-btn" id="ov-dut-refresh">刷新列表</button>
<button type="button" class="ov-mini-btn primary" id="ov-dut-identify">听窗识别类型 (NRF24/ESP32)</button>
</div>
</div>
<div class="ov-body" id="ov-dut-links-body">载入中……（GET /api/status/dut-links）</div>
<p class="ov-note">默认仅只读枚举 USB 串口与场景绑定，不抢占运行中的串口；点击「听窗识别类型」可在空闲时无复位读取 115200bps 串口帧识别 NRF24 / ESP32。</p>
</div>
<script>
(function () {
  var body = document.getElementById('ov-dut-links-body');
  var refreshBtn = document.getElementById('ov-dut-refresh');
  var identifyBtn = document.getElementById('ov-dut-identify');
  if (!body) { return; }
  var linkLabel = function (link) {
    if (link === 'nrf24') { return 'NRF24 链路'; }
    if (link === 'esp32') { return 'ESP32 链路'; }
    if (link === 'unknown') { return '未匹配/静默'; }
    return '待听窗识别';
  };
  var loadDutLinks = function (identify) {
    if (refreshBtn) { refreshBtn.disabled = true; }
    if (identifyBtn) { identifyBtn.disabled = true; }
    if (identify) {
      body.textContent = '正在无复位听窗识别串口帧类型（约 2 秒）……';
    }
    var url = '/api/status/dut-links' + (identify ? '?identify=1' : '');
    fetch(url).then(function (resp) {
      if (!resp.ok) {
        return resp.json().then(function (err) {
          throw new Error('HTTP ' + resp.status + ' ' + JSON.stringify(err));
        }, function () {
          throw new Error('HTTP ' + resp.status);
        });
      }
      return resp.json();
    }).then(function (data) {
      if (!data || typeof data.available !== 'boolean') {
        throw new Error('响应形状不符（/api/status/dut-links 缺 available 布尔）');
      }
      body.textContent = '';
      var available = data.available === true;
      var ports = Array.isArray(data.ports) ? data.ports : [];
      var missing = Array.isArray(data.missing_configured_ports) ? data.missing_configured_ports : [];
      var state = document.createElement('p');
      var identified = Array.isArray(data.identified_links) ? data.identified_links : [];
      state.className = 'ov-state ' + (!available ? 'warn' : (missing.length ? 'muted' : 'ok'));
      state.textContent = available
        ? ('已接入 ' + ports.length + ' 个串口设备' + (identified.length ? ('（已识别: ' + identified.join(' / ').toUpperCase() + '）') : '（可点击右侧识别 NRF24/ESP32）'))
        : '未检测到串口被测设备（unavailable）';
      body.appendChild(state);

      if (data.note) {
        var noteEl = document.createElement('p');
        noteEl.className = 'ov-note';
        noteEl.style.margin = '0 0 8px';
        noteEl.textContent = data.note + (data.source ? (' ｜ 来源: ' + data.source) : '');
        body.appendChild(noteEl);
      }

      if (ports.length) {
        var table = document.createElement('table');
        table.className = 'ov-table';
        var thead = document.createElement('tr');
        ['串口设备', '硬件芯片/描述', '识别类型', '读写权限', '场景绑定与说明'].forEach(function (h) {
          var th = document.createElement('th');
          th.style.width = 'auto';
          th.textContent = h;
          thead.appendChild(th);
        });
        table.appendChild(thead);
        ports.forEach(function (item) {
          var tr = document.createElement('tr');
          var tdPort = document.createElement('td');
          tdPort.textContent = item.port + (item.location ? (' [' + item.location + ']') : '');
          var tdHw = document.createElement('td');
          tdHw.textContent = (item.usb_label || 'USB 串口') + (item.serial_number ? (' · S/N:' + item.serial_number) : '');
          var tdType = document.createElement('td');
          var badge = document.createElement('span');
          var lk = item.link || 'unprobed';
          badge.className = 'ov-tag ' + (lk === 'nrf24' || lk === 'esp32' || lk === 'unknown' ? lk : 'unprobed');
          badge.textContent = linkLabel(lk);
          tdType.appendChild(badge);
          var tdPerm = document.createElement('td');
          tdPerm.textContent = item.rw_access ? '可读写' : '无读写权限';
          var tdInfo = document.createElement('td');
          var infoParts = [];
          if (item.configured_for) { infoParts.push(item.configured_for); }
          if (item.recent_ref) { infoParts.push(item.recent_ref); }
          if (item.note) { infoParts.push(item.note); }
          if (item.evidence_preview) { infoParts.push('样本帧: ' + item.evidence_preview); }
          tdInfo.textContent = infoParts.join(' ｜ ');
          tr.appendChild(tdPort);
          tr.appendChild(tdHw);
          tr.appendChild(tdType);
          tr.appendChild(tdPerm);
          tr.appendChild(tdInfo);
          table.appendChild(tr);
        });
        body.appendChild(table);
      }

      if (missing.length) {
        var warnP = document.createElement('p');
        warnP.className = 'ov-note';
        warnP.style.color = '#b45309';
        warnP.textContent = '配置缺失端口提醒: ' + missing.map(function (m) {
          return m.port + '（' + m.summary + '）';
        }).join('；');
        body.appendChild(warnP);
      }
    }).catch(function (err) {
      body.textContent = '';
      var line = document.createElement('p');
      line.className = 'ov-state warn';
      line.textContent = '不可用: ' + (err && err.message ? err.message : String(err));
      body.appendChild(line);
    }).finally(function () {
      if (refreshBtn) { refreshBtn.disabled = false; }
      if (identifyBtn) { identifyBtn.disabled = false; }
    });
  };
  if (refreshBtn) { refreshBtn.addEventListener('click', function () { loadDutLinks(false); }); }
  if (identifyBtn) { identifyBtn.addEventListener('click', function () { loadDutLinks(true); }); }
  loadDutLinks(false);
})();
</script>"""


def _render_backend_block() -> str:
    """后端链路状态块（GET /api/status/backend）——可用性/后端/来源/备注。"""
    return r"""<div class="ov-block" id="ov-backend-block" aria-label="后端链路状态">
<h3>后端链路</h3>
<div class="ov-body" id="ov-backend-body">载入中……（GET /api/status/backend）</div>
<p class="ov-note">只读探测（uhd_find_devices 枚举，不打开/占用设备）；无设备如实显示 unavailable。</p>
</div>
<script>
(function () {
  var body = document.getElementById('ov-backend-body');
  if (!body) { return; }
  var addRow = function (table, label, value) {
    var tr = document.createElement('tr');
    var th = document.createElement('th');
    th.textContent = label;
    var td = document.createElement('td');
    td.textContent = String(value);
    tr.appendChild(th);
    tr.appendChild(td);
    table.appendChild(tr);
  };
  fetch('/api/status/backend').then(function (resp) {
    if (!resp.ok) {
      return resp.json().then(function (err) {
        throw new Error('HTTP ' + resp.status + ' ' + JSON.stringify(err));
      }, function () {
        throw new Error('HTTP ' + resp.status);
      });
    }
    return resp.json();
  }).then(function (data) {
    if (!data || typeof data.available !== 'boolean') {
      throw new Error('响应形状不符（/api/status/backend 缺 available 布尔）');
    }
    body.textContent = '';
    var available = data.available === true;
    var state = document.createElement('p');
    state.className = 'ov-state ' + (available ? 'ok' : 'warn');
    state.textContent = available ? '可用（available）' : '不可用（unavailable）';
    body.appendChild(state);
    var table = document.createElement('table');
    table.className = 'ov-table';
    addRow(table, '后端', data.backend || data.kind || '未知');
    addRow(table, '探测来源', data.source || '未知');
    addRow(table, '决策', data.decision || '—');
    addRow(table, '备注', data.note || '—');
    body.appendChild(table);
  }).catch(function (err) {
    body.textContent = '';
    var line = document.createElement('p');
    line.className = 'ov-state warn';
    line.textContent = '不可用: ' + (err && err.message ? err.message : String(err));
    body.appendChild(line);
  });
})();
</script>"""


def _render_clock_block() -> str:
    """时钟状态块（GET /api/status/clock）——clock_ref/来源口径/可用性。"""
    return r"""<div class="ov-block" id="ov-clock-block" aria-label="时钟状态">
<h3>时钟状态</h3>
<div class="ov-body" id="ov-clock-body">载入中……（GET /api/status/clock）</div>
<p class="ov-note">来源口径=最近运行（result.json 记录）或实时（已打开后端）；不冒充实时。</p>
</div>
<script>
(function () {
  var body = document.getElementById('ov-clock-body');
  if (!body) { return; }
  var addRow = function (table, label, value) {
    var tr = document.createElement('tr');
    var th = document.createElement('th');
    th.textContent = label;
    var td = document.createElement('td');
    td.textContent = String(value);
    tr.appendChild(th);
    tr.appendChild(td);
    table.appendChild(tr);
  };
  fetch('/api/status/clock').then(function (resp) {
    if (!resp.ok) {
      return resp.json().then(function (err) {
        throw new Error('HTTP ' + resp.status + ' ' + JSON.stringify(err));
      }, function () {
        throw new Error('HTTP ' + resp.status);
      });
    }
    return resp.json();
  }).then(function (data) {
    if (!data || typeof data.available !== 'boolean') {
      throw new Error('响应形状不符（/api/status/clock 缺 available 布尔）');
    }
    body.textContent = '';
    var available = data.available === true;
    var state = document.createElement('p');
    state.className = 'ov-state ' +
      (available ? (data.status === 'degraded' ? 'muted' : 'ok') : 'warn');
    state.textContent = available
      ? '可用（' + (data.source || '来源未知') + '口径）'
      : '不可用（unavailable）';
    body.appendChild(state);
    var table = document.createElement('table');
    table.className = 'ov-table';
    addRow(table, '时钟参考', data.clock_ref || '未记录');
    addRow(table, '来源口径', data.source || '未记录');
    addRow(table, '状态', data.status || (available ? 'available' : 'unavailable'));
    addRow(table, '运行', data.run_id || '—');
    addRow(table, '备注', data.note || '—');
    body.appendChild(table);
  }).catch(function (err) {
    body.textContent = '';
    var line = document.createElement('p');
    line.className = 'ov-state warn';
    line.textContent = '不可用: ' + (err && err.message ? err.message : String(err));
    body.appendChild(line);
  });
})();
</script>"""


def _render_ledger_block() -> str:
    """清单完成度块（GET /api/ledger）——done/total 数字原样透显，不另算。"""
    return r"""<div class="ov-block" id="ov-ledger-block" aria-label="清单完成度">
<h3>清单完成度</h3>
<div class="ov-body" id="ov-ledger-body">载入中……（GET /api/ledger）</div>
<p class="ov-note">done/total 直接取 /api/ledger 响应，不另行统计；清单缺失时 available=false 如实显示。</p>
</div>
<script>
(function () {
  var body = document.getElementById('ov-ledger-body');
  if (!body) { return; }
  var addRow = function (table, label, value) {
    var tr = document.createElement('tr');
    var th = document.createElement('th');
    th.textContent = label;
    var td = document.createElement('td');
    td.textContent = String(value);
    tr.appendChild(th);
    tr.appendChild(td);
    table.appendChild(tr);
  };
  fetch('/api/ledger').then(function (resp) {
    if (!resp.ok) {
      return resp.json().then(function (err) {
        throw new Error('HTTP ' + resp.status + ' ' + JSON.stringify(err));
      }, function () {
        throw new Error('HTTP ' + resp.status);
      });
    }
    return resp.json();
  }).then(function (data) {
    if (!data || typeof data.done !== 'number' || typeof data.total !== 'number') {
      throw new Error('响应形状不符（/api/ledger 缺 done/total 数字）');
    }
    body.textContent = '';
    var available = data.available === true;
    if (available && data.done === 0 && data.total === 0) {
      var emptyNote = document.createElement('p');
      emptyNote.className = 'ov-state muted';
      emptyNote.textContent = '清单为空（0 条）——尚无登记项';
      body.appendChild(emptyNote);
    }
    var state = document.createElement('p');
    state.className = 'ov-state ' + (available ? 'ok' : 'warn');
    state.textContent = available
      ? '可用（done ' + data.done + ' / total ' + data.total + '，与 /api/ledger 一致）'
      : '清单不可用（available=false，done ' + data.done + ' / total ' + data.total + '）';
    body.appendChild(state);
    var table = document.createElement('table');
    table.className = 'ov-table';
    addRow(table, '完成 done', data.done);
    addRow(table, '总数 total', data.total);
    addRow(table, '清单路径', data.path || '—');
    body.appendChild(table);
  }).catch(function (err) {
    body.textContent = '';
    var line = document.createElement('p');
    line.className = 'ov-state warn';
    line.textContent = '不可用: ' + (err && err.message ? err.message : String(err));
    body.appendChild(line);
  });
})();
</script>"""


def _render_recent_runs_block() -> str:
    """近期运行块（GET /api/runs/summaries）——最近一轮+总轮数，与 API 一致。"""
    return r"""<div class="ov-block" id="ov-recent-runs-block" aria-label="近期运行">
<h3>近期运行</h3>
<div class="ov-body" id="ov-recent-runs-body">载入中……（GET /api/runs/summaries）</div>
<p class="ov-note">服务端已按新建在前排序；本块取首行=最近一轮并注明总轮数（多 run 不聚合）。</p>
</div>
<script>
(function () {
  var body = document.getElementById('ov-recent-runs-body');
  if (!body) { return; }
  var addRow = function (table, label, value) {
    var tr = document.createElement('tr');
    var th = document.createElement('th');
    th.textContent = label;
    var td = document.createElement('td');
    td.textContent = String(value);
    tr.appendChild(th);
    tr.appendChild(td);
    table.appendChild(tr);
  };
  var fmtTime = function (ts) {
    if (typeof ts !== 'number' || !isFinite(ts)) { return '—'; }
    var tz = 'Asia/Shanghai';
    try {
      var saved = window.localStorage && window.localStorage.getItem('rf_console_tz');
      if (saved) { tz = saved; }
    } catch (e) {}
    var pad2 = function (n) { return (n < 10 ? '0' : '') + n; };
    var fixed = { 'Asia/Shanghai': [8, 'UTC+8'], 'UTC': [0, 'UTC'], 'Asia/Tokyo': [9, 'UTC+9'] };
    if (Object.prototype.hasOwnProperty.call(fixed, tz)) {
      var d = new Date(ts * 1000 + fixed[tz][0] * 3600000);
      return d.getUTCFullYear() + '-' + pad2(d.getUTCMonth() + 1) + '-' + pad2(d.getUTCDate())
        + ' ' + pad2(d.getUTCHours()) + ':' + pad2(d.getUTCMinutes()) + ':' + pad2(d.getUTCSeconds())
        + ' ' + fixed[tz][1];
    }
    try {
      var opt = { year: 'numeric', month: '2-digit', day: '2-digit',
        hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false };
      if (tz !== 'local') { opt.timeZone = tz; }
      var parts = new Intl.DateTimeFormat('en-CA', opt).formatToParts(new Date(ts * 1000));
      var m = {};
      parts.forEach(function (p) { if (p.type !== 'literal') { m[p.type] = p.value; } });
      var hh = m.hour === '24' ? '00' : m.hour;
      return m.year + '-' + m.month + '-' + m.day + ' ' + hh + ':' + m.minute + ':' + m.second
        + ' ' + (tz === 'local' ? '本地' : tz);
    } catch (err) {
      return new Date(ts * 1000).toISOString().replace('T', ' ').slice(0, 19) + ' UTC';
    }
  };
  var fmtFailure = function (row) {
    if (row.status === 'no_result') { return '无结果（result.json 缺失/损坏）'; }
    var levels = Array.isArray(row.failure_levels) ? row.failure_levels : [];
    if (!levels.length) { return '无失效记录'; }
    var values = levels.map(function (entry) {
      if (entry && typeof entry === 'object' && entry.failure_level_db !== undefined) {
        return String(entry.failure_level_db);
      }
      return '?';
    });
    return '有失效 ' + levels.length + ' 条（' + values.join(', ') + ' dB）';
  };
  fetch('/api/runs/summaries').then(function (resp) {
    if (!resp.ok) {
      return resp.json().then(function (err) {
        throw new Error('HTTP ' + resp.status + ' ' + JSON.stringify(err));
      }, function () {
        throw new Error('HTTP ' + resp.status);
      });
    }
    return resp.json();
  }).then(function (data) {
    if (!data || !Array.isArray(data.summaries)) {
      throw new Error('响应形状不符（/api/runs/summaries 缺 summaries 列表）');
    }
    body.textContent = '';
    var rows = data.summaries;
    if (!rows.length) {
      var empty = document.createElement('p');
      empty.className = 'ov-state muted';
      empty.textContent = '无记录（0 轮）——尚无运行摘要';
      body.appendChild(empty);
      return;
    }
    var row = rows[0];
    var count = typeof data.count === 'number' ? data.count : rows.length;
    var state = document.createElement('p');
    state.className = 'ov-state ' + (row.status === 'completed' ? 'ok' : 'muted');
    state.textContent = '最近一轮: ' + row.run_id + '（共 ' + count + ' 轮）';
    body.appendChild(state);
    var table = document.createElement('table');
    table.className = 'ov-table';
    addRow(table, '时间', fmtTime(row.started_at));
    addRow(table, '场景', row.scenario_name || '未知');
    addRow(table, '状态', row.status || '未知');
    addRow(table, '是否失效', fmtFailure(row));
    addRow(table, '报告', row.report_relpath ? '在位（' + row.report_relpath + '）' : '无');
    body.appendChild(table);
  }).catch(function (err) {
    body.textContent = '';
    var line = document.createElement('p');
    line.className = 'ov-state warn';
    line.textContent = '不可用: ' + (err && err.message ? err.message : String(err));
    body.appendChild(line);
  });
})();
</script>"""
