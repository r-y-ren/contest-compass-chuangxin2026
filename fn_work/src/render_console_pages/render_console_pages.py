"""Vue3(CDN)+Canvas 页面资产（无 Node 构建）——重写规约与签名意图详见 fn_docs/responsibility.md。

产出口径（R48：单文件 HTML，无 Node 构建）：
- build_scenario_cards 取卡片数据→内嵌 JSON（window.__CONSOLE_CARDS__，'</' 转义
  防提前闭 script）；页面骨架以模板字符串生成——场景卡网格/滑杆调参/后端链路时钟
  状态区（含运行结果回显行：startRun 提交后 1s 间隔轮询 /api/runs/{id} 至终态、
  上限 120s，状态区显示 status/failure_levels/report 路径可复制文本）/报告中心/
  清单完成度入口/WS 实时图区（Canvas）+断线横幅自动重连；
- Vue3 走 CDN（缺省 unpkg 的 vue.global.prod.js，config['cdn_base'] 可换源）；
- scenario_dir 空/缺失→空态页面（cards=0，不报错）；写盘可选 config['out_dir']
  （None→只返回 str 不落盘，'written' 列出落盘路径）；assets 恒为 []（无本地构建物）。
- R56 改造点①：index 运行页并入导航体系——页头嵌 render_console_navigation("index")
  产出的七页导航条+页标识（当前页 index 高亮、链接 /pages/<slug>）；页面各区块职责
  不变（Vue3 CDN script 本步不动）。
- R109④：滑杆调参区改造——衰减滑杆上限 60→50（与 atten_db 域 0–50 同源）；
  功率滑杆 touched 跟踪（@input 置 powerTouched，真正拖动/输入过才进提交体，
  未触碰不带 power_dbm 键——服务端薄载荷合并不覆盖场景文件）；「应用参数」
  按钮删除（滑杆值即下一次运行参数，启动时随提交体生效）。
- R110：运行页场景卡刷新——监听编辑器的 `scenarios-updated` 事件（mounted
  挂一次），去抖 150ms 后 `_refresh_scenario_cards` fetch('/api/scenarios')
  重设 cards；空态两向（Vue v-if 绑定初始空态块/非空页动态空态块），不重建
  Vue/不整页 reload——WS 连接与实时曲线状态原样保留；刷新失败在状态行上屏。
"""
from __future__ import annotations

import json
import os

from src.localize_console_assets.render_console_navigation import render_console_navigation

from .build_scenario_cards import build_scenario_cards

__all__ = ["DEFAULT_CDN_BASE", "render_console_pages"]

#: Vue3 生产构建 CDN 源（config['cdn_base'] 可覆盖，如内网镜像）。
DEFAULT_CDN_BASE = "https://unpkg.com"

#: CDN 上的 Vue3 全局构建路径（vue.global.prod.js，无 Node 构建约定）。
_VUE_CDN_PATH = "/vue@3/dist/vue.global.prod.js"

#: 页面标题缺省值（config['title'] 可覆盖）。
_DEFAULT_TITLE = "rf-console 操控台"

