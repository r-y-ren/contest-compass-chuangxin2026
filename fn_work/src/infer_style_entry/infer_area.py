"""AI 页推理面板页区：ai 页 infer-panel 挂载点消费 POST /api/ai/infer 的
纯静态资产（HTML+内联 JS）——重写规约与签名意图详见 fn_docs/responsibility.md
（R67 AI 页区）。

产出口格（R67，纯静态资产，原生 fetch 自足——沿用 R60 build_report_view_area /
R63 build_dataset_area 的 serve_console 缺省装配注入模式）：

- ``#infer-panel`` 挂载点渲染推理表单：运行/条目标识（run_id，空=全库首条）
  → POST ``/api/ai/infer`` {'run_id': …}（服务端自动回落缺省模型——
  run 自带 models/ 优先，再回退全局 fn_work/models/style_classifier.json，
  R107）；
- 结果行：样式标签+置信度+模型版本+真值对照（truth.source/truth.style+
  hit 命中徽标——真值缺失如实「不可考」不虚构）；**域透传展示**（B84·域三十
  五 R152：结果行带 ``domain`` 键则展示「域：sim/真机/未定」——带则显示，
  无 domain 键的行不展示；predict_style 全链出 domain 归 B85）；
- 模型缺失→提示态上屏（note 含「先训练」指引原文），不报错拦页；
- 零外链：仅同源相对路径 fetch（/api/ai/infer）。
"""


def build_infer_area() -> str:
    """AI 页推理面板页区（纯静态资产 str，serve_console 缺省装配注入 ai 页）。

    Returns:
        ``<section id="infer-panel-area">``+内联 <style>/<script> 的区块资产
        str——JS 填充 ai 骨架页的 #infer-panel 挂载点；零外链。
    """
    return _BLOCK_TEMPLATE


