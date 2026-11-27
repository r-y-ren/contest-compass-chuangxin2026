"""数据页录音库页区：data 页 dataset-grid/filters 挂载点消费 GET /api/dataset 的
纯静态资产（HTML+内联 JS）——重写规约与签名意图详见 fn_docs/responsibility.md（R63
数据页区）。

产出口格（R63，纯静态资产，原生 fetch 自足，不依赖页面 Vue 实例——沿用 R57
edit_scenario_ui / R58 build_realtime_charts / R60 build_report_view_area / R61
build_run_list_area 的 serve_console 缺省装配注入模式）：

- 载入即 fetch ``/api/dataset``（无参数）→ SigMF 真值对卡片网格上屏
  ``#dataset-grid`` 挂载点：每卡样式/功率/时长/批次/运行来源/日期/后端字段
  （browse_dataset_library 卡片契约），外加「回放此条」按钮（R64 接线）；
- ``#filters`` 挂载点渲染筛选器：样式输入+日期起止输入+「筛选」按钮 →
  ``/api/dataset?style=&date_from=&date_to=``（卡片按真值过滤）；
- 索引未建（index_status='missing'）→ 状态行如实提示+「重建索引」按钮
  （POST /api/dataset/rebuild → 完成后重载卡片，不报错拦页）；
- 「回放此条」仅 replayable 卡可点 → POST /api/run/replay {'run_id': …} →
  202 返回操控台运行 id → 轮询 GET /api/runs/{id} 至终态（done/failed）上屏
  ——回放运行在实时曲线（/pages/index）与报告中心（/pages/reports）可见；
- R111：卡片只会上屏服务端给出的可回放卡（SigMF 成对且 data 非空）；
  ``#dsla-hidden-footer`` 页脚显示 ``footer``/``hidden_count``（「另有 N 条
  无录音记录未列出」）；卡片 ``note``（旧口径（无发射段））以提示行展示，
  保留回放按钮；
- 零外链：仅同源相对路径 fetch（/api/dataset、/api/dataset/rebuild、
  /api/run/replay、/api/runs/{id}），无任何 http(s) 外部资源引用
  （R56/R63 断网全可用口径）；
- R117：GET /api/dataset 非 ok（如 date_from/date_to 非 YYYYMMDD →400
  {'detail': {'field', 'error'}}）读响应体解析 detail（str 或 {field,error}
  dict 两形态）服务端原文上屏错误行；解析失败兜底 HTTP 状态码+通用口径提示。
"""

#: 卡片网格元素 class（e2e/页区协作锚点；模板内字面引用与此常量同值）。
DATASET_CARD_CLASS = "dataset-card"


def build_dataset_area() -> str:
    """数据页录音库页区（纯静态资产 str，serve_console 缺省装配注入 data 页）。

    Returns:
        ``<section id="dataset-library-area">``+内联 <style>/<script> 的区块资产
        str——JS 填充 data 骨架页的 #dataset-grid/#filters 挂载点；零外链
        （站内相对路径自足）。
    """
    return _BLOCK_TEMPLATE


