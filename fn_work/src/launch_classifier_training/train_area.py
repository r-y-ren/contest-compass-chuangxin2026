"""AI 页训练面板页区：ai 页 train-panel 挂载点消费 POST /api/ai/train+
GET /api/ai/train/{task_id}+GET /api/ai/models 的纯静态资产（HTML+内联 JS）——
重写规约与签名意图详见 fn_docs/responsibility.md（R65 AI 页区）。

产出口径（R65，纯静态资产，原生 fetch 自足，不依赖页面 Vue 实例——沿用 R57
edit_scenario_ui / R60 build_report_view_area / R63 build_dataset_area 的
serve_console 缺省装配注入模式）：

- ``#train-panel`` 挂载点渲染训练表单：样式筛选（style，空=全量）+执行地
  （remote/local）+dry_run 复选 → POST ``/api/ai/train`` {'query': {'style': …},
  'where', 'dry_run'} → 202 任务句柄 → 轮询 GET ``/api/ai/train/{task_id}``
  至终态（done 附 labels/n_samples/dispatched；failed 附拒训原因原文上屏）；
- 模型列表：载入即 GET ``/api/ai/models`` → 模型条目行（名称/标签/大小/
  修改时间）——未训练（空列表）如实提示不报错；
- 零外链：仅同源相对路径 fetch（/api/ai/train、/api/ai/train/{task_id}、
  /api/ai/models），无任何 http(s) 外部资源引用（R56 断网全可用口径）。
"""

#: 模型列表容器元素 class（页区协作锚点；模板内字面引用与此常量同值）。
MODEL_ROW_CLASS = "model-row"


def build_train_area() -> str:
    """AI 页训练面板页区（纯静态资产 str，serve_console 缺省装配注入 ai 页）。

    Returns:
        ``<section id="train-panel-area">``+内联 <style>/<script> 的区块资产
        str——JS 填充 ai 骨架页的 #train-panel 挂载点；零外链（站内相对路径
        自足）。
    """
    return _BLOCK_TEMPLATE


