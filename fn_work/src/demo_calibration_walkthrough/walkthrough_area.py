"""仪表页完整工序：沙盒演练，仪器开关决定每步能否运行。

远期仪表槽位收进本区，作为模拟或真机开关。某一步所需仪器全部不是「关闭」时，
该步运行按钮才可点。增益表合成仍只写演练沙盒。
"""

from __future__ import annotations

import json

from src.demo_calibration_walkthrough.run_calibration_walkthrough import (
    preview_calibration_walkthrough,
)

__all__ = ["build_calibration_walkthrough_area"]


def build_calibration_walkthrough_area() -> str:
    """完整工序区块。serve_console 缺省装配时注入 instruments 页。"""
    preview = json.dumps(preview_calibration_walkthrough(), ensure_ascii=False)
    return _BLOCK_TEMPLATE.replace("__PREVIEW_JSON__", preview)


_BLOCK_TEMPLATE = r"""<section id="calibration-walkthrough-area" aria-label="完整工序">
<style>
#instrument-panels-area { display: none !important; }
#calibration-walkthrough-area { margin: 0; padding: 16px 18px 14px; border: 1px solid #dce4f0; border-top: 3px solid #0d9488; border-radius: 10px; background: #fff; box-shadow: none; }
#calibration-walkthrough-area h2 { margin: 2px 0 0; font-size: 18px; line-height: 1.3; color: #0f2a4a; }
#calibration-walkthrough-area h3 { margin: 0; font-size: 15px; color: #0f2a4a; }
#calibration-walkthrough-area h4 { margin: 12px 0 6px; font-size: 12px; font-weight: 700; letter-spacing: 0.04em; color: #0f766e; }
#calibration-walkthrough-area .cwa-kicker { margin: 0; font-size: 12px; font-weight: 700; letter-spacing: 0.04em; color: #0f766e; }
#calibration-walkthrough-area .cwa-lead { margin: 8px 0 12px; max-width: 84ch; color: #475569; font-size: 13px; line-height: 1.5; }
#calibration-walkthrough-area .cwa-rack { display: grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap: 8px; }
#calibration-walkthrough-area .cwa-slot { padding: 8px 10px; border: 1px solid #e2e8f0; border-radius: 8px; background: #f8fafc; }
#calibration-walkthrough-area .cwa-slot.is-on { border-color: #5eead4; background: #f0fdfa; }
#calibration-walkthrough-area .cwa-slot.is-real { border-color: #93c5fd; background: #eff6ff; }
#calibration-walkthrough-area .cwa-slot-head { display: flex; align-items: center; gap: 8px; }
#calibration-walkthrough-area .cwa-lamp { display: inline-block; width: 10px; height: 10px; border-radius: 50%; background: #dc2626; flex: 0 0 auto; vertical-align: middle; }
#calibration-walkthrough-area .cwa-lamp.is-sim { background: #2563eb; }
#calibration-walkthrough-area .cwa-lamp.is-real { background: #16a34a; }
#calibration-walkthrough-area .cwa-legend { display: flex; align-items: center; gap: 6px; margin: 0 0 8px; color: #475569; font-size: 12px; }
#calibration-walkthrough-area .cwa-legend .cwa-lamp { margin-left: 8px; }
#calibration-walkthrough-area .cwa-cal-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 10px; margin-top: 8px; }
#calibration-walkthrough-area .cwa-cal-card { display: flex; flex-direction: column; min-width: 0; padding: 12px 14px; border: 1px solid #cbd5e1; border-radius: 8px; background: #f8fafc; }
#calibration-walkthrough-area .cwa-cal-card.ok { border-color: #16a34a; background: #f0fdf4; }
#calibration-walkthrough-area .cwa-cal-card.missing { border-color: #94a3b8; background: #f1f5f9; }
#calibration-walkthrough-area .cwa-cal-card.empty { border-color: #64748b; background: #f8fafc; }
#calibration-walkthrough-area .cwa-cal-card.error { border-color: #dc2626; background: #fef2f2; }
#calibration-walkthrough-area .cwa-cal-card h3 { margin: 0; font-size: 15px; }
#calibration-walkthrough-area .cwa-cal-card .cwa-cal-top { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
#calibration-walkthrough-area .cwa-cal-badge { padding: 2px 8px; border-radius: 999px; background: #e2e8f0; color: #334155; font-size: 12px; font-weight: 700; }
#calibration-walkthrough-area .cwa-cal-card.ok .cwa-cal-badge { background: #dcfce7; color: #166534; }
#calibration-walkthrough-area .cwa-cal-card.missing .cwa-cal-badge { background: #e2e8f0; color: #475569; }
#calibration-walkthrough-area .cwa-cal-card.error .cwa-cal-badge { background: #fee2e2; color: #991b1b; }
#calibration-walkthrough-area .cwa-cal-what { margin: 8px 0 0; color: #334155; font-size: 13px; line-height: 1.45; }
#calibration-walkthrough-area .cwa-cal-fact { margin: 10px 0 0; color: #0f2a4a; font-size: 14px; font-weight: 700; }
#calibration-walkthrough-area .cwa-cal-file { margin: 2px 0 0; color: #64748b; font-size: 12px; }
#calibration-walkthrough-area .cwa-slot em { display: block; margin: 2px 0 6px; color: #64748b; font-style: normal; font-size: 11.5px; }
#calibration-walkthrough-area .cwa-sim-switch { display: flex; align-items: center; gap: 8px; margin: 0; color: #0f2a4a; font-size: 12px; font-weight: 700; cursor: pointer; }
#calibration-walkthrough-area .cwa-sim-switch input { position: absolute; opacity: 0; width: 1px; height: 1px; }
#calibration-walkthrough-area .cwa-track { width: 32px; height: 18px; border-radius: 999px; background: #cbd5e1; position: relative; flex: 0 0 auto; }
#calibration-walkthrough-area .cwa-track::after { content: ""; position: absolute; top: 2px; left: 2px; width: 14px; height: 14px; border-radius: 50%; background: #fff; }
#calibration-walkthrough-area .cwa-slot.is-on .cwa-track { background: #0d9488; }
#calibration-walkthrough-area .cwa-slot.is-on .cwa-track::after { left: 16px; }
#calibration-walkthrough-area .cwa-visa { margin: 8px 0 14px; color: #475569; font-size: 12px; line-height: 1.45; }
#calibration-walkthrough-area .cwa-stage { margin: 0 0 12px; padding: 12px; border: 1px solid #e2e8f0; border-radius: 8px; background: #fcfdff; }
#calibration-walkthrough-area .cwa-stage.is-armed { border-color: #99f6e4; }
#calibration-walkthrough-area .cwa-stage-head { display: flex; gap: 10px; align-items: flex-start; }
#calibration-walkthrough-area .cwa-num { flex: 0 0 auto; width: 22px; height: 22px; border-radius: 50%; background: #94a3b8; color: #fff; font-size: 12px; font-weight: 700; line-height: 22px; text-align: center; }
#calibration-walkthrough-area .cwa-stage.is-armed .cwa-num { background: #0d9488; }
#calibration-walkthrough-area .cwa-blurb { margin: 3px 0 0; color: #475569; font-size: 12.5px; line-height: 1.45; }
#calibration-walkthrough-area table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
#calibration-walkthrough-area th { text-align: left; color: #64748b; font-weight: 600; padding: 4px 8px 4px 0; border-bottom: 1px solid #e2e8f0; }
#calibration-walkthrough-area td { padding: 4px 8px 4px 0; color: #0f2a4a; border-bottom: 1px solid #f1f5f9; vertical-align: top; }
#calibration-walkthrough-area .cwa-op { margin: 0; color: #334155; font-size: 12.5px; line-height: 1.5; }
#calibration-walkthrough-area .cwa-actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-top: 8px; }
#calibration-walkthrough-area .cwa-actions button { margin: 0; padding: 7px 12px; border: none; border-radius: 6px; background: #0d9488; color: #fff; font-size: 12.5px; font-weight: 700; cursor: pointer; }
#calibration-walkthrough-area .cwa-actions button:disabled { background: #cbd5e1; color: #475569; cursor: not-allowed; }
#calibration-walkthrough-area .cwa-actions button.cwa-ghost { background: #fff; color: #0f2a4a; border: 1px solid #cbd5e1; }
#calibration-walkthrough-area .cwa-actions button.cwa-ghost:disabled { color: #94a3b8; }
#calibration-walkthrough-area .cwa-need { color: #64748b; font-size: 12px; }
#calibration-walkthrough-area .cwa-need.is-ready { color: #0f766e; font-weight: 700; }
#calibration-walkthrough-area .cwa-status { color: #64748b; font-size: 12px; }
#calibration-walkthrough-area .cwa-error { margin: 6px 0 0; color: #991b1b; font-size: 12.5px; font-weight: 650; }
#calibration-walkthrough-area .cwa-metrics { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin-top: 8px; }
#calibration-walkthrough-area .cwa-metric { padding: 8px 10px; border-radius: 8px; background: #fff; border: 1px solid #e2e8f0; }
#calibration-walkthrough-area .cwa-metric b { display: block; color: #0f2a4a; font-size: 18px; font-variant-numeric: tabular-nums; }
#calibration-walkthrough-area .cwa-metric span { color: #475569; font-size: 12px; }
@media (max-width: 800px) {
  #calibration-walkthrough-area .cwa-metrics { grid-template-columns: 1fr; }
}
</style>
<div>
  <p class="cwa-kicker">沙盒演练</p>
  <h2>开测到出报告</h2>
</div>
<p class="cwa-lead">大型仪器默认不在位，只作为槽位占位。每台只有「打开模拟」开关，打开后该槽位按仿真在位计入。是否真机不由手工选择：B210 复用总览页的只读探测。某一步所需仪器全部为仿真在位或已检出真机时，该步运行按钮亮起。增益表只写入演练沙盒，不改正式目录。</p>
<h4>仪器开关与 VISA 接入层</h4>
<p class="cwa-legend"><span class="cwa-lamp"></span>未接入<span class="cwa-lamp is-sim"></span>模拟<span class="cwa-lamp is-real"></span>在位</p>
<div class="cwa-rack" id="cwa-rack"></div>
<p class="cwa-visa" id="cwa-visa">正在读取 VISA 接入层……</p>

<article class="cwa-stage" id="cwa-stage-1">
  <div class="cwa-stage-head"><span class="cwa-num">1</span><div><h3>联机与标定</h3><p class="cwa-blurb">功率计、1433D 与程控衰减器全部接入后，方可合成增益表。</p></div></div>
  <h4>仪器状态</h4>
  <table>
    <thead><tr><th>仪器</th><th>本段角色</th><th>状态</th><th>驱动</th></tr></thead>
    <tbody>
      <tr><td>B210</td><td>自漏、相对增益</td><td data-inst="b210"><span class="cwa-lamp" data-lamp="b210" aria-label="未接入"></span></td><td data-drive="b210">—</td></tr>
      <tr><td>功率计</td><td>读回绝对功率</td><td data-inst="meter"><span class="cwa-lamp" data-lamp="meter" aria-label="未接入"></span></td><td data-drive="meter">—</td></tr>
      <tr><td>1433D</td><td>基准信号</td><td data-inst="siggen_1433d"><span class="cwa-lamp" data-lamp="siggen_1433d" aria-label="未接入"></span></td><td data-drive="siggen_1433d">—</td></tr>
      <tr><td>程控衰减器</td><td>垫在功率计前，固定 30.00 dB</td><td data-inst="attenuator"><span class="cwa-lamp" data-lamp="attenuator" aria-label="未接入"></span></td><td data-drive="attenuator">—</td></tr>
    </tbody>
  </table>
  <h4>操作</h4>
  <p class="cwa-op">1433D 在 2.450 GHz 按档设功率，衰减器垫住不动，功率计读回后加回垫量。同一次运行把增益、自泄漏、链路损耗、天线补偿与相对增益五份模拟表写入演练沙盒。</p>
  <div class="cwa-actions">
    <button type="button" id="cwa-run-1" data-need="b210,meter,siggen_1433d,attenuator" disabled>运行标定</button>
    <button type="button" class="cwa-ghost" id="cwa-reject" data-need="b210,meter,siggen_1433d,attenuator" disabled>核验非单调拒用</button>
    <span class="cwa-need" id="cwa-need-1"></span>
  </div>
  <p class="cwa-status" id="cwa-file"></p>
  <p class="cwa-error" id="cwa-reject-msg" hidden></p>
  <h4>数据与结果</h4>
  <p class="cwa-op" id="cwa-sim-cal-lead">正在读取演练沙盒……</p>
  <div class="cwa-cal-grid" id="cwa-sim-cal-grid"></div>
  <div id="cwa-out-1" hidden>
    <table id="cwa-gain"><thead><tr><th>档</th><th>1433D 设定</th><th>功率计</th><th>写入表</th></tr></thead><tbody></tbody></table>
  </div>
</article>

<article class="cwa-stage" id="cwa-stage-2">
  <div class="cwa-stage-head"><span class="cwa-num">2</span><div><h3>抗扰度阶梯</h3><p class="cwa-blurb">程控衰减器、RSA513A 与 13 GHz 混频全部接入后，方可运行本步。1433D 不作为混频器外部本振。</p></div></div>
  <h4>仪器状态</h4>
  <table>
    <thead><tr><th>仪器</th><th>本段角色</th><th>状态</th><th>驱动</th></tr></thead>
    <tbody>
      <tr><td>B210</td><td>干扰波形，停在线性增益</td><td data-inst="b210"><span class="cwa-lamp" data-lamp="b210" aria-label="未接入"></span></td><td data-drive="b210">—</td></tr>
      <tr><td>程控衰减器</td><td>0.25 dB 功率台阶</td><td data-inst="attenuator"><span class="cwa-lamp" data-lamp="attenuator" aria-label="未接入"></span></td><td data-drive="attenuator">—</td></tr>
      <tr><td>RSA513A</td><td>旁路监测中心频率与占用带宽</td><td data-inst="analyzer_rsa513a"><span class="cwa-lamp" data-lamp="analyzer_rsa513a" aria-label="未接入"></span></td><td data-drive="analyzer_rsa513a">—</td></tr>
      <tr><td>13 GHz 混频</td><td>中频 150 MHz，本振在混频器内</td><td data-inst="mixer_13g"><span class="cwa-lamp" data-lamp="mixer_13g" aria-label="未接入"></span></td><td data-drive="mixer_13g">—</td></tr>
      <tr><td>1433D</td><td>外部本振（当前未接线）</td><td data-inst="siggen_1433d"><span class="cwa-lamp" data-lamp="siggen_1433d" aria-label="未接入"></span></td><td data-drive="siggen_1433d">—</td></tr>
    </tbody>
  </table>
  <h4>操作</h4>
  <p class="cwa-op" id="cwa-ladder"></p>
  <p class="cwa-op">RSA513A 在 2.450 GHz 核对频谱是否与下发一致。干信比查询增益表档位，不使用衰减器步进。</p>
  <div class="cwa-actions">
    <button type="button" id="cwa-run-2" data-need="b210,attenuator,analyzer_rsa513a,mixer_13g" disabled>运行抗扰度阶梯</button>
    <span class="cwa-need" id="cwa-need-2"></span>
  </div>
  <div id="cwa-out-2" hidden>
    <h4>数据与结果</h4>
    <div class="cwa-metrics">
      <div class="cwa-metric"><b id="cwa-injected">—</b><span>档 30 注入功率</span></div>
      <div class="cwa-metric"><b id="cwa-signal">—</b><span>演练给定的链路信号</span></div>
      <div class="cwa-metric"><b id="cwa-jsr">—</b><span>干信比</span></div>
    </div>
  </div>
</article>

<article class="cwa-stage" id="cwa-stage-3">
  <div class="cwa-stage-head"><span class="cwa-num">3</span><div><h3>EMC 摸底</h3><p class="cwa-blurb">EMI 接收机与 RSA513A 全部接入后，方可运行传导、扫频与辐射补偿。</p></div></div>
  <h4>仪器状态</h4>
  <table>
    <thead><tr><th>仪器</th><th>本段角色</th><th>状态</th><th>驱动</th></tr></thead>
    <tbody>
      <tr><td>EMI 接收机</td><td>传导、扫频</td><td data-inst="emi_receiver"><span class="cwa-lamp" data-lamp="emi_receiver" aria-label="未接入"></span></td><td data-drive="emi_receiver">—</td></tr>
      <tr><td>RSA513A</td><td>辐射谱</td><td data-inst="analyzer_rsa513a"><span class="cwa-lamp" data-lamp="analyzer_rsa513a" aria-label="未接入"></span></td><td data-drive="analyzer_rsa513a">—</td></tr>
    </tbody>
  </table>
  <h4>操作</h4>
  <p class="cwa-op">传导与扫频使用 EMI 接收机。辐射使用 RSA513A，并以内存中的通路表与天线表补偿。限值线 60 dBµV 仅用于演示裕量计算。</p>
  <div class="cwa-actions">
    <button type="button" id="cwa-run-3" data-need="emi_receiver,analyzer_rsa513a" disabled>运行 EMC 摸底</button>
    <span class="cwa-need" id="cwa-need-3"></span>
  </div>
  <div id="cwa-out-3" hidden>
    <h4>数据与结果</h4>
    <p class="cwa-op">传导 · 检波 <span id="cwa-cond-det"></span>。模拟读数。</p>
    <table id="cwa-cond"><thead><tr><th>频点</th><th>分辨率带宽</th><th>读数</th><th>裕量</th></tr></thead><tbody></tbody></table>
    <p class="cwa-op" id="cwa-sweep-line"></p>
    <table id="cwa-rad"><thead><tr><th>频点</th><th>仪器读数</th><th>通路</th><th>天线</th><th>补偿后</th></tr></thead><tbody></tbody></table>
  </div>
</article>

<article class="cwa-stage" id="cwa-stage-4">
  <div class="cwa-stage-head"><span class="cwa-num">4</span><div><h3>报告口径</h3><p class="cwa-blurb">标定与 EMC 两步均已运行后，方可汇总本演练写入报告的新增口径。</p></div></div>
  <h4>仪器状态</h4>
  <table>
    <thead><tr><th>依据</th><th>报告用途</th><th>状态</th><th>驱动</th></tr></thead>
    <tbody>
      <tr><td>自漏表</td><td>接收链扣除</td><td><span class="cwa-lamp is-real" aria-label="已实测"></span></td><td>正式目录</td></tr>
      <tr><td>相对增益</td><td>档间差值</td><td><span class="cwa-lamp is-real" aria-label="已实测"></span></td><td>正式目录</td></tr>
      <tr><td>增益表</td><td>注入功率、干信比</td><td id="cwa-gain-state"><span class="cwa-lamp" data-lamp="gain-table" aria-label="待运行标定"></span></td><td>演练沙盒</td></tr>
      <tr><td>通路 / 天线</td><td>辐射补偿</td><td id="cwa-comp-state"><span class="cwa-lamp" data-lamp="comp-table" aria-label="待运行 EMC"></span></td><td>演练内存</td></tr>
    </tbody>
  </table>
  <h4>操作</h4>
  <p class="cwa-op">归档仍使用现有报告。本步只汇总沙盒增益表与辐射补偿相对现有口径的增量。</p>
  <div class="cwa-actions">
    <button type="button" id="cwa-run-4" disabled>汇总报告口径</button>
    <span class="cwa-need" id="cwa-need-4"></span>
  </div>
  <div id="cwa-out-4" hidden>
    <h4>数据与结果</h4>
    <table>
      <thead><tr><th></th><th>本演练新增口径</th></tr></thead>
      <tbody>
        <tr><td>干扰强度</td><td id="cwa-rep-jsr">—</td></tr>
        <tr><td>辐射谱</td><td id="cwa-rep-rad">—</td></tr>
        <tr><td>功率台阶</td><td>B210 维持线性增益，程控衰减器以 0.25 dB 步进</td></tr>
      </tbody>
    </table>
  </div>
</article>
<script type="application/json" id="cwa-preview">__PREVIEW_JSON__</script>
<script>
(function () {
  var root = document.getElementById('calibration-walkthrough-area');
  var raw = document.getElementById('cwa-preview');
  var rack = document.getElementById('cwa-rack');
  if (!root || !raw || !rack) { return; }
  var preview = JSON.parse(raw.textContent);
  var SLOTS = [
    { id: 'meter', name: '功率计', note: '默认不在位 · 无 VISA 槽位', api: null },
    { id: 'siggen_1433d', name: '1433D', note: '信号源', api: 'siggen_1433d' },
    { id: 'analyzer_rsa513a', name: 'RSA513A', note: '频谱仪', api: 'analyzer_rsa513a' },
    { id: 'mixer_13g', name: '13 GHz 混频', note: '本振在混频器内', api: 'mixer_13g' },
    { id: 'emi_receiver', name: 'EMI 接收机', note: '传导 / 扫频', api: 'emi_receiver' },
    { id: 'attenuator', name: '程控衰减器', note: '0.25 dB 网格', api: 'attenuator' }
  ];
  var NAMES = {};
  SLOTS.forEach(function (slot) { NAMES[slot.id] = slot.name; });
  NAMES.b210 = 'B210';
  var mode = { b210: 'off' };
  SLOTS.forEach(function (slot) { mode[slot.id] = 'off'; });
  var ran = { 1: false, 3: false };
  var db = function (n) { return (Math.round(Number(n) * 10) / 10).toFixed(1) + ' dBm'; };
  var face = function (value) {
    if (value === 'sim') { return { state: '仿真在位', drive: '模拟' }; }
    if (value === 'real') { return { state: '真机', drive: '真机' }; }
    return { state: '未接入', drive: '—' };
  };
  var syncApi = function (slot, value) {
    if (!slot.api) { return; }
    var action = value === 'sim' ? 'open' : 'close';
    fetch('/api/instruments/' + encodeURIComponent(slot.api) + '/' + action, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: '{}'
    }).catch(function () {});
  };
  var setLamp = function (id, kind) {
    Array.prototype.forEach.call(root.querySelectorAll('[data-lamp="' + id + '"]'), function (lamp) {
      lamp.className = 'cwa-lamp is-' + kind;
      lamp.setAttribute('aria-label', kind === 'sim' ? '模拟' : (kind === 'real' ? '在位' : '未接入'));
    });
  };
  var paint = function () {
    SLOTS.forEach(function (slot) {
      var card = rack.querySelector('[data-slot="' + slot.id + '"]');
      if (!card) { return; }
      card.classList.toggle('is-on', mode[slot.id] === 'sim');
      var input = card.querySelector('input');
      if (input) { input.checked = mode[slot.id] === 'sim'; }
      var shown = face(mode[slot.id]);
      setLamp(slot.id, mode[slot.id] === 'sim' ? 'sim' : 'off');
      Array.prototype.forEach.call(root.querySelectorAll('[data-drive="' + slot.id + '"]'), function (cell) {
        cell.textContent = shown.drive;
      });
    });
    var b210Card = rack.querySelector('[data-slot="b210"]');
    if (b210Card) { b210Card.classList.toggle('is-real', mode.b210 === 'real'); }
    var b210Shown = mode.b210 === 'real'
      ? { state: '在位', drive: '真机' }
      : { state: '未检出', drive: '—' };
    setLamp('b210', mode.b210 === 'real' ? 'real' : 'off');
    Array.prototype.forEach.call(root.querySelectorAll('[data-drive="b210"]'), function (cell) {
      cell.textContent = b210Shown.drive;
    });
    Array.prototype.forEach.call(root.querySelectorAll('button[data-need]'), function (btn) {
      var need = btn.getAttribute('data-need').split(',');
      var missing = need.filter(function (id) { return mode[id] === 'off'; });
      var ready = missing.length === 0;
      btn.disabled = !ready;
      var hint = document.getElementById('cwa-need-' + btn.id.slice(-1));
      if (hint && btn.id.indexOf('cwa-run-') === 0) {
        hint.textContent = ready ? '本步仪器均已打开模拟，或已由探测确认为真机。' : ('尚缺：' + missing.map(function (id) { return NAMES[id] || id; }).join('、'));
        hint.classList.toggle('is-ready', ready);
      }
      var stage = document.getElementById('cwa-stage-' + btn.id.slice(-1));
      if (stage && btn.id.indexOf('cwa-run-') === 0) { stage.classList.toggle('is-armed', ready); }
    });
    var report = document.getElementById('cwa-run-4');
    var reportNeed = document.getElementById('cwa-need-4');
    var reportReady = ran[1] && ran[3];
    report.disabled = !reportReady;
    var wait = [];
    if (!ran[1]) { wait.push('标定'); }
    if (!ran[3]) { wait.push('EMC 摸底'); }
    reportNeed.textContent = reportReady ? '标定与 EMC 均已运行。' : ('尚待完成：' + wait.join('、'));
    reportNeed.classList.toggle('is-ready', reportReady);
    document.getElementById('cwa-stage-4').classList.toggle('is-armed', reportReady);
    setLamp('gain-table', ran[1] ? 'sim' : 'off');
    setLamp('comp-table', ran[3] ? 'sim' : 'off');
  };
  SLOTS.forEach(function (slot) {
    var card = document.createElement('div');
    card.className = 'cwa-slot';
    card.setAttribute('data-slot', slot.id);
    var head = document.createElement('div');
    head.className = 'cwa-slot-head';
    var lamp = document.createElement('span');
    lamp.className = 'cwa-lamp';
    lamp.setAttribute('data-lamp', slot.id);
    lamp.setAttribute('aria-label', '未接入');
    var title = document.createElement('strong');
    title.textContent = slot.name;
    head.appendChild(lamp);
    head.appendChild(title);
    var note = document.createElement('em');
    note.textContent = slot.note;
    var toggle = document.createElement('label');
    toggle.className = 'cwa-sim-switch';
    var input = document.createElement('input');
    input.type = 'checkbox';
    input.setAttribute('aria-label', slot.name + ' 打开模拟');
    input.addEventListener('change', function () {
      mode[slot.id] = input.checked ? 'sim' : 'off';
      syncApi(slot, mode[slot.id]);
      paint();
    });
    var track = document.createElement('span');
    track.className = 'cwa-track';
    track.setAttribute('aria-hidden', 'true');
    var word = document.createElement('span');
    word.textContent = '打开模拟';
    toggle.appendChild(input);
    toggle.appendChild(track);
    toggle.appendChild(word);
    card.appendChild(head);
    card.appendChild(note);
    card.appendChild(toggle);
    rack.appendChild(card);
  });
  var locked = document.createElement('div');
  locked.className = 'cwa-slot';
  locked.setAttribute('data-slot', 'b210');
  var b210Head = document.createElement('div');
  b210Head.className = 'cwa-slot-head';
  var b210Lamp = document.createElement('span');
  b210Lamp.className = 'cwa-lamp';
  b210Lamp.setAttribute('data-lamp', 'b210');
  b210Lamp.setAttribute('aria-label', '未接入');
  var b210Title = document.createElement('strong');
  b210Title.textContent = 'B210';
  b210Head.appendChild(b210Lamp);
  b210Head.appendChild(b210Title);
  var b210Note = document.createElement('em');
  b210Note.id = 'cwa-b210-note';
  b210Note.textContent = '正在按总览页同一接口探测……';
  locked.appendChild(b210Head);
  locked.appendChild(b210Note);
  rack.appendChild(locked);

  fetch('/api/status/backend').then(function (resp) {
    if (!resp.ok) { throw new Error('HTTP ' + resp.status); }
    return resp.json();
  }).then(function (data) {
    var hit = !!(data && data.available === true && data.backend === 'b210');
    mode.b210 = hit ? 'real' : 'off';
    var note = document.getElementById('cwa-b210-note');
    note.textContent = hit
      ? ('已检出真机。' + (data.note || ''))
      : ('未检出。' + ((data && data.note) || '与总览页后端状态一致。'));
    paint();
  }).catch(function (err) {
    mode.b210 = 'off';
    document.getElementById('cwa-b210-note').textContent = '探测失败：' + (err.message || err);
    paint();
  });

  fetch('/api/instruments').then(function (resp) { return resp.json(); }).then(function (data) {
    var visa = data.visa || {};
    var line = document.getElementById('cwa-visa');
    var slots = (visa.slots || []).map(function (slot) {
      return slot.instrument + ' ' + slot.command_map;
    }).join('；');
    line.textContent = 'VISA 接入层：pyvisa ' + (visa.pyvisa_available ? '可用' : '不可用') +
      (visa.pyvisa_available ? '' : '（' + (visa.install_hint || '真机地址未连接') + '）') +
      (slots ? '。命令映射：' + slots + '。' : '。') +
      '大型仪器默认不在位；打开模拟后才按仿真计入。真机接入留待仪器到位后再实现。';
  }).catch(function () {
    document.getElementById('cwa-visa').textContent = 'VISA 接入层暂未读到。大型仪器仍默认不在位，可打开模拟后计入。';
  });

  var gainBody = document.querySelector('#cwa-gain tbody');
  (preview.points || []).forEach(function (row) {
    var tr = document.createElement('tr');
    [String(row.gain_step), db(row.source_dbm), db(row.meter_dbm), db(row.table_dbm)].forEach(function (text) {
      var td = document.createElement('td');
      td.textContent = text;
      tr.appendChild(td);
    });
    gainBody.appendChild(tr);
  });
  var steps = (preview.atten_steps_db || []).map(function (step) { return Number(step).toFixed(2); });
  document.getElementById('cwa-ladder').textContent =
    '衰减器依次置于 ' + steps.join(' / ') + ' dB。B210 维持线性工作增益。';
  document.getElementById('cwa-injected').textContent = db(preview.injected_power_dbm);
  document.getElementById('cwa-signal').textContent = db(preview.signal_power_dbm);
  document.getElementById('cwa-jsr').textContent = Number(preview.jsr_db).toFixed(1) + ' dB';
  document.getElementById('cwa-rep-jsr').textContent =
    '档 ' + preview.lookup_step + ' → 注入 ' + db(preview.injected_power_dbm) +
    '，干信比 ' + Number(preview.jsr_db).toFixed(1) + ' dB';
  var cond = preview.conduction || {};
  document.getElementById('cwa-cond-det').textContent = cond.detector || '';
  var condBody = document.querySelector('#cwa-cond tbody');
  (cond.readings || []).forEach(function (row) {
    var tr = document.createElement('tr');
    [row.freq_label, row.rbw_khz + ' kHz', row.power_dbuv + ' dBµV', row.margin_db + ' dB'].forEach(function (text) {
      var td = document.createElement('td');
      td.textContent = text;
      tr.appendChild(td);
    });
    condBody.appendChild(tr);
  });
  var sweep = preview.sweep || {};
  document.getElementById('cwa-sweep-line').textContent =
    '扫频 · 检波 ' + (sweep.detector || '') + '，分辨率带宽 ' + sweep.rbw_khz +
    ' kHz。' + sweep.n_points + ' 个频点中，超过门限的杂散为 ' + sweep.n_spurious + ' 个。模拟读数。';
  var radBody = document.querySelector('#cwa-rad tbody');
  var lift = null;
  (preview.radiation || []).forEach(function (row) {
    if (row.freq_mhz === 2450) { lift = Math.round((row.p_actual - row.p_measured) * 10) / 10; }
    var tr = document.createElement('tr');
    [row.freq_mhz + ' MHz', db(row.p_measured), row.l_link + ' dB', row.c_ant + ' dB', db(row.p_actual)].forEach(function (text) {
      var td = document.createElement('td');
      td.textContent = text;
      tr.appendChild(td);
    });
    radBody.appendChild(tr);
  });
  if (lift !== null) {
    document.getElementById('cwa-rep-rad').textContent = '2.450 GHz 经补偿后高于仪器读数 ' + lift.toFixed(1) + ' dB';
  }

  var rejectMsg = document.getElementById('cwa-reject-msg');
  var post = function (action) {
    rejectMsg.hidden = true;
    fetch('/api/calibration/walkthrough', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: action })
    }).then(function (resp) {
      if (!resp.ok) { return resp.json().then(function (err) { throw new Error(JSON.stringify(err)); }); }
      return resp.json();
    }).then(function (data) {
      if (action === 'reject') {
        rejectMsg.hidden = false;
        rejectMsg.textContent = data.error || '未返回拒用说明';
        return;
      }
      if (!data.ok || !data.jsr || data.jsr.status !== 'ok') {
        rejectMsg.hidden = false;
        rejectMsg.textContent = (data.jsr && data.jsr.note) || '标定未完成';
        return;
      }
      document.getElementById('cwa-injected').textContent = db(data.jsr.injected_power_dbm);
      document.getElementById('cwa-jsr').textContent = Number(data.jsr.jsr_db).toFixed(1) + ' dB';
      document.getElementById('cwa-file').textContent = data.table_path + ' 已写入演练沙盒。' + data.real_dir + ' 未改。';
      document.getElementById('cwa-out-1').hidden = false;
      if (data.tables) {
        renderSandbox({ dir: data.sandbox_dir, tables: data.tables });
      }
      ran[1] = true;
      paint();
    }).catch(function (err) {
      rejectMsg.hidden = false;
      rejectMsg.textContent = String(err.message || err);
    });
  };
  document.getElementById('cwa-run-1').addEventListener('click', function () { post('commit'); });
  document.getElementById('cwa-reject').addEventListener('click', function () { post('reject'); });
  document.getElementById('cwa-run-2').addEventListener('click', function () {
    document.getElementById('cwa-out-2').hidden = false;
  });
  document.getElementById('cwa-run-3').addEventListener('click', function () {
    document.getElementById('cwa-out-3').hidden = false;
    ran[3] = true;
    paint();
  });
  document.getElementById('cwa-run-4').addEventListener('click', function () {
    document.getElementById('cwa-out-4').hidden = false;
  });
  paint();
  var renderSandbox = function (payload) {
    var lead = document.getElementById('cwa-sim-cal-lead');
    var grid = document.getElementById('cwa-sim-cal-grid');
    if (!lead || !grid) { return; }
    lead.textContent = '演练沙盒 ' + (payload.dir || '') + '。不读取 fn_work/calibrations/。';
    grid.textContent = '';
    (payload.tables || []).forEach(function (table) {
      var card = document.createElement('div');
      var present = table.status === 'ok';
      var tone = present ? 'ok' : (table.status === 'empty' ? 'empty' : (table.status === 'error' ? 'error' : 'missing'));
      card.className = 'cwa-cal-card ' + tone;
      var top = document.createElement('div');
      top.className = 'cwa-cal-top';
      var title = document.createElement('h3');
      title.textContent = table.title;
      var badge = document.createElement('span');
      badge.className = 'cwa-cal-badge';
      badge.textContent = present ? '已建表' : (table.status === 'empty' ? '空表' : (table.status === 'error' ? '无法读取' : '缺失'));
      top.appendChild(title);
      top.appendChild(badge);
      card.appendChild(top);
      var what = document.createElement('p');
      what.className = 'cwa-cal-what';
      what.textContent = table.what;
      var fact = document.createElement('p');
      fact.className = 'cwa-cal-fact';
      fact.textContent = table.fact;
      var file = document.createElement('p');
      file.className = 'cwa-cal-file';
      file.textContent = table.file;
      card.appendChild(what);
      card.appendChild(fact);
      card.appendChild(file);
      grid.appendChild(card);
    });
  };
  fetch('/api/calibration/walkthrough').then(function (resp) {
    if (!resp.ok) { throw new Error('HTTP ' + resp.status); }
    return resp.json();
  }).then(renderSandbox).catch(function () {
    var lead = document.getElementById('cwa-sim-cal-lead');
    if (lead) { lead.textContent = '演练沙盒暂未读到。运行标定后会按模拟文件刷新。'; }
  });
})();
</script>
</section>
"""