#: 区块模板（纯静态，无令牌注入——数据运行期 fetch；r 前缀保 JS 原样）。
_BLOCK_TEMPLATE = r"""<section id="dataset-library-area" aria-label="录音库与数据集浏览">
<style>
#dataset-library-area { margin: 0; padding: 18px 20px; border: 1px solid #dce4f0; border-radius: 10px; background: #fff; }
#dataset-library-area h2 { font-size: 16px; color: #0f2a4a; margin: 0 0 8px; }
#dataset-library-area .dsla-status { color: #64748b; font-size: 13px; margin: 4px 0; }
#dataset-library-area .dsla-error { color: #b91c1c; font-size: 13.5px; margin: 6px 0; font-weight: 600; }
#dataset-library-area .dsla-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px 14px;
  align-items: center;
  justify-content: space-between;
  padding: 12px 14px;
  margin: 10px 0 14px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
}
#dataset-library-area #filters { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
#dataset-library-area #filters label { font-size: 13px; color: #334155; font-weight: 500; }
#dataset-library-area #filters input,
#dataset-library-area #dsla-card-search { padding: 5px 9px; border: 1px solid #cbd5e1; border-radius: 6px; font-size: 13px; background: #fff; }
#dataset-library-area #dsla-card-search { min-width: 220px; flex: 1 1 220px; max-width: 340px; }
#dataset-library-area #filters button { padding: 5px 14px; border: none; border-radius: 6px; background: #0f2a4a; color: #fff; font-size: 13px; font-weight: 600; cursor: pointer; }
#dataset-library-area #filters button#dsla-rebuild { background: #0d9488; }
#dataset-library-area .dsla-pager { display: flex; align-items: center; gap: 8px; margin: 0; font-size: 13px; color: #475569; }
#dataset-library-area .dsla-pager button { padding: 4px 12px; border: 1px solid #cbd5e1; border-radius: 6px; background: #fff; color: #1e293b; cursor: pointer; }
#dataset-library-area .dsla-pager button:disabled { opacity: 0.45; cursor: not-allowed; }
#dataset-library-area #dataset-grid,
#dataset-library-area .dsla-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(250px, 1fr));
  gap: 12px;
}
#dataset-library-area .dataset-card {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  border: 1px solid #dce4f0;
  border-radius: 8px;
  padding: 12px 14px;
  background: #fcfdff;
  font-size: 12.5px;
  transition: border-color 0.15s, box-shadow 0.15s;
}
#dataset-library-area .dataset-card:hover { border-color: #0d9488; box-shadow: 0 2px 8px rgba(13, 148, 136, 0.08); }
#dataset-library-area .dataset-card h3 { margin: 0 0 8px; font-size: 13.5px; color: #0f2a4a; border-bottom: 1px solid #eef2f7; padding-bottom: 6px; word-break: break-word; }
#dataset-library-area .dataset-card dl { margin: 0; display: grid; grid-template-columns: 74px 1fr; gap: 3px 8px; }
#dataset-library-area .dataset-card dt { color: #64748b; }
#dataset-library-area .dataset-card dd { margin: 0; color: #1e293b; font-weight: 500; overflow-wrap: anywhere; }
#dataset-library-area .dataset-card button.replay-btn { margin-top: 10px; width: 100%; padding: 6px 12px; border: none; border-radius: 6px; background: #0d9488; color: #fff; font-weight: 600; cursor: pointer; }
#dataset-library-area .dataset-card button.replay-btn:hover:not(:disabled) { background: #0f766e; }
#dataset-library-area .dataset-card button.replay-btn:disabled { background: #e2e8f0; color: #94a3b8; cursor: not-allowed; }
#dataset-library-area .dsla-legacy-note { margin: 6px 0 0; padding: 4px 8px; border-left: 3px solid #d97706; background: #fef3c7; color: #92400e; font-size: 11.5px; border-radius: 3px; }
#dataset-library-area .dsla-footer { color: #64748b; font-size: 12px; margin: 4px 0 0; }
</style>
<h2>录音库与数据集浏览（SigMF 配对回放）</h2>
<p class="dsla-status" id="dsla-status">载入数据集索引中……</p>
<p class="dsla-footer" id="dsla-hidden-footer"></p>
<div class="dsla-toolbar" id="dsla-toolbar">
  <div id="dsla-filters-slot"></div>
  <input type="search" id="dsla-card-search" placeholder="快速搜索运行编号 / 样式…" aria-label="搜索录音卡">
  <p class="dsla-pager" id="dsla-pager">
    <button id="dsla-prev" disabled>上一页</button>
    <span id="dsla-range"></span>
    <button id="dsla-next" disabled>下一页</button>
  </p>
</div>
<script>
(function () {
  var grid = document.getElementById('dataset-grid');
  var filtersMount = document.getElementById('filters');
  var section = document.getElementById('dataset-library-area');
  var filtersSlot = document.getElementById('dsla-filters-slot');
  var statusLine = document.getElementById('dsla-status');
  var hiddenFooter = document.getElementById('dsla-hidden-footer');
  if (!grid || !filtersMount) { return; }
  if (section && grid.parentNode && section !== grid.parentNode) {
    grid.parentNode.insertBefore(section, filtersMount);
    if (filtersSlot) { filtersSlot.appendChild(filtersMount); }
    grid.classList.add('dsla-grid');
    section.appendChild(grid);
  }
  var say = function (text, isError) {
    if (!statusLine) { return; }
    statusLine.textContent = text;
    statusLine.className = isError ? 'dsla-error' : 'dsla-status';
  };
  // R117：非 ok 响应体 detail 透出——AppError→400 JSON {'detail': {'field',
  // 'error'}}（create_console_app 统一处理器），detail 也可能是 str（框架/其他
  // 路由）；逐层解析取服务端原文（err.detailText 标记已带原文），解析失败
  // 兜底 'HTTP <status>'（无标记→调用方补通用提示）。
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
  // ---- 筛选器（#filters 挂载点）：样式/日期 → /api/dataset 查询参数 ----
  var styleInput = document.createElement('input');
  styleInput.id = 'dsla-style'; styleInput.placeholder = '样式如 tone';
  var fromInput = document.createElement('input');
  fromInput.id = 'dsla-date-from'; fromInput.placeholder = '起始 YYYYMMDD';
  var toInput = document.createElement('input');
  toInput.id = 'dsla-date-to'; toInput.placeholder = '截止 YYYYMMDD';
  var filterBtn = document.createElement('button');
  filterBtn.id = 'dsla-apply'; filterBtn.type = 'button'; filterBtn.textContent = '筛选';
  filterBtn.addEventListener('click', function () { load(); });
  var rebuildBtn = document.createElement('button');
  rebuildBtn.id = 'dsla-rebuild'; rebuildBtn.type = 'button'; rebuildBtn.textContent = '重建索引';
  rebuildBtn.addEventListener('click', function () { rebuild(); });
  [['样式', styleInput], ['日期起', fromInput], ['日期止', toInput]].forEach(function (pair) {
    var label = document.createElement('label'); label.textContent = pair[0] + '：';
    filtersMount.appendChild(label); filtersMount.appendChild(pair[1]);
  });
  filtersMount.appendChild(filterBtn);
  filtersMount.appendChild(rebuildBtn);
  var query = function () {
    var parts = [];
    if (styleInput.value.trim()) { parts.push('style=' + encodeURIComponent(styleInput.value.trim())); }
    if (fromInput.value.trim()) { parts.push('date_from=' + encodeURIComponent(fromInput.value.trim())); }
    if (toInput.value.trim()) { parts.push('date_to=' + encodeURIComponent(toInput.value.trim())); }
    return parts.length ? '?' + parts.join('&') : '';
  };
  // ---- 回放按钮（R64 接线）：POST /api/run/replay → 轮询 /api/runs/{id} ----
  var replay = function (runId) {
    fetch('/api/run/replay', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ run_id: runId })
    }).then(function (resp) {
      if (!resp.ok) { return resp.json().then(function (err) {
        throw new Error('HTTP ' + resp.status + ' ' + JSON.stringify(err));
      }); }
      return resp.json();
    }).then(function (data) {
      say('回放已发起（运行 ' + data.run_id + '，源自 ' + data.replay_of + '）——轮询终态中……');
      var poll = function () {
        fetch('/api/runs/' + encodeURIComponent(data.run_id)).then(function (resp) { return resp.json(); })
          .then(function (entry) {
            if (entry.status === 'running') { setTimeout(poll, 500); return; }
            if (entry.status === 'done') {
              var result = entry.result || {};
              say('回放完成：运行 ' + data.run_id + ' status=' + result.status +
                  ' exit_code=' + result.exit_code + '（实时曲线/报告中心可见）');
            } else {
              say('回放失败：运行 ' + data.run_id + ' ' + (entry.error || 'unknown'), true);
            }
          }).catch(function (err) { say('回放状态轮询失败: ' + err.message, true); });
      };
      setTimeout(poll, 500);
    }).catch(function (err) { say('回放发起失败: ' + err.message, true); });
  };
  // ---- 卡片渲染（browse_dataset_library 卡片契约） ----
  var card = function (row) {
    var box = document.createElement('div');
    box.className = 'dataset-card';
    box.setAttribute('data-run', row.run_id);
    box.setAttribute('data-style', row.style);
    var head = document.createElement('h3');
    head.textContent = '录音 ' + row.source_run;
    box.appendChild(head);
    var dl = document.createElement('dl');
    var add = function (term, text) {
      var dt = document.createElement('dt'); dt.textContent = term;
      var dd = document.createElement('dd'); dd.textContent = text;
      dl.appendChild(dt); dl.appendChild(dd);
    };
    add('样式', row.style);
    add('功率(dBm)', row.power_dbm === null || row.power_dbm === undefined ? '—' : String(row.power_dbm));
    add('时长(s)', row.duration_s === null || row.duration_s === undefined ? '—' : String(row.duration_s));
    add('批次', row.batch_key || '—');
    add('运行来源', row.source_run);
    add('日期', row.date || '—');
    add('后端', row.backend);
    add('频点(MHz)', row.freq_mhz === null || row.freq_mhz === undefined ? '—' : String(row.freq_mhz));
    box.appendChild(dl);
    if (row.note) {  // R111：旧口径（无发射段）录音保留回放但明示提示
      var note = document.createElement('p');
      note.className = 'dsla-legacy-note';
      note.textContent = row.note + '——录音仅含底噪，回放保留';
      box.appendChild(note);
    }
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'replay-btn';
    btn.textContent = '回放此条';
    btn.disabled = !row.replayable;
    if (!row.replayable) { btn.title = '录音 .sigmf-meta/.sigmf-data 真值对不完整，不可回放'; }
    btn.addEventListener('click', function () { replay(row.run_id); });
    box.appendChild(btn);
    return box;
  };
  // ---- R149 卡片分页+本地搜索（域三十四 B83）----
  var CARD_PAGE = 20;
  var allCards = [];
  var cardFiltered = [];
  var cardIdx = 0;
  var cardSearchBox = document.getElementById('dsla-card-search');
  var renderCardPage = function () {
    grid.textContent = '';
    if (!cardFiltered.length) {
      document.getElementById('dsla-prev').disabled = true;
      document.getElementById('dsla-next').disabled = true;
      document.getElementById('dsla-range').textContent = '0 条';
      say('（无匹配卡片）——清空搜索恢复。');
      return;
    }
    var from = cardIdx * CARD_PAGE;
    cardFiltered.slice(from, from + CARD_PAGE).forEach(function (row) {
      grid.appendChild(card(row));
    });
    var to = Math.min(from + CARD_PAGE, cardFiltered.length);
    say('第 ' + (from + 1) + '–' + to + ' 条 / 共 ' + cardFiltered.length
      + ' 条可回放录音匹配当前筛选（每页 ' + CARD_PAGE + ' 张）。');
    document.getElementById('dsla-prev').disabled = cardIdx === 0;
    document.getElementById('dsla-next').disabled = to >= cardFiltered.length;
    document.getElementById('dsla-range').textContent =
      '第 ' + (from + 1) + '–' + to + ' 条 / 共 ' + cardFiltered.length + ' 条';
  };
  var applyCardFilter = function (q) {
    if (!q) { cardFiltered = allCards; }
    else {
      cardFiltered = allCards.filter(function (row) {
        return (String(row.run_id || row.source_run || '').indexOf(q) >= 0)
          || (String(row.style || '').indexOf(q) >= 0);
      });
    }
    cardIdx = 0;
    renderCardPage();
  };
  if (cardSearchBox) {
    var cardDebounce = null;
    cardSearchBox.addEventListener('input', function () {
      if (cardDebounce) { clearTimeout(cardDebounce); }
      var q = cardSearchBox.value;
      cardDebounce = setTimeout(function () { applyCardFilter(q); }, 300);
    });
  }
  document.getElementById('dsla-prev').addEventListener('click', function () {
    if (cardIdx > 0) { cardIdx -= 1; renderCardPage(); }
  });
  document.getElementById('dsla-next').addEventListener('click', function () {
    if ((cardIdx + 1) * CARD_PAGE < cardFiltered.length) { cardIdx += 1; renderCardPage(); }
  });

  // ---- 载入（当前筛选条件）----
  var load = function () {
    say('载入数据集卡片中……');
    fetch('/api/dataset' + query()).then(function (resp) {
      if (!resp.ok) {
        // R117：读响应体取 detail 原文（str 或 {field,error} dict）上屏；体
        // 不可读（空/非 JSON）兜底 HTTP 状态——不再只显示通用"条件非法"。
        return resp.json().catch(function () { return null; }).then(function (body) {
          var info = detailText(resp.status, body);
          var err = new Error(info.text);
          err.detailShown = info.hasDetail;
          throw err;
        });
      }
      return resp.json();
    }).then(function (data) {
      grid.textContent = '';
      var hidden = Number(data && data.hidden_count) || 0;
      if (hiddenFooter) {
        // R111：页脚如实显示未列出的无录音记录条数（服务端 footer 文案优先）。
        hiddenFooter.textContent = (data && data.footer) ||
          (hidden > 0 ? '另有 ' + hidden + ' 条无录音记录未列出' : '');
      }
      if (data.index_status === 'missing') {
        say(data.hint || '数据集索引未建——先点「重建索引」。');
        return;
      }
      var rows = (data && data.cards) || [];
      if (!rows.length) {
        say('无匹配可回放录音（共 ' + (data.total || 0) + ' 条在库'
          + (hidden > 0 ? '，另有 ' + hidden + ' 条无录音记录未列出' : '')
          + '）——调整筛选或重建索引。');
        return;
      }
      // R149·域三十三→三十四（B83）：卡片前端分页——服务端可回放集全量在
      // 客户端，每页 20 切片；本地搜索（run_id/样式子串）命中集内翻页；上方
      // hidden footer 语义零变（服务端无录音过滤≠分页——两行文案分开）。
      allCards = rows;
      applyCardFilter(cardSearchBox && cardSearchBox.value ? cardSearchBox.value : '');
    }).catch(function (err) {
      // R117：已取到服务端 detail 原文→原样上屏；否则（网络错/体不可读）补
      // 通用口径提示兜底。
      say('数据集载入失败: ' + err.message +
          (err.detailShown ? '' : '——400=条件非法/未配置，500=索引读失败'), true);
    });
  };
  // ---- 重建（index_dataset rebuild 口径：POST /api/dataset/rebuild）----
  var rebuild = function () {
    say('索引重建中……（扫描运行目录根，秒级）');
    fetch('/api/dataset/rebuild', { method: 'POST' }).then(function (resp) {
      if (!resp.ok) { throw new Error('HTTP ' + resp.status); }
      return resp.json();
    }).then(function (data) {
      say('索引重建完成：收录 ' + (data.rebuilt || 0) + ' 条，跳过 ' + (data.skipped || 0) + ' 个无效运行。');
      load();
    }).catch(function (err) { say('索引重建失败: ' + err.message, true); });
  };
  load();
})();
</script>
</section>
"""