#: 区块模板（纯静态，无令牌注入——任务/模型运行期 fetch；r 前缀保 JS 原样）。
_BLOCK_TEMPLATE = r"""<section id="train-panel-area" aria-label="AI 训练任务">
<style>
#train-panel-area { margin: 0; padding: 18px 20px; border: 1px solid #dce4f0; border-radius: 10px; background: #fff; order: 3; grid-column: 1 / -1; }
#train-panel-area h2 { font-size: 16px; color: #0f2a4a; margin: 0 0 8px; }
#train-panel-area .tpa-status { color: #475569; font-size: 13px; margin: 4px 0 10px; overflow-wrap: anywhere; }
#train-panel-area .tpa-error { color: #b91c1c; font-size: 13px; margin: 6px 0; font-weight: 600; overflow-wrap: anywhere; }
#train-panel-area .tpa-guide { margin: 0 0 10px; padding: 10px 12px; background: #eff6ff; border: 1px solid #bfdbfe; border-radius: 8px; font-size: 12.5px; color: #1e3a8a; line-height: 1.55; }
#train-panel-area .tpa-dataset-bar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 10px; padding: 8px 10px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; font-size: 12.5px; color: #334155; }
#train-panel-area .tpa-btn-sec { padding: 4px 10px; border: 1px solid #cbd5e1; border-radius: 6px; background: #fff; color: #0f2a4a; font-size: 12.5px; font-weight: 600; cursor: pointer; }
#train-panel-area .tpa-btn-sec:hover { background: #f1f5f9; }
#train-panel-area .tpa-form { display: flex; flex-direction: column; gap: 10px; margin: 8px 0 12px; padding: 12px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; }
#train-panel-area .tpa-row { display: flex; flex-wrap: wrap; gap: 10px 14px; align-items: center; }
#train-panel-area .tpa-field { display: inline-flex; align-items: center; gap: 6px; }
#train-panel-area .tpa-form label { font-size: 13px; color: #334155; font-weight: 500; white-space: nowrap; }
#train-panel-area .tpa-form select, #train-panel-area .tpa-form input[type="text"], #train-panel-area .tpa-form input[type="number"] { padding: 5px 9px; border: 1px solid #cbd5e1; border-radius: 6px; font-size: 13px; background: #fff; }
#train-panel-area .tpa-remote-drawer { margin: 4px 0 0; padding: 12px; background: #fff; border: 1px dashed #94a3b8; border-radius: 8px; }
#train-panel-area .tpa-remote-drawer[hidden] { display: none; }
#train-panel-area .tpa-tutorial { margin: 10px 0 0; padding: 10px 12px; background: #fefce8; border: 1px solid #fde68a; border-radius: 6px; font-size: 12.5px; color: #713f12; line-height: 1.6; }
#train-panel-area .tpa-tutorial ul { margin: 4px 0 0; padding-left: 18px; }
#train-panel-area .tpa-remote-status { font-size: 12.5px; margin: 8px 0 0; color: #334155; }
#train-panel-area .tpa-chips { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
#train-panel-area .tpa-chip { padding: 3px 10px; border-radius: 999px; border: 1px solid #cbd5e1; background: #fff; color: #334155; font-size: 12px; cursor: pointer; user-select: none; }
#train-panel-area .tpa-chip.active { background: #0f2a4a; border-color: #0f2a4a; color: #fff; font-weight: 600; }
#train-panel-area .tpa-form button.tpa-primary { padding: 6px 16px; border: none; border-radius: 6px; background: #0f2a4a; color: #fff; font-weight: 600; cursor: pointer; font-size: 13px; }
#train-panel-area .tpa-form button.tpa-primary:disabled { opacity: 0.55; cursor: not-allowed; }
#train-panel-area ul.tpa-models { margin: 8px 0 0; padding: 0; list-style: none; font-size: 13px; display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 8px; }
#train-panel-area li.model-row { padding: 8px 12px; border: 1px solid #e2e8f0; border-radius: 6px; background: #fcfdff; overflow-wrap: anywhere; }
#train-panel-area li.model-row .tpa-model-title { font-weight: 700; color: #0f2a4a; }
#train-panel-area li.model-row .tpa-model-meta { font-size: 12px; color: #64748b; margin-top: 2px; }
#train-panel-area li.model-row .tpa-labels { color: #15803d; font-size: 12px; margin-top: 2px; }
</style>
<h2>样式分类器训练与已落盘模型库</h2>
<div class="tpa-guide">
  <strong>快速引导：</strong>无需记忆样式名——直接点选下方样式胶囊、选好数据域与执行地（本机选 <strong>local</strong>），即可刷新训练模型；新跑完的实验点右侧「刷新数据集索引」即可纳入训练与上方识别清单。
</div>
<p class="tpa-status" id="tpa-status">模型列表与数据集索引载入中……</p>
<script>
(function () {
  var panel = document.getElementById('train-panel');
  var section = document.getElementById('train-panel-area');
  if (!panel) { return; }
  if (section && panel.parentNode && section !== panel.parentNode) {
    panel.parentNode.insertBefore(section, panel);
    section.appendChild(panel);
  }
  var statusLine = document.getElementById('tpa-status');
  var say = function (text, isError) {
    if (!statusLine) { return; }
    statusLine.textContent = text;
    statusLine.className = isError ? 'tpa-error' : 'tpa-status';
  };
  var KNOWN_STYLES = ['tone', 'bandlimited_noise', 'sweep', 'chirp', 'pulse', 'partial_band'];
  var selectedStyles = {};  // 空对象 = 全量样式
  var datasetBar = document.createElement('div');
  datasetBar.className = 'tpa-dataset-bar';
  var datasetSummary = document.createElement('span');
  datasetSummary.id = 'tpa-ds-summary';
  datasetSummary.textContent = '数据集索引检测中…';
  var rebuildBtn = document.createElement('button');
  rebuildBtn.id = 'tpa-rebuild-ds'; rebuildBtn.type = 'button'; rebuildBtn.className = 'tpa-btn-sec';
  rebuildBtn.textContent = '刷新数据集索引';
  datasetBar.appendChild(datasetSummary);
  datasetBar.appendChild(rebuildBtn);
  panel.appendChild(datasetBar);

  // ---- 训练表单：可点样式胶囊 + 数据域选择 + 执行地（local 优先） + dry_run ----
  var chipsWrap = document.createElement('div');
  chipsWrap.className = 'tpa-chips'; chipsWrap.id = 'tpa-style-chips';
  var styleHint = document.createElement('span');
  styleHint.style.cssText = 'font-size:12px;color:#64748b;';

  var domainSel = document.createElement('select');
  domainSel.id = 'tpa-domain';
  [
    ['', '全部数据（默认写入真机域模型）'],
    ['B210Backend', '仅真机样本 (B210Backend → style_classifier.json)'],
    ['SimBackend', '仅仿真样本 (SimBackend → style_classifier_sim.json)']
  ].forEach(function (item) {
    var opt = document.createElement('option');
    opt.value = item[0]; opt.textContent = item[1];
    domainSel.appendChild(opt);
  });

  var whereSel = document.createElement('select');
  whereSel.id = 'tpa-where';
  [
    ['local', 'local（本机 CPU 训练，推荐）'],
    ['remote', 'remote（远端算力机）']
  ].forEach(function (item) {
    var opt = document.createElement('option');
    opt.value = item[0]; opt.textContent = item[1];
    whereSel.appendChild(opt);
  });

  var dryBox = document.createElement('input');
  dryBox.id = 'tpa-dry-run'; dryBox.type = 'checkbox';
  var dryLabel = document.createElement('label');
  var dryInner = document.createElement('span'); dryInner.textContent = ' dry_run（只演练，不真派发/不写盘）';
  dryLabel.appendChild(dryBox); dryLabel.appendChild(dryInner);

  var trainBtn = document.createElement('button');
  trainBtn.id = 'tpa-start'; trainBtn.type = 'button'; trainBtn.className = 'tpa-primary';
  trainBtn.textContent = '发起训练';

  var form = document.createElement('div'); form.className = 'tpa-form';
  var row1 = document.createElement('div'); row1.className = 'tpa-row';
  var l1 = document.createElement('label'); l1.textContent = '训练样式：';
  row1.appendChild(l1); row1.appendChild(chipsWrap); row1.appendChild(styleHint);
  var row2 = document.createElement('div'); row2.className = 'tpa-row';
  var addLabeled = function (parent, text, el) {
    var wrap = document.createElement('span'); wrap.className = 'tpa-field';
    var label = document.createElement('label'); label.textContent = text + '：';
    wrap.appendChild(label); wrap.appendChild(el);
    parent.appendChild(wrap);
  };
  addLabeled(row2, '数据域', domainSel);
  addLabeled(row2, '执行地', whereSel);
  var remoteToggleBtn = document.createElement('button');
  remoteToggleBtn.id = 'tpa-remote-toggle'; remoteToggleBtn.type = 'button'; remoteToggleBtn.className = 'tpa-btn-sec';
  remoteToggleBtn.textContent = 'Remote 配置与教程 ▾';
  row2.appendChild(remoteToggleBtn);

  var remoteDrawer = document.createElement('div');
  remoteDrawer.id = 'tpa-remote-drawer'; remoteDrawer.className = 'tpa-remote-drawer'; remoteDrawer.hidden = true;
  var rMode = document.createElement('select'); rMode.id = 'tpa-r-mode';
  [['remote-compute', 'remote-compute CLI（标准协议）'], ['ssh', 'SSH 远程算力机配置']].forEach(function (it) {
    var o = document.createElement('option'); o.value = it[0]; o.textContent = it[1]; rMode.appendChild(o);
  });
  var rCli = document.createElement('input'); rCli.type = 'text'; rCli.id = 'tpa-r-cli'; rCli.placeholder = 'remote-compute';
  var rEntry = document.createElement('input'); rEntry.type = 'text'; rEntry.id = 'tpa-r-entry'; rEntry.placeholder = 'seven_cls.train';
  var rNfft = document.createElement('input'); rNfft.type = 'number'; rNfft.id = 'tpa-r-nfft'; rNfft.style.width = '76px';
  var rMin = document.createElement('input'); rMin.type = 'number'; rMin.id = 'tpa-r-min'; rMin.style.width = '76px';
  var rHost = document.createElement('input'); rHost.type = 'text'; rHost.id = 'tpa-r-host'; rHost.placeholder = '如 192.168.1.50 或 wsl';
  var rPort = document.createElement('input'); rPort.type = 'number'; rPort.id = 'tpa-r-port'; rPort.style.width = '72px';
  var rUser = document.createElement('input'); rUser.type = 'text'; rUser.id = 'tpa-r-user'; rUser.placeholder = 'SSH 用户名'; rUser.style.width = '110px';
  var rDir = document.createElement('input'); rDir.type = 'text'; rDir.id = 'tpa-r-workdir'; rDir.placeholder = '远端工程路径';
  var rPy = document.createElement('input'); rPy.type = 'text'; rPy.id = 'tpa-r-python'; rPy.placeholder = 'python3 或 .venv/bin/python';

  var rRow1 = document.createElement('div'); rRow1.className = 'tpa-row';
  addLabeled(rRow1, '派发方式', rMode);
  addLabeled(rRow1, 'CLI 命令', rCli);
  addLabeled(rRow1, '入口模块', rEntry);
  addLabeled(rRow1, 'nfft', rNfft);
  addLabeled(rRow1, '最少样本', rMin);

  var rRow2 = document.createElement('div'); rRow2.className = 'tpa-row'; rRow2.style.marginTop = '8px';
  addLabeled(rRow2, 'SSH 主机', rHost);
  addLabeled(rRow2, '端口', rPort);
  addLabeled(rRow2, '用户名', rUser);
  addLabeled(rRow2, '远端目录', rDir);
  addLabeled(rRow2, 'Python', rPy);

  var rRow3 = document.createElement('div'); rRow3.className = 'tpa-row'; rRow3.style.marginTop = '8px';
  var saveRemoteBtn = document.createElement('button');
  saveRemoteBtn.id = 'tpa-r-save'; saveRemoteBtn.type = 'button'; saveRemoteBtn.className = 'tpa-btn-sec';
  saveRemoteBtn.textContent = '保存远程配置';
  var probeRemoteBtn = document.createElement('button');
  probeRemoteBtn.id = 'tpa-r-probe'; probeRemoteBtn.type = 'button'; probeRemoteBtn.className = 'tpa-btn-sec';
  probeRemoteBtn.textContent = '探测连通性';
  rRow3.appendChild(saveRemoteBtn); rRow3.appendChild(probeRemoteBtn);

  var remoteStatus = document.createElement('p');
  remoteStatus.id = 'tpa-remote-status'; remoteStatus.className = 'tpa-remote-status';
  remoteStatus.textContent = '提示：保存后的远程参数会在执行地选 remote 时随 hyperparams 自动带上。';

  var tutorialBox = document.createElement('div');
  tutorialBox.className = 'tpa-tutorial';
  tutorialBox.innerHTML = '<strong>Remote 远程训练教程引导：</strong>'
    + '<ul>'
    + '<li><strong>何时选 local vs remote：</strong>当前 6 类特征分类器在本机选 <code>local</code> 只需几秒；仅在需要派发给外部算力机或 GPU 节点时使用 <code>remote</code>。</li>'
    + '<li><strong>方式 A（标准 remote-compute CLI）：</strong>确保本机环境可执行 <code>remote-compute --version</code> 与 <code>remote-compute train --package &lt;pkg.json&gt;</code>，点击「探测连通性」确认可用即可。</li>'
    + '<li><strong>方式 B（SSH 算力机探测）：</strong>先在终端配置 SSH 免密登录（<code>ssh-copy-id 用户名@主机</code>），填入上方主机、工作目录和 Python 路径后点「保存远程配置」与「探测连通性」验证互通。</li>'
    + '<li><strong>常见失败原因：</strong>若未安装 <code>remote-compute</code> 而直接用 <code>remote</code> 发起真派发，会安全拒训并提示改选 <code>local</code> 或先勾选 <code>dry_run</code> 验证训练包封装。</li>'
    + '</ul>';

  remoteDrawer.appendChild(rRow1);
  remoteDrawer.appendChild(rRow2);
  remoteDrawer.appendChild(rRow3);
  remoteDrawer.appendChild(remoteStatus);
  remoteDrawer.appendChild(tutorialBox);

  var collectRemoteCfg = function () {
    return {
      mode: rMode.value,
      cli_path: rCli.value.trim() || 'remote-compute',
      entrypoint: rEntry.value.trim() || 'seven_cls.train',
      nfft: parseInt(rNfft.value, 10) || 256,
      min_samples: parseInt(rMin.value, 10) || 20,
      ssh_host: rHost.value.trim(),
      ssh_port: parseInt(rPort.value, 10) || 22,
      ssh_user: rUser.value.trim(),
      workdir: rDir.value.trim(),
      python_bin: rPy.value.trim() || 'python3'
    };
  };
  var fillRemoteCfg = function (cfg) {
    if (!cfg) { return; }
    rMode.value = cfg.mode || 'remote-compute';
    rCli.value = cfg.cli_path || 'remote-compute';
    rEntry.value = cfg.entrypoint || 'seven_cls.train';
    rNfft.value = cfg.nfft != null ? cfg.nfft : 256;
    rMin.value = cfg.min_samples != null ? cfg.min_samples : 20;
    rHost.value = cfg.ssh_host || '';
    rPort.value = cfg.ssh_port != null ? cfg.ssh_port : 22;
    rUser.value = cfg.ssh_user || '';
    rDir.value = cfg.workdir || '';
    rPy.value = cfg.python_bin || 'python3';
  };
  var loadRemoteCfg = function () {
    fetch('/api/ai/remote-config').then(function (r) { return r.ok ? r.json() : null; }).then(fillRemoteCfg).catch(function () {});
  };
  remoteToggleBtn.addEventListener('click', function () {
    remoteDrawer.hidden = !remoteDrawer.hidden;
  });
  whereSel.addEventListener('change', function () {
    if (whereSel.value === 'remote') { remoteDrawer.hidden = false; }
  });
  saveRemoteBtn.addEventListener('click', function () {
    saveRemoteBtn.disabled = true;
    fetch('/api/ai/remote-config', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(collectRemoteCfg())
    }).then(function (r) {
      if (!r.ok) { return r.json().then(function (e) { throw new Error((e.detail && e.detail.error) || ('HTTP ' + r.status)); }); }
      return r.json();
    }).then(function (out) {
      fillRemoteCfg(out.config);
      remoteStatus.textContent = '远程配置已保存（派发方式：' + out.config.mode + '，入口：' + out.config.entrypoint + '）。';
      remoteStatus.style.color = '#15803d';
    }).catch(function (err) {
      remoteStatus.textContent = '保存失败: ' + err.message;
      remoteStatus.style.color = '#b91c1c';
    }).finally(function () { saveRemoteBtn.disabled = false; });
  });
  probeRemoteBtn.addEventListener('click', function () {
    probeRemoteBtn.disabled = true;
    remoteStatus.textContent = '正在探测 CLI 与 SSH 连通性……';
    remoteStatus.style.color = '#334155';
    fetch('/api/ai/remote-config/probe', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(collectRemoteCfg())
    }).then(function (r) {
      if (!r.ok) { return r.json().then(function (e) { throw new Error((e.detail && e.detail.error) || ('HTTP ' + r.status)); }); }
      return r.json();
    }).then(function (out) {
      remoteStatus.textContent = 'CLI: ' + out.cli.detail + ' ｜ SSH: ' + out.ssh.detail + ' — ' + out.note;
      remoteStatus.style.color = out.ok ? '#15803d' : '#b45309';
    }).catch(function (err) {
      remoteStatus.textContent = '探测失败: ' + err.message;
      remoteStatus.style.color = '#b91c1c';
    }).finally(function () { probeRemoteBtn.disabled = false; });
  });

  var row3 = document.createElement('div'); row3.className = 'tpa-row';
  row3.appendChild(dryLabel); row3.appendChild(trainBtn);
  form.appendChild(row1); form.appendChild(row2); form.appendChild(remoteDrawer); form.appendChild(row3);
  panel.appendChild(form);
  loadRemoteCfg();

  var renderStyleChips = function (availableStyles) {
    var styles = [];
    KNOWN_STYLES.concat(availableStyles || []).forEach(function (st) {
      if (st && st !== '未知' && styles.indexOf(st) < 0) { styles.push(st); }
    });
    chipsWrap.textContent = '';
    var keys = Object.keys(selectedStyles).filter(function (k) { return selectedStyles[k]; });
    var allChip = document.createElement('span');
    allChip.className = 'tpa-chip' + (keys.length === 0 ? ' active' : '');
    allChip.textContent = '全量样式（推荐）';
    allChip.addEventListener('click', function () {
      selectedStyles = {};
      renderStyleChips(availableStyles);
    });
    chipsWrap.appendChild(allChip);
    styles.forEach(function (st) {
      var chip = document.createElement('span');
      chip.className = 'tpa-chip' + (selectedStyles[st] ? ' active' : '');
      chip.textContent = st;
      chip.addEventListener('click', function () {
        if (selectedStyles[st]) { delete selectedStyles[st]; }
        else { selectedStyles[st] = true; }
        renderStyleChips(availableStyles);
      });
      chipsWrap.appendChild(chip);
    });
    var picked = Object.keys(selectedStyles).filter(function (k) { return selectedStyles[k]; });
    styleHint.textContent = picked.length === 1
      ? '（注意：仅选 1 类会因缺对比样本而被拒训，请至少选 2 类或点「全量样式」）'
      : '';
  };
  renderStyleChips([]);

  var loadDatasetMeta = function () {
    fetch('/api/dataset').then(function (resp) {
      return resp.ok ? resp.json() : null;
    }).then(function (data) {
      if (!data) { return; }
      if (data.index_status === 'missing') {
        datasetSummary.textContent = '数据集索引尚未建立——请先点击右侧「刷新数据集索引」';
        renderStyleChips([]);
        return;
      }
      var cards = Array.isArray(data.cards) ? data.cards : [];
      var counts = {};
      cards.forEach(function (c) {
        var st = c && c.style ? String(c.style) : '未知';
        if (st !== '未知') { counts[st] = (counts[st] || 0) + 1; }
      });
      var stList = Object.keys(counts);
      datasetSummary.textContent = '索引就绪：共 ' + cards.length + ' 条可训练录音（'
        + (stList.length ? stList.map(function (k) { return k + ':' + counts[k]; }).join(' · ') : '无已知样式') + '）';
      renderStyleChips(stList);
    }).catch(function () {
      datasetSummary.textContent = '数据集索引读取失败';
    });
  };

  rebuildBtn.addEventListener('click', function () {
    rebuildBtn.disabled = true;
    datasetSummary.textContent = '正在扫描 runs 目录重建数据集索引……';
    fetch('/api/dataset/rebuild', { method: 'POST' }).then(function (resp) {
      if (!resp.ok) { throw new Error('HTTP ' + resp.status); }
      return resp.json();
    }).then(function (out) {
      loadDatasetMeta();
      say('索引已更新（收录 ' + (out.rebuilt || 0) + ' 条，跳过 ' + (out.skipped || 0) + ' 条）');
      window.dispatchEvent(new CustomEvent('ai-dataset-updated'));
    }).catch(function (err) {
      say('刷新索引失败: ' + err.message, true);
    }).finally(function () { rebuildBtn.disabled = false; });
  });

  // ---- 模型列表：GET /api/ai/models ----
  var modelList = document.createElement('ul');
  modelList.className = 'tpa-models'; modelList.id = 'tpa-models';
  panel.appendChild(modelList);
  var loadModels = function () {
    fetch('/api/ai/models').then(function (resp) {
      if (!resp.ok) { throw new Error('HTTP ' + resp.status); }
      return resp.json();
    }).then(function (data) {
      modelList.textContent = '';
      var rows = (data && data.models) || [];
      if (!rows.length) {
        var empty = document.createElement('li'); empty.className = 'model-row';
        empty.textContent = '尚无模型（先在上方选 local 发起一次训练）——提示态，不阻塞。';
        modelList.appendChild(empty);
        say('已载入模型列表（当前 0 个模型，可直接选 local 发起训练）。');
        return;
      }
      rows.forEach(function (row) {
        var li = document.createElement('li'); li.className = 'model-row';
        var domTag = row.name.indexOf('_sim') >= 0 ? '仿真域' : (row.name === 'demo.json' ? '示例/通用' : '真机域');
        var title = document.createElement('div'); title.className = 'tpa-model-title';
        title.textContent = row.name + '（' + domTag + '）';
        var labels = document.createElement('div'); labels.className = 'tpa-labels';
        labels.textContent = row.labels ? '支持样式(' + row.labels.length + ')：' + row.labels.join(', ') : '样式标签：未读取';
        var meta = document.createElement('div'); meta.className = 'tpa-model-meta';
        var kb = Math.max(1, Math.round((row.size_bytes || 0) / 1024));
        meta.textContent = '大小 ' + kb + ' KB · 更新于 ' + String(row.modified_at || '').replace('T', ' ').slice(0, 19);
        li.appendChild(title); li.appendChild(labels); li.appendChild(meta);
        modelList.appendChild(li);
      });
      say('已载入 ' + rows.length + ' 个已落盘模型；选择筛选条件后可重新训练。');
    }).catch(function (err) { say('模型列表载入失败: ' + err.message, true); });
  };

  // ---- 发起训练：POST /api/ai/train → 轮询 GET /api/ai/train/{task_id} ----
  trainBtn.addEventListener('click', function () {
    var picked = Object.keys(selectedStyles).filter(function (k) { return selectedStyles[k]; });
    var query = {};
    if (picked.length === 1) { query.style = picked[0]; }
    else if (picked.length > 1) { query.style = picked; }
    if (domainSel.value) { query.backend = domainSel.value; }
    var body = { query: query, where: whereSel.value, dry_run: dryBox.checked };
    // B84·域三十五 R152：覆写警示按域——sim 域→style_classifier_sim.json、真机域→style_classifier.json
    var domName = { SimBackend: 'sim', sim: 'sim', B210Backend: 'b210', b210: 'b210' }[(body.query && body.query.backend) || ''];
    var domText = domName === 'sim' ? 'sim' : '真机';
    var domFile = domName === 'sim' ? 'style_classifier_sim.json' : 'style_classifier.json';
    say('训练任务提交中……（POST /api/ai/train，将覆写 ' + domText + '域模型 ' + domFile + '）');
    trainBtn.disabled = true;
    fetch('/api/ai/train', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    }).then(function (resp) {
      if (!resp.ok) { return resp.json().then(function (err) {
        throw new Error('HTTP ' + resp.status + ' ' + JSON.stringify(err));
      }); }
      return resp.json();
    }).then(function (data) {
      var poll = function () {
        fetch('/api/ai/train/' + encodeURIComponent(data.task_id)).then(function (resp) { return resp.json(); })
          .then(function (task) {
            if (task.status === 'running') { setTimeout(poll, 500); return; }
            trainBtn.disabled = false;
            if (task.status === 'done') {
              var r = task.result || {};
              var meta = r.train_meta || {};
              say('训练完成：task=' + task.task_id + ' 执行地=' + task.where +
                  ' 样本数=' + r.n_samples + ' 类别=' + (r.labels || []).join(',') +
                  ' dispatched=' + r.dispatched + ' 域=' + (meta.domain || '?') +
                  '（模型列表与评测选项已自动刷新）');
              loadModels();
              window.dispatchEvent(new CustomEvent('ai-models-updated'));
            } else {
              say('训练失败（拒训/远程不可达）：' + (task.error || 'unknown'), true);
            }
          }).catch(function (err) {
            trainBtn.disabled = false;
            say('任务状态轮询失败: ' + err.message, true);
          });
      };
      say('训练任务已受理：task=' + data.task_id + '——正在训练中……');
      setTimeout(poll, 500);
    }).catch(function (err) {
      trainBtn.disabled = false;
      say('训练提交失败: ' + err.message, true);
    });
  });
  loadDatasetMeta();
  loadModels();
})();
</script>
</section>
"""