#: 区块模板（纯静态，无令牌注入——推理结果运行期 fetch；r 前缀保 JS 原样）。
_BLOCK_TEMPLATE = r"""<section id="infer-panel-area" aria-label="AI 主动推理">
<style>
#infer-panel-area { margin: 0; padding: 18px 20px; border: 1px solid #dce4f0; border-radius: 10px; background: #fff; order: 1; }
#infer-panel-area h2 { font-size: 16px; color: #0f2a4a; margin: 0 0 8px; }
#infer-panel-area .ipa-status { color: #475569; font-size: 13px; margin: 4px 0 10px; overflow-wrap: anywhere; }
#infer-panel-area .ipa-error { color: #b91c1c; font-size: 13px; margin: 6px 0; font-weight: 600; overflow-wrap: anywhere; }
#infer-panel-area .ipa-guide { margin: 0 0 10px; padding: 10px 12px; background: #f0fdfa; border: 1px solid #99f6e4; border-radius: 8px; font-size: 12.5px; color: #115e59; line-height: 1.55; }
#infer-panel-area .ipa-form { display: flex; flex-direction: column; gap: 10px; margin: 8px 0 12px; padding: 12px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; }
#infer-panel-area .ipa-row { display: flex; flex-wrap: wrap; gap: 10px 14px; align-items: center; }
#infer-panel-area .ipa-field { display: inline-flex; align-items: center; gap: 6px; max-width: 100%; }
#infer-panel-area .ipa-field-grow { flex: 1 1 300px; min-width: 220px; }
#infer-panel-area .ipa-form label { font-size: 13px; color: #334155; font-weight: 500; white-space: nowrap; }
#infer-panel-area .ipa-form select, #infer-panel-area .ipa-form input { padding: 5px 9px; border: 1px solid #cbd5e1; border-radius: 6px; font-size: 13px; background: #fff; max-width: 100%; }
#infer-panel-area .ipa-form select#ipa-run-select { flex: 1 1 auto; min-width: 180px; }
#infer-panel-area .ipa-form select#ipa-local-select { flex: 1 1 auto; min-width: 180px; }
#infer-panel-area .ipa-form input#ipa-run-id { width: 220px; }
#infer-panel-area .ipa-form input#ipa-local-dir { flex: 1 1 200px; min-width: 160px; }
#infer-panel-area .ipa-form input#ipa-local-path { flex: 1 1 240px; min-width: 200px; }
#infer-panel-area .ipa-tabs { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 2px; }
#infer-panel-area .ipa-tab { padding: 4px 12px; border-radius: 999px; border: 1px solid #cbd5e1; background: #fff; color: #334155; font-size: 12.5px; font-weight: 600; cursor: pointer; }
#infer-panel-area .ipa-tab.active { background: #0f2a4a; border-color: #0f2a4a; color: #fff; }
#infer-panel-area .ipa-file-hint { font-size: 12px; color: #475569; }
#infer-panel-area .ipa-form button.ipa-primary { padding: 6px 20px; border: none; border-radius: 6px; background: #0d9488; color: #fff; font-weight: 600; cursor: pointer; font-size: 13px; }
#infer-panel-area .ipa-form button.ipa-primary:disabled { opacity: 0.55; cursor: not-allowed; }
#infer-panel-area .ipa-form button.ipa-sec { padding: 5px 10px; border: 1px solid #cbd5e1; border-radius: 6px; background: #fff; color: #0f2a4a; font-size: 12.5px; font-weight: 600; cursor: pointer; }
#infer-panel-area #ipa-result:not(:empty) { padding: 10px 14px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; }
#infer-panel-area .ipa-row-item { font-size: 13.5px; margin: 5px 0; }
#infer-panel-area .ipa-hit { color: #15803d; font-weight: 700; }
#infer-panel-area .ipa-miss { color: #b91c1c; font-weight: 700; }
#infer-panel-area .ipa-unknown { color: #64748b; }
</style>
<h2>主动干扰样式识别（真机 / 仿真自动分派）</h2>
<div class="ipa-guide">
  <strong>快速引导：</strong>无需记忆运行编号——直接按样式筛选并点选下方任一条<strong>已录制原始 IQ 的运行</strong>，再点<strong>「识别」</strong>即可提取 134 维频谱特征并对照标准答案判定命中率。
</div>
<p class="ipa-status" id="ipa-status">正在载入可识别的 SigMF 录音样本列表……</p>
<script>
(function () {
  var panel = document.getElementById('infer-panel');
  var section = document.getElementById('infer-panel-area');
  if (!panel) { return; }
  if (section && panel.parentNode && section !== panel.parentNode) {
    panel.parentNode.insertBefore(section, panel);
    section.appendChild(panel);
  }
  var statusLine = document.getElementById('ipa-status');
  var say = function (text, isError) {
    if (!statusLine) { return; }
    statusLine.textContent = text;
    statusLine.className = isError ? 'ipa-error' : 'ipa-status';
  };
  var allCards = [];
  var sourceMode = 'library';  // 'library' | 'upload' | 'local'

  var tabsBar = document.createElement('div');
  tabsBar.className = 'ipa-tabs';
  var tabButtons = {};
  [
    ['library', '① 库内样本选择'],
    ['upload', '② 上传自定义文件'],
    ['local', '③ 本机路径/目录扫描']
  ].forEach(function (item) {
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.id = 'ipa-tab-' + item[0];
    btn.className = 'ipa-tab' + (item[0] === sourceMode ? ' active' : '');
    btn.textContent = item[1];
    btn.addEventListener('click', function () { switchMode(item[0]); });
    tabButtons[item[0]] = btn;
    tabsBar.appendChild(btn);
  });

  var styleFilter = document.createElement('select');
  styleFilter.id = 'ipa-style-filter';
  var runSelect = document.createElement('select');
  runSelect.id = 'ipa-run-select';
  var refreshBtn = document.createElement('button');
  refreshBtn.id = 'ipa-refresh-runs'; refreshBtn.type = 'button'; refreshBtn.className = 'ipa-sec';
  refreshBtn.textContent = '刷新样本';

  var fileInput = document.createElement('input');
  fileInput.id = 'ipa-file-input'; fileInput.type = 'file';
  fileInput.multiple = true; fileInput.accept = '.sigmf-meta,.sigmf-data';
  var fileHint = document.createElement('span');
  fileHint.className = 'ipa-file-hint';
  fileHint.textContent = '请同时选定成对的 .sigmf-meta 与 .sigmf-data（≤64 MiB；无标准答案也可识别）';

  var localDirInput = document.createElement('input');
  localDirInput.id = 'ipa-local-dir'; localDirInput.placeholder = '输入目录扫描（留空默认 runs/ 目录）';
  var scanBtn = document.createElement('button');
  scanBtn.id = 'ipa-scan-dir'; scanBtn.type = 'button'; scanBtn.className = 'ipa-sec';
  scanBtn.textContent = '扫描目录';
  var localSelect = document.createElement('select');
  localSelect.id = 'ipa-local-select';
  var localPathInput = document.createElement('input');
  localPathInput.id = 'ipa-local-path';
  localPathInput.placeholder = '或直接粘贴本机 .sigmf-meta 完整路径';

  var modelSelect = document.createElement('select');
  modelSelect.id = 'ipa-model-select';
  var runInput = document.createElement('input');
  runInput.id = 'ipa-run-id'; runInput.placeholder = '运行编号 或 .sigmf-meta 路径';
  var inferBtn = document.createElement('button');
  inferBtn.id = 'ipa-infer'; inferBtn.type = 'button'; inferBtn.className = 'ipa-primary';
  inferBtn.textContent = '识别';

  var form = document.createElement('div'); form.className = 'ipa-form';
  form.appendChild(tabsBar);
  var addLabeled = function (parent, text, el, grow) {
    var wrap = document.createElement('span');
    wrap.className = 'ipa-field' + (grow ? ' ipa-field-grow' : '');
    var label = document.createElement('label'); label.textContent = text + '：';
    wrap.appendChild(label); wrap.appendChild(el);
    parent.appendChild(wrap);
  };

  var rowLib = document.createElement('div'); rowLib.className = 'ipa-row';
  addLabeled(rowLib, '样式过滤', styleFilter, false);
  addLabeled(rowLib, '录音样本', runSelect, true);
  rowLib.appendChild(refreshBtn);

  var rowUpload = document.createElement('div'); rowUpload.className = 'ipa-row';
  addLabeled(rowUpload, '选择 SigMF 文件对', fileInput, false);
  rowUpload.appendChild(fileHint);

  var rowLocal = document.createElement('div'); rowLocal.className = 'ipa-row';
  addLabeled(rowLocal, '扫描目录', localDirInput, false);
  rowLocal.appendChild(scanBtn);
  var rowLocal2 = document.createElement('div'); rowLocal2.className = 'ipa-row';
  addLabeled(rowLocal2, '本机配对文件', localSelect, true);
  addLabeled(rowLocal2, '直选路径', localPathInput, true);
  var localWrap = document.createElement('div');
  localWrap.style.cssText = 'display:flex;flex-direction:column;gap:8px;';
  localWrap.appendChild(rowLocal); localWrap.appendChild(rowLocal2);

  var row2 = document.createElement('div'); row2.className = 'ipa-row';
  addLabeled(row2, '指定模型', modelSelect, false);
  var manualWrap = document.createElement('span');
  manualWrap.className = 'ipa-field';
  var mLab = document.createElement('label'); mLab.textContent = '编号/路径兜底：';
  manualWrap.appendChild(mLab); manualWrap.appendChild(runInput);
  row2.appendChild(manualWrap);
  row2.appendChild(inferBtn);

  form.appendChild(rowLib);
  form.appendChild(rowUpload);
  form.appendChild(localWrap);
  form.appendChild(row2);
  panel.appendChild(form);

  var switchMode = function (mode) {
    sourceMode = mode;
    Object.keys(tabButtons).forEach(function (k) {
      tabButtons[k].className = 'ipa-tab' + (k === mode ? ' active' : '');
    });
    rowLib.style.display = mode === 'library' ? 'flex' : 'none';
    rowUpload.style.display = mode === 'upload' ? 'flex' : 'none';
    localWrap.style.display = mode === 'local' ? 'flex' : 'none';
    manualWrap.style.display = mode === 'library' ? 'inline-flex' : 'none';
    inferBtn.textContent = mode === 'upload' ? '上传并识别' : '识别';
    if (mode === 'local' && localSelect.options.length === 0) {
      scanLocalDir();
    }
  };
  switchMode('library');

  var resultMount = document.createElement('div');
  resultMount.id = 'ipa-result';
  panel.appendChild(resultMount);
  var row = function (text, cls) {
    var el = document.createElement('p'); el.className = 'ipa-row-item' + (cls ? ' ' + cls : '');
    el.textContent = text; return el;
  };
  // B84·域三十五 R152：结果行 domain 值→展示文案（sim/真机/未定——带则显示）。
  var domainText = function (d) {
    return {sim: 'sim', b210: '真机', undetermined: '未定'}[d] || d;
  };

  var renderRunOptions = function () {
    var wanted = styleFilter.value;
    var filtered = allCards.filter(function (c) {
      return !wanted || String(c.style || '') === wanted;
    });
    runSelect.textContent = '';
    var autoOpt = document.createElement('option');
    autoOpt.value = '';
    autoOpt.textContent = filtered.length
      ? ('自动取当前筛选首条（共 ' + filtered.length + ' 条可识别录音）')
      : '暂无已索引录音（点「刷新样本」重建索引或右侧手填编号）';
    runSelect.appendChild(autoOpt);
    filtered.slice().reverse().forEach(function (c) {
      var opt = document.createElement('option');
      opt.value = c.run_id || '';
      var freqTxt = c.freq_mhz != null ? (c.freq_mhz + 'MHz') : '?MHz';
      var bTxt = c.backend || '?';
      var noteTxt = c.note ? (' [' + c.note + ']') : '';
      opt.textContent = String(c.run_id) + ' · ' + String(c.style || '未知')
        + ' · ' + freqTxt + ' · ' + bTxt + noteTxt;
      runSelect.appendChild(opt);
    });
    if (filtered.length) {
      runSelect.selectedIndex = 1;  // 预选最新一条
    }
  };

  runSelect.addEventListener('change', function () {
    runInput.value = runSelect.value || '';
  });
  styleFilter.addEventListener('change', function () {
    renderRunOptions();
    runInput.value = runSelect.value || '';
  });

  var loadDatasetCards = function () {
    fetch('/api/dataset').then(function (resp) {
      return resp.ok ? resp.json() : null;
    }).then(function (data) {
      if (!data) { return; }
      allCards = Array.isArray(data.cards) ? data.cards : [];
      var prevStyle = styleFilter.value;
      var styles = [];
      allCards.forEach(function (c) {
        var st = c && c.style ? String(c.style) : '';
        if (st && st !== '未知' && styles.indexOf(st) < 0) { styles.push(st); }
      });
      styleFilter.textContent = '';
      var allOpt = document.createElement('option');
      allOpt.value = ''; allOpt.textContent = '全部样式 (' + allCards.length + ')';
      styleFilter.appendChild(allOpt);
      styles.forEach(function (st) {
        var opt = document.createElement('option');
        opt.value = st; opt.textContent = st;
        styleFilter.appendChild(opt);
      });
      if (prevStyle) { styleFilter.value = prevStyle; }
      renderRunOptions();
      if (runSelect.value) { runInput.value = runSelect.value; }
      if (data.index_status === 'missing') {
        say('数据集索引尚未建立——点「刷新样本」一键重建索引，或手填运行编号。');
      } else {
        say('已载入 ' + allCards.length + ' 条可识别录音（默认预选最新一条），点「识别」即刻验证。');
      }
    }).catch(function () {
      say('读取录音清单失败，仍可手动输入运行编号识别。');
    });
  };

  var loadModels = function () {
    var prev = modelSelect.value;
    fetch('/api/ai/models').then(function (resp) {
      return resp.ok ? resp.json() : null;
    }).then(function (data) {
      modelSelect.textContent = '';
      var defOpt = document.createElement('option');
      defOpt.value = '';
      defOpt.textContent = '自动按域匹配（推荐：run 自带 → 全局域模型）';
      modelSelect.appendChild(defOpt);
      var rows = (data && data.models) || [];
      rows.forEach(function (r) {
        var opt = document.createElement('option');
        opt.value = r.path || r.name;
        var lab = r.labels ? '（' + r.labels.length + '类）' : '';
        opt.textContent = r.name + lab;
        modelSelect.appendChild(opt);
      });
      if (prev) { modelSelect.value = prev; }
    }).catch(function () {});
  };

  refreshBtn.addEventListener('click', function () {
    refreshBtn.disabled = true;
    fetch('/api/dataset/rebuild', { method: 'POST' }).then(function (resp) {
      if (!resp.ok) { throw new Error('HTTP ' + resp.status); }
      return resp.json();
    }).then(function () {
      loadDatasetCards();
      window.dispatchEvent(new CustomEvent('ai-dataset-updated'));
    }).catch(function (err) {
      say('刷新录音清单失败: ' + err.message, true);
    }).finally(function () { refreshBtn.disabled = false; });
  });

  var scanLocalDir = function () {
    var d = (localDirInput.value || '').trim();
    var url = '/api/ai/local-sigmf' + (d ? ('?dir=' + encodeURIComponent(d)) : '');
    scanBtn.disabled = true;
    fetch(url).then(function (resp) {
      if (!resp.ok) { return resp.json().then(function (err) { throw new Error((err.detail && err.detail.error) || ('HTTP ' + resp.status)); }); }
      return resp.json();
    }).then(function (data) {
      var items = (data && data.items) || [];
      localSelect.textContent = '';
      var defOpt = document.createElement('option');
      defOpt.value = '';
      defOpt.textContent = items.length ? ('已发现 ' + items.length + ' 个 SigMF 文件（点选一条）') : '该目录下未找到成对 .sigmf-meta + .sigmf-data';
      localSelect.appendChild(defOpt);
      items.forEach(function (it) {
        var opt = document.createElement('option');
        opt.value = it.path;
        var mb = (it.size_bytes / (1024 * 1024)).toFixed(2) + ' MB';
        var st = it.truth_style ? (' · 真值:' + it.truth_style) : ' · 无标准答案';
        opt.textContent = it.name + ' (' + mb + st + ')';
        localSelect.appendChild(opt);
      });
      if (items.length) {
        localSelect.selectedIndex = 1;
        localPathInput.value = localSelect.value;
      }
      say('目录扫描完成（' + data.dir + '）：找到 ' + items.length + ' 对 SigMF 录音。');
    }).catch(function (err) {
      say('扫描目录失败: ' + err.message, true);
    }).finally(function () { scanBtn.disabled = false; });
  };
  scanBtn.addEventListener('click', scanLocalDir);
  localSelect.addEventListener('change', function () {
    if (localSelect.value) { localPathInput.value = localSelect.value; }
  });

  fileInput.addEventListener('change', function () {
    var files = Array.prototype.slice.call(fileInput.files || []);
    var metaF = files.find(function (f) { return f.name.endsWith('.sigmf-meta'); });
    var dataF = files.find(function (f) { return f.name.endsWith('.sigmf-data'); });
    if (metaF && dataF) {
      fileHint.textContent = '已就绪：' + metaF.name + ' + ' + dataF.name + ' (' + (dataF.size / (1024 * 1024)).toFixed(2) + ' MB)';
    } else {
      fileHint.textContent = '请同时选定 1 个 .sigmf-meta 与 1 个 .sigmf-data 文件（当前缺配对）';
    }
  });

  var readAsBase64 = function (file) {
    return new Promise(function (resolve, reject) {
      var reader = new FileReader();
      reader.onload = function () {
        var res = String(reader.result || '');
        var idx = res.indexOf('base64,');
        resolve(idx >= 0 ? res.slice(idx + 7) : res);
      };
      reader.onerror = function () { reject(new Error('读取文件失败: ' + file.name)); };
      reader.readAsDataURL(file);
    });
  };
  var readAsText = function (file) {
    return new Promise(function (resolve, reject) {
      var reader = new FileReader();
      reader.onload = function () { resolve(String(reader.result || '')); };
      reader.onerror = function () { reject(new Error('读取文本失败: ' + file.name)); };
      reader.readAsText(file, 'utf-8');
    });
  };

  var renderInferResult = function (data) {
    resultMount.textContent = '';
    if (data.domain != null) {
      resultMount.appendChild(row('域：' + domainText(data.domain)));
    }
    if (data.recognized) {
      var hitText;
      if (data.hit === true) { hitText = '命中'; }
      else if (data.hit === false) { hitText = '未命中'; }
      else { hitText = '不可考'; }
      var hitCls = data.hit === true ? 'ipa-hit' : (data.hit === false ? 'ipa-miss' : 'ipa-unknown');
      resultMount.appendChild(row('识别样式: ' + data.label + '（置信度 ' +
          (data.confidence != null ? data.confidence.toFixed(3) : '—') +
          '，模型 ' + (data.model_version || '?') + '）'));
      resultMount.appendChild(row('标准答案: ' + (data.truth.style || '不可考') +
          '（来源 ' + (data.truth.source || '无') + '）——对照' + hitText, hitCls));
      say('识别完成（源 ' + data.iq_source + '）。');
    } else {
      resultMount.appendChild(row('状态: ' + data.status + '——' + (data.note || '')));
      if (data.truth && data.truth.style) {
        resultMount.appendChild(row('标准答案: ' + data.truth.style +
            '（来源 ' + (data.truth.source || '无') + '）——对照不可考', 'ipa-unknown'));
      }
      say('识别未果（提示态，不阻塞）——详见结果行。');
    }
  };

  inferBtn.addEventListener('click', function () {
    if (sourceMode === 'upload') {
      var files = Array.prototype.slice.call(fileInput.files || []);
      var metaF = files.find(function (f) { return f.name.endsWith('.sigmf-meta'); });
      var dataF = files.find(function (f) { return f.name.endsWith('.sigmf-data'); });
      if (!metaF || !dataF) {
        say('请先同时选择 1 个 .sigmf-meta 和 1 个 .sigmf-data 文件。', true);
        return;
      }
      say('正在上传并提取 134 维谱特征……');
      inferBtn.disabled = true;
      Promise.all([readAsText(metaF), readAsBase64(dataF)]).then(function (pair) {
        var payload = { meta_name: metaF.name, meta_text: pair[0], data_name: dataF.name, data_base64: pair[1] };
        if (modelSelect.value) { payload.model = modelSelect.value; }
        return fetch('/api/ai/infer-upload', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload)
        });
      }).then(function (resp) {
        if (!resp.ok) { return resp.json().then(function (err) { throw new Error('HTTP ' + resp.status + ' ' + JSON.stringify(err)); }); }
        return resp.json();
      }).then(renderInferResult).catch(function (err) {
        say('上传识别失败: ' + err.message, true);
      }).finally(function () { inferBtn.disabled = false; });
      return;
    }

    var body = {};
    if (sourceMode === 'local') {
      var lp = (localPathInput.value || '').trim() || localSelect.value;
      if (!lp) {
        say('请先扫描目录点选一个 .sigmf-meta 文件，或粘贴本机路径。', true);
        return;
      }
      body.sigmf_path = lp;
    } else {
      var chosen = (runInput.value || '').trim() || runSelect.value;
      if (chosen && (chosen.indexOf('.sigmf-meta') >= 0 || chosen.indexOf('/') >= 0 || chosen.indexOf('\\') >= 0)) {
        body.sigmf_path = chosen;
      } else if (chosen) {
        body.run_id = chosen;
      } else if (styleFilter.value) {
        body.query = { style: styleFilter.value };
      } else {
        body.query = {};
      }
    }
    if (modelSelect.value) { body.model = modelSelect.value; }
    say('识别中……（自动完成滞回切段与 134 维谱特征推理）');
    inferBtn.disabled = true;
    fetch('/api/ai/infer', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    }).then(function (resp) {
      if (!resp.ok) { return resp.json().then(function (err) {
        throw new Error('HTTP ' + resp.status + ' ' + JSON.stringify(err));
      }); }
      return resp.json();
    }).then(renderInferResult).catch(function (err) {
      say('识别失败: ' + err.message, true);
    }).finally(function () { inferBtn.disabled = false; });
  });
  loadDatasetCards();
  loadModels();
  window.addEventListener('ai-models-updated', loadModels);
  window.addEventListener('ai-dataset-updated', loadDatasetCards);
})();
</script>
</section>
"""