# 单文件页面骨架：__TITLE__/__CDN_URL__/__CARDS_JSON__/__EMPTY_STATE__ 四个
# 令牌以 str.replace 注入（不用 format——Vue 模板花括号与 format 语法冲突）。
_PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
body { font-family: system-ui, sans-serif; margin: 0 auto; max-width: 1080px; color: #1c2333; }
header { display: flex; align-items: baseline; gap: 12px; border-bottom: 2px solid #2c5aa0; }
h1 { font-size: 20px; }
h2 { font-size: 15px; color: #2c5aa0; }
section { margin: 16px 0; padding: 12px; border: 1px solid #d7dee9; border-radius: 8px; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 10px; }
.card { border: 1px solid #c9d4e4; border-radius: 6px; padding: 10px; }
.card.error { border-color: #c0392b; background: #fdf0ee; }
.tags { display: flex; flex-wrap: wrap; gap: 6px; padding: 0; list-style: none; }
.tags li { background: #eef2f8; border-radius: 4px; padding: 1px 6px; font-size: 12px; }
.banner { background: #b3541e; color: #fff; padding: 6px 12px; border-radius: 6px; }
.empty { color: #6b7486; padding: 18px; text-align: center; }
label { display: block; margin: 6px 0; }
.slider-hint { color: #6b7486; font-size: 12px; margin: 4px 0 8px; }
canvas { width: 100%; border: 1px solid #d7dee9; border-radius: 6px; background: #fbfcfe; }
.stop-btn { background:#c0392b;color:#fff;border:none;padding:6px 24px;border-radius:4px;font-size:1rem;font-weight:bold;cursor:pointer;margin-top:6px; }
.stop-btn:hover { background:#e74c3c; }
/* R56 改造点①：七页导航条+页标识（render_console_navigation 产出，嵌入 index 运行页） */
.console-nav { display: flex; flex-wrap: wrap; align-items: baseline; gap: 8px; padding: 4px 0 8px; }
.nav-menu { display: flex; flex-wrap: wrap; gap: 4px; margin: 0; padding: 0; list-style: none; }
.nav-link { padding: 2px 10px; border-radius: 4px; text-decoration: none; color: #2c5aa0; }
.nav-link.active { background: #2c5aa0; color: #fff; font-weight: bold; }
.page-identity { color: #6b7486; font-size: 13px; }
</style>
</head>
<body>
__NAV_HTML__
<div id="app">
  <div id="ws-banner" class="banner" v-show="disconnected">实时连接已断开——自动重连中…</div>
  <header><h1>__TITLE__</h1><span id="conn-state">{{ connState }}</span></header>

  <section id="scenario-grid" aria-label="场景卡网格">
    <h2>场景卡</h2>
    <div class="grid">
      <article class="card" v-for="card in cards" :key="card.name" :class="{ error: !!card.error }">
        <h3>{{ card.name }}</h3>
        <p v-if="card.error" class="err">损坏场景：{{ card.error }}</p>
        <template v-else>
          <p>{{ card.desc || '（无描述）' }}</p>
          <ul class="tags"><li v-for="tag in card.style_tags" :key="tag">{{ tag }}</li></ul>
          <p>风险 {{ card.risk }} · 推荐后端 {{ card.backend_hint }}</p>
          <button :disabled="busy" @click="startRun(card)">启动运行</button>
        </template>
      </article>
    </div>
  </section>

  <section id="param-sliders" aria-label="滑杆调参">
    <h2>参数滑杆</h2>
    <p class="slider-hint">滑杆值即下一次运行参数：衰减滑杆随每次启动提交；功率滑杆仅在真正拖动后提交（未触碰不覆盖场景文件 power_dbm）。</p>
    <label>发射功率 <input type="range" min="-30" max="0" step="1" v-model.number="powerDbm" @input="powerTouched = true"> {{ powerDbm }} dBm</label>
    <label>链路衰减 <input type="range" min="0" max="50" step="1" v-model.number="attenDb"> {{ attenDb }} dB</label>
  </section>

  <section id="status-panel" aria-label="状态区">
    <h2>状态</h2>
    <ul>
      <li>后端：{{ status.backend }}</li>
      <li>链路：{{ status.link }}</li>
      <li>时钟：{{ status.clock }}</li>
      <li v-if="lastRun" id="run-result">运行：{{ runLine }}</li>
    </ul>
    <button id="emergency-stop" class="stop-btn" @click="emergencyStop">急停</button>
  </section>

  <section id="ws-charts" aria-label="WS 实时图区">
    <h2>实时 KPI 曲线</h2>
    <canvas id="kpi-canvas" width="640" height="240"></canvas>
  </section>

  <section id="report-center" aria-label="报告中心">
    <h2>报告中心</h2>
    <input v-model="runsQuery" @input="onRunsSearch" placeholder="搜索运行编号…"
           aria-label="搜索运行编号" style="width:60%;padding:4px 8px;margin-bottom:6px;">
    <ul><li v-for="name in runs" :key="name">{{ name }}</li></ul>
    <p class="runs-pager">
      <button :disabled="runsOffset === 0" @click="flipRuns(-1)">上一页</button>
      <span>{{ runsRangeText }}</span>
      <button :disabled="runsOffset + runs.length >= runsTotal" @click="flipRuns(1)">下一页</button>
    </p>
    <button @click="loadRuns">刷新报告列表</button>
  </section>

  <nav id="ledger-entry-nav">
    清单完成度：<span id="ledger-inline">{{ ledgerText }}</span>
    <a id="ledger-entry" href="/api/ledger" target="_blank">（JSON 详情）</a>
  </nav>
  __EMPTY_STATE__
</div>
<script src="__CDN_URL__"></script>
<script>
window.__CONSOLE_CARDS__ = __CARDS_JSON__;
const app = Vue.createApp({
  data() {
    return {
      cards: window.__CONSOLE_CARDS__,
      powerDbm: -10, attenDb: 0, powerTouched: false, busy: false,
      status: { backend: '未知', link: '未知', clock: '未知' },
      runs: [], kpiSeries: [], disconnected: false, connState: '未连接',
      runsQuery: '', runsOffset: 0, runsTotal: 0, _searchTimer: null,
      lastRun: null, ledgerText: '加载中…',
    };
  },
  computed: {
    runsRangeText() {
      if (this.runsTotal === 0 || this.runs.length === 0) { return '0 条'; }
      const from = this.runsOffset + 1;
      const to = this.runsOffset + this.runs.length;
      if (to < from) { return '0 条'; }  // 越尾空页防御（offset>total 刷新态）
      return '第 ' + from + '–' + to + ' 条 / 共 ' + this.runsTotal + ' 条';
    },
    runLine() {
      // 运行结果一行（可复制文本）：status/failure_levels/report 路径；后台异常
      // 形态（entry.error）如实展示错误文本。
      if (!this.lastRun) return '';
      if (this.lastRun.status === 'failed') {
        return 'failed error=' + (this.lastRun.error || '未知错误');
      }
      const r = this.lastRun.result || {};
      return 'status=' + (r.status ?? '?')
        + ' failure_levels=' + (r.failure_levels ?? '?')
        + ' report=' + (r.report_path || r.run_dir || '?');
    },
  },
  methods: {
    async startRun(card) {
      this.busy = true;
      this.lastRun = null;
      try {
        // R109④ 提交体三态：衰减滑杆恒随启动提交（滑杆值即下一次运行参数）；
        // 功率滑杆仅在用户真正拖动/输入过（powerTouched）才带 power_dbm 键——
        // 未触碰不带键，服务端薄载荷合并白名单不覆盖场景文件 power_dbm。
        const scenario = { name: card.name, atten_db: this.attenDb };
        if (this.powerTouched) scenario.power_dbm = this.powerDbm;
        const resp = await fetch('/api/run', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ scenario }),
        });
        if (!resp.ok) throw new Error('run ' + resp.status);
        const body = await resp.json();
        this.connState = '运行中…';
        await this.pollRun(body.run_id);
      } catch (err) {
        this.connState = '提交失败: ' + err.message;
      } finally { this.busy = false; }
    },
    async pollRun(runId) {
      // 轮询运行终态：1s 间隔、上限 120s（超时提示改走报告中心查看）。
      const deadline = Date.now() + 120000;
      while (Date.now() < deadline) {
        await new Promise((resolve) => setTimeout(resolve, 1000));
        let resp;
        try { resp = await fetch('/api/runs/' + runId); }
        catch (err) { continue; }  // 瞬时网络失败：下一轮重试
        if (!resp.ok) continue;
        const entry = await resp.json();
        if (entry.status === 'running') continue;
        this.lastRun = entry;
        this.connState = entry.status === 'done' ? '运行完成' : '运行失败';
        // 状态区：从运行结果刷新后端/时钟（结果 result 或 entry 均可携带）
        const r = entry.result || {};
        if (r.backend) this.status.backend = r.backend;
        else if (entry.backend) this.status.backend = entry.backend;
        if (r.clock_ref) this.status.clock = r.clock_ref;
        this.status.link = r.link || this.status.link || '未采集';
        this.loadRuns();
        return;
      }
      this.connState = '轮询超时（120s）——结果请稍后在报告中心查看';
    },
    async emergencyStop() {
      // 急停：POST /api/stop（先停发射再置 flag），按响应真值显示结果——
      // emergency_stop.transmit.status 携真停/无后端/失败实况时优先渲染真值，
      // 不再旗置位即宣称「发射已停」（B24 C1b 假反馈修复，申报）。
      try {
        const resp = await fetch('/api/stop', { method: 'POST' });
        const body = resp.ok ? await resp.json() : { stopped: false };
        const es = body.emergency_stop || {};
        const tx = es.transmit || {};
        if (es.status === 'stop_failed') {
          this.connState = '急停异常（发射侧失败，旗已置位）: ' + (es.error || '未知原因');
        } else if (tx.status === 'stopped' || tx.status === 'already_stopped') {
          this.connState = '急停已执行（发射已停）';
        } else if (tx.status === 'no_backend') {
          this.connState = '急停旗已置（当前无发射后端在途）';
        } else {
          this.connState = body.stopped ? '急停旗已置' : '急停请求发送（无在途发射）';
        }
      } catch (err) { this.connState = '急停失败: ' + err.message; }
    },
    async loadStatus() {
      // 从最近运行结果或初始探测刷新状态区（后端/时钟）。
      try {
        const resp = await fetch('/api/runs');
        if (resp.ok) {
          const body = await resp.json();
          const runs = body.runs || [];
          if (runs.length > 0) {
            this.status.backend = this.status.backend === '未知' ? '最近' : this.status.backend;
          }
        }
      } catch (err) { /* 静默降级 */ }
    },
    async loadLedger() {
      // 清单完成度内联（done/total），不跳 JSON 页。
      try {
        const resp = await fetch('/api/ledger');
        if (!resp.ok) { this.ledgerText = '不可用'; return; }
        const body = await resp.json();
        this.ledgerText = body.available
          ? body.done + '/' + body.total + ' 条已完成'
          : '不可用';
      } catch (err) { this.ledgerText = '不可用'; }
    },
    async loadRuns() {
      // R147·域三十四：分页+搜索消费（/api/runs?limit=20&offset=&q=——刷新重取
      // 当前页：runsOffset 保持；搜索触发时 offset 归零由 onRunsSearch 承载）。
      // B83 批间门 F6：请求代次守卫（B60 _cardsRefreshSeq 同款）——快速翻页/
      // 搜索时旧响应不覆盖新响应。
      const seq = (this._runsSeq = (this._runsSeq || 0) + 1);
      const params = new URLSearchParams({ limit: '20', offset: String(this.runsOffset) });
      if (this.runsQuery) { params.set('q', this.runsQuery); }
      const resp = await fetch('/api/runs?' + params.toString());
      if (resp.ok) {
        const body = await resp.json();
        if (seq !== this._runsSeq) { return; }  // 已有更新请求在途/完成
        this.runs = body.runs || [];
        this.runsTotal = body.total || 0;
      }
    },
    flipRuns(dir) {
      const next = this.runsOffset + dir * 20;
      if (next < 0 || next >= this.runsTotal) { return; }
      this.runsOffset = next;
      this.loadRuns();
    },
    onRunsSearch() {
      // 300ms 防抖：输入即收窄（offset 归零回第一页）；清空恢复全量第一页。
      if (this._searchTimer) { clearTimeout(this._searchTimer); }
      this._searchTimer = setTimeout(() => {
        this.runsOffset = 0;
        this.loadRuns();
      }, 300);
    },
    onKpiFrame(frame) {
      this.kpiSeries.push(frame);
      if (this.kpiSeries.length > 600) this.kpiSeries.shift();
      this.drawKpi();
    },
    async _refresh_scenario_cards() {
      // R110：编辑器保存/删除成功后重拉场景列表→重设 cards（空态由模板 v-if
      // 随 cards.length 自动切换）。只换数据不动 WS/曲线、不整页 reload；
      // 网络/HTTP 失败上屏状态行且保留现有 cards（不误清空）。
      // 请求代次：慢的旧响应不得覆盖较新的卡片状态（B60 门禁 M2）。
      this._cardsRefreshSeq = (this._cardsRefreshSeq || 0) + 1;
      const seq = this._cardsRefreshSeq;
      try {
        const resp = await fetch('/api/scenarios');
        if (!resp.ok) throw new Error('HTTP ' + resp.status);
        const body = await resp.json();
        if (seq !== this._cardsRefreshSeq) return;  // 过期响应丢弃
        if (!body || !Array.isArray(body.cards)) {
          throw new Error('响应形状不符（/api/scenarios 缺 cards 列表）');
        }
        this.cards = body.cards;
        if (!this.disconnected) this.connState = '实时已连接';  // 清刷新错误态
      } catch (err) {
        if (seq !== this._cardsRefreshSeq) return;
        this.connState = '场景卡片刷新失败: ' + err.message;
      }
    },
    drawKpi() {
      const canvas = document.getElementById('kpi-canvas');
      if (!canvas) return;
      const ctx = canvas.getContext('2d');
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.strokeStyle = '#2c5aa0';
      ctx.beginPath();
      const series = this.kpiSeries.slice(-canvas.width);
      series.forEach((f, i) => {
        const y = canvas.height / 2 - (Number(f.value) || 0) * canvas.height / 4;
        if (i === 0) ctx.moveTo(i, y); else ctx.lineTo(i, y);
      });
      ctx.stroke();
    },
    connectWS() {
      // R110 可观测计数：e2e 据此断言场景刷新不重建 WS（连接只应随真实断线
      // 重连递增，刷新路径零增量）。
      window.__CONSOLE_WS_CONNECTS__ = (window.__CONSOLE_WS_CONNECTS__ || 0) + 1;
      const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
      const sock = new WebSocket(proto + '//' + location.host + '/ws');
      sock.onopen = () => { this.disconnected = false; this.connState = '实时已连接'; };
      sock.onmessage = (ev) => { this.onKpiFrame(JSON.parse(ev.data)); };
      sock.onclose = () => {
        this.disconnected = true; this.connState = '重连中';
        setTimeout(() => this.connectWS(), 2000);  // 断线横幅+自动重连
      };
    },
  },
  mounted() {
    this.connectWS(); this.loadRuns(); this.loadLedger();
    // R110：场景更新事件→去抖 150ms→fetch('/api/scenarios') 重设 cards/空态；
    // 监听只在初始化（mounted）挂一次；重复事件只保留最后一个定时器（去抖）。
    let refreshTimer = null;
    window.addEventListener('scenarios-updated', () => {
      if (refreshTimer) clearTimeout(refreshTimer);
      refreshTimer = setTimeout(() => {
        refreshTimer = null;
        this._refresh_scenario_cards();
      }, 150);
    });
  },
});
window.__CONSOLE_APP__ = app.mount('#app');
</script>
</body>
</html>
"""

#: 空态提示块（R110 起由 Vue v-if 绑定 cards.length——空→有自动隐藏、有→空自动
#: 恢复；初始空页注入本块，非空页改注入 _DYNAMIC_EMPTY_STATE_HTML 以免重复）。
_EMPTY_STATE_HTML = (
    '<div id="empty-state" class="empty" v-if="cards.length === 0">'
    '暂无场景——请在下方编辑器新建，或将 *.yaml 场景文件放入场景目录（保存后自动刷新）'
    '</div>'
)

#: 非空初始页的动态空态块：初始不渲染（v-if=false），cards 清空后出现。
#: id 与初始空态块不同（同一页仅其一在位），避免重复 id。
_DYNAMIC_EMPTY_STATE_HTML = (
    '<div id="scenario-empty-state" class="empty" v-if="cards.length === 0">'
    '暂无场景——请在下方编辑器新建，或将 *.yaml 场景文件放入场景目录（保存后自动刷新）'
    '</div>'
)


def _list_scenario_files(scenario_dir: str) -> list:
    """目录内 *.yaml/*.yml 排序列表；目录空/缺失/不可读→[]（空态，不报错）。"""
    if not scenario_dir or not os.path.isdir(scenario_dir):
        return []
    try:
        names = os.listdir(scenario_dir)
    except OSError:
        return []
    return sorted(
        os.path.join(scenario_dir, n) for n in names if n.endswith((".yaml", ".yml"))
    )


def _validate_config(config: dict, scenario_dir: str) -> "tuple[str, object, str]":
    """形状校验：config 非 dict/scenario_dir 非 str/键类型不符→ValueError。"""
    if not isinstance(config, dict):
        raise ValueError(
            f"config 必须为 dict（cdn_base/out_dir/title 等），实际 "
            f"{type(config).__name__}: {config!r}"
        )
    if not isinstance(scenario_dir, str):
        raise ValueError(
            f"scenario_dir 必须为 str 路径，实际 {type(scenario_dir).__name__}: "
            f"{scenario_dir!r}"
        )
    cdn_base = config.get("cdn_base", DEFAULT_CDN_BASE)
    if not isinstance(cdn_base, str) or not cdn_base:
        raise ValueError(f"config['cdn_base'] 必须为非空 str，实际 {cdn_base!r}")
    if not cdn_base.startswith(("https://", "http://")):
        # CDN 源直接注入 <script src=...>——仅放行 http(s) 前缀，拒 javascript:/
        # data:/协议相对等注入载体（值消毒在源头做，模板侧不重复转义）。
        raise ValueError(
            f"config['cdn_base'] 仅接受 https:// 或 http:// 前缀（防脚本注入源），"
            f"实际 {cdn_base!r}"
        )
    out_dir = config.get("out_dir")
    if out_dir is not None and (not isinstance(out_dir, str) or not out_dir):
        raise ValueError(
            f"config['out_dir'] 须为非空 str|None（None=只返回不落盘），实际 {out_dir!r}"
        )
    title = config.get("title", _DEFAULT_TITLE)
    if not isinstance(title, str) or not title:
        raise ValueError(f"config['title'] 必须为非空 str，实际 {title!r}")
    return cdn_base, out_dir, title


def render_console_pages(scenario_dir: str, config: dict) -> dict:
    """场景目录→单文件 HTML 页面资产（Vue3 CDN+Canvas，无 Node 构建）。

    Args:
        scenario_dir: 场景目录（内 *.yaml/*.yml 经 build_scenario_cards 转卡片数据
            内嵌 JSON；空/缺失目录→空态页面，cards=0，不报错）。
        config: 可选 'cdn_base'（Vue CDN 源，缺省 unpkg）、'out_dir'（非 None 则
            落盘 index.html）、'title'（页面标题）。

    Returns:
        {'pages': {'index.html': 完整 HTML str}, 'cards': 卡片数, 'assets': []}；
        落盘时附 'written': [index.html 绝对/相对落盘路径列表]。

    Raises:
        ValueError: config 非 dict / scenario_dir 非 str / 键类型不符 /
            cdn_base 非 https://|http:// 前缀（拒 javascript: 等注入源）。
    """
    cdn_base, out_dir, title = _validate_config(config, scenario_dir)

    cards = build_scenario_cards(_list_scenario_files(scenario_dir))
    # '</' 转义：内嵌 JSON 中的字面 </ 会让浏览器提前闭合 <script> 标签。
    cards_json = json.dumps(cards, ensure_ascii=False).replace("</", "<\\/")

    # R56 改造点①：index 运行页并入导航体系——头部嵌导航条+页标识（区块职责不变）。
    nav_html = render_console_navigation("index")
    # R110：空态两向都在 Vue 控制下——初始空页注入 #empty-state（v-if 绑定），
    # 初始非空页注入动态块 #scenario-empty-state（初始不渲染、cards 清空后出现）；
    # 两块互斥注入，页面内不会出现重复 id。
    html = (
        _PAGE_TEMPLATE.replace("__TITLE__", title)
        .replace("__CDN_URL__", cdn_base.rstrip("/") + _VUE_CDN_PATH)
        .replace("__CARDS_JSON__", cards_json)
        .replace(
            "__EMPTY_STATE__",
            _DYNAMIC_EMPTY_STATE_HTML if cards else _EMPTY_STATE_HTML,
        )
        .replace("__NAV_HTML__", nav_html)
    )

    result = {"pages": {"index.html": html}, "cards": len(cards), "assets": []}
    if out_dir is not None:
        os.makedirs(out_dir, exist_ok=True)
        written = []
        for name, content in result["pages"].items():
            path = os.path.join(out_dir, name)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(content)
            written.append(path)
        result["written"] = written
    return result
