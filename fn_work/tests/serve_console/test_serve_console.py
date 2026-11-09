"""serve_console 对抗测试：dry_run 装配+TestClient 路由可达/uvicorn 拉起 mock+
缺库 ConsoleError pip 提示/端口占用拒（dry_run 不检）/config 形状错 ValueError。

用例名统一 test_console_api_ 前缀——`pytest -k console_api` 可整体发现本文件
用例（B19 三轴中#4 slug 可发现性修订）。

测试不真起服务：真拉起路径以 sys.modules 注入假 uvicorn（MagicMock 断言调用，
不真跑）；缺库路径以 sys.modules 注入 None（无论环境是否装有 uvicorn 均可复现）。
"""
import socket
import sys
import time
import types
from unittest.mock import MagicMock

import pytest

from src.localize_console_assets.mount_console_extensions import VENDOR_VUE_PATH
from src.serve_console.serve_console import ConsoleError, _port_in_use, serve_console

try:  # TestClient 同源依赖 fastapi+httpx——任一缺失即整族 skip
    from fastapi.testclient import TestClient

    _HAS_TESTCLIENT = True
except ImportError:  # pragma: no cover - 环境相关
    _HAS_TESTCLIENT = False

needs_fastapi = pytest.mark.skipif(
    not _HAS_TESTCLIENT, reason="环境缺 fastapi/httpx——TestClient 不可用"
)


def _base_config(tmp_path):
    """合法最小 config（tmp 目录就位，显式端口避开缺省 8000 撞环境）。"""
    sdir = tmp_path / "scenarios"
    sdir.mkdir(exist_ok=True)
    rroot = tmp_path / "reports"
    rroot.mkdir(exist_ok=True)
    return {
        "scenario_dir": str(sdir),
        "report_root": str(rroot),
        "port": 8123,
        "host": "127.0.0.1",
        "stop_flag": {"flag": False},
    }


def _free_port() -> int:
    """取一个当前空闲的本地端口（bind(0) 后立即释放，探测窗口内可用）。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _bind_ok(port: int, *, reuse: bool) -> bool:
    """裸 bind 探测（测试侧自足，不复用被测函数）。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        if reuse:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def _time_wait_port() -> tuple[int, list[socket.socket]]:
    """造一个真实 TIME_WAIT 端口：监听→接入→服务端先关（主动关闭方）→
    等内核进入「无监听但无 SO_REUSEADDR 绑不上」的残留态。

    返回 (port, 待清理 socket 列表)；socket 关闭只关本进程句柄，内核 TIME_WAIT
    残留由测试期决定（不依赖跨进程）。
    """
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    port = srv.getsockname()[1]
    srv.listen(1)
    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    client.connect(("127.0.0.1", port))
    accepted, _ = srv.accept()
    accepted.close()  # 服务端侧先关=主动关闭方
    srv.close()
    client.close()
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        if not _bind_ok(port, reuse=False) and _bind_ok(port, reuse=True):
            return port, [srv, client, accepted]
        time.sleep(0.02)
    pytest.fail(f"3s 内未进入 TIME_WAIT 残留态（port={port}）")


def _half_open_reuse_port() -> tuple[int, socket.socket]:
    """造一个「bind 未 listen + SO_REUSEADDR」半开占用端口（R119 反例夹具）：

    该形态与真 TIME_WAIT 在两探下同形（无 reuse 绑不上、带 reuse 可绑），旧口径
    误归 time_wait 提示等待；须由内核残留表细分归 occupied。返回 (port, 占用
    socket)，调用方 finally 关闭。
    """
    occupier = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    occupier.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    occupier.bind(("127.0.0.1", 0))
    return occupier.getsockname()[1], occupier


def _mixed_time_wait_half_open_port() -> tuple[int, list[socket.socket]]:
    """造一个**混态**端口（F-1/D-2 反例夹具）：真 TIME_WAIT 残留表项（主动关+
    双关落表）+ 同端口 bind 未 listen+SO_REUSEADDR 半开占用 socket 并存。

    残留表条目仍全为 06（半开占用不出 /proc/net/tcp），_time_wait_residual 与
    纯 TW 同形命中；但占用方永不释放，给「等待」提示即无效等待。返回 (port,
    待清理 socket 列表)，调用方 finally 关闭。
    """
    port, sockets = _time_wait_port()
    occupier = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    occupier.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    occupier.bind(("127.0.0.1", port))
    return port, sockets + [occupier]


# ---- dry_run：装配不出网 ----


@needs_fastapi
def test_console_api_dry_run_returns_app_not_launched(tmp_path):
    """① dry_run=True→{'app', 'launched': False, 'port', 'host'}，不起服务。"""
    cfg = _base_config(tmp_path)
    cfg["dry_run"] = True
    result = serve_console(cfg)
    assert result["launched"] is False
    assert result["port"] == 8123
    assert result["host"] == "127.0.0.1"
    assert hasattr(result["app"], "state")  # create_console_app 产物（ASGI app）


@needs_fastapi
def test_console_api_dry_run_app_serves_scenarios_route(tmp_path):
    """② dry_run 返回的 app 可直接 TestClient 打 create 路由（/api/scenarios）。"""
    sdir = tmp_path / "scenarios"
    sdir.mkdir()  # 先落 yaml 再让 _base_config 的 mkdir 就位
    (sdir / "tone_demo.yaml").write_text(
        "# desc: 定频音演示\nstyle: tone\npower_dbm: -20\n", encoding="utf-8"
    )
    cfg = _base_config(tmp_path)
    cfg["dry_run"] = True
    result = serve_console(cfg)
    with TestClient(result["app"]) as client:
        resp = client.get("/api/scenarios")
    assert resp.status_code == 200
    body = resp.json()
    assert body["count"] == 1
    assert body["cards"][0]["name"] == "tone_demo"


@needs_fastapi
def test_console_api_default_port_when_omitted(tmp_path):
    """③ config 缺 port/host→缺省 8000/127.0.0.1 原样回显。"""
    cfg = _base_config(tmp_path)
    del cfg["port"]
    del cfg["host"]
    result = serve_console({**cfg, "dry_run": True})
    assert result["port"] == 8000
    assert result["host"] == "127.0.0.1"


@needs_fastapi
def test_console_api_default_runner_placeholder(tmp_path):
    """④ 未注入 runner→deps 里为真实运行器（可调用，缺省构造）——网页「开始」
    真跑测试（阻断①(b)）：不完整载荷 {'style':'tone'}（缺 fs）不再 noop 回执，
    而是真实校验失败回执 exit_code=2（run_scenario 真实返回值）。"""
    cfg = _base_config(tmp_path)
    assert "runner" not in cfg
    result = serve_console({**cfg, "dry_run": True})
    runner = result["app"].state.deps["runner"]
    assert callable(runner)
    receipt = runner({"style": "tone"})
    assert receipt["status"] == "validation_failed"  # 真实校验（缺 fs → exit 2 口径）
    assert receipt["exit_code"] == 2
    assert "fs" in receipt["error"]


@needs_fastapi
def test_console_api_shared_stop_flag_wired_by_identity(tmp_path):
    """⑤ config['stop_flag'] 原对象直通 app.state.deps（/api/stop 与急停共享）。"""
    cfg = _base_config(tmp_path)
    cfg["dry_run"] = True
    result = serve_console(cfg)
    assert result["app"].state.deps["stop_flag"] is cfg["stop_flag"]


# ---- 真拉起：mock uvicorn，不真跑 ----


@needs_fastapi
def test_console_api_readme_way3_out_of_box(tmp_path, monkeypatch):
    """README 方式三开箱即用回归（阻断A）：缺省命令原样可跑——

    不预建 scenarios/ 目录、不传 static_pages、dry_run=True+TestClient：
    ① scenario_dir 缺失→自动建空目录（相对 cwd）；② static_pages 未传→七页
    产出注入（R56 改造：localize_console_assets 缺省骨架+render_console_pages
    运行页经 CDN→vendor 切换——全站零 CDN，断网全可用；旧断言 unpkg CDN 注入
    随本改造同步废止）；③ /pages/index 无后缀回退 index.html → 200 含本地
    vendor script；/api/scenarios 200 空卡（不再 400）。
    """
    import os

    monkeypatch.chdir(tmp_path)  # README 'cd fn_work' 等价：相对 cwd 的 scenarios/
    result = serve_console(
        {"scenario_dir": "scenarios", "report_root": "runs", "port": 18123, "dry_run": True}
    )
    assert result["launched"] is False
    assert os.path.isdir(tmp_path / "scenarios")  # ① 缺失目录自动建
    # ② 七页产出注入（键带 .html 后缀；B23-F3：vendor 不落盘 scenarios/——
    # /assets/vendor 路由恒服务仓内文件，死副本无人消费）
    assert set(result["app"].state.deps["static_pages"]) == {
        f"{slug}.html"
        for slug in (
            "overview", "index", "reports", "data", "ai", "instruments", "ledger",
        )
    }
    assert not (tmp_path / "scenarios" / "vendor").exists()
    with TestClient(result["app"]) as client:
        page = client.get("/pages/index")  # ③ 无后缀名 → index.html 回退
        overview = client.get("/pages/overview")  # 骨架页同经 /pages 托管
        cards = client.get("/api/scenarios")
        miss = client.get("/api/runs")  # report_root 未建：仍按原口径 400（不在本修范围）
    assert page.status_code == 200
    assert "vue.global.prod.js" in page.text  # 本地 vendor script 注入
    assert "unpkg.com" not in page.text  # 零 CDN（R56 断网全可用）
    assert overview.status_code == 200 and 'id="console-nav"' in overview.text
    assert cards.status_code == 200  # 空目录不再 400
    assert cards.json() == {"cards": [], "count": 0}
    assert miss.status_code == 400


@needs_fastapi
def test_console_api_default_assembly_no_vendor_copy_in_scenario_dir(tmp_path):
    """B23-F3 回归：tmp scenario_dir 缺省装配→不向 scenario_dir 落 vendor 死副本
    （157KB 白写无人消费——路由恒服务仓内文件）；vendor 路由仍 200 且逐字节
    对拍仓内源文件（断网全可用不受影响）。"""
    cfg = _base_config(tmp_path)
    cfg["dry_run"] = True
    result = serve_console(cfg)
    assert not (tmp_path / "scenarios" / "vendor").exists()  # 零 vendor 落盘
    with TestClient(result["app"]) as client:
        resp = client.get("/assets/vendor/vue.global.prod.js")
    assert resp.status_code == 200  # 路由照常服务仓内文件
    assert resp.content == VENDOR_VUE_PATH.read_bytes()


@needs_fastapi
def test_console_api_explicit_static_pages_not_overridden(tmp_path):
    """显式 static_pages 原样直通（不触发自动渲染注入）。"""
    cfg = _base_config(tmp_path)
    cfg["dry_run"] = True
    cfg["static_pages"] = {"custom.html": "<html>custom</html>"}
    result = serve_console(cfg)
    assert result["app"].state.deps["static_pages"] == {"custom.html": "<html>custom</html>"}


@needs_fastapi
def test_console_api_default_index_injects_scenario_editor(tmp_path):
    """R57 wired 回归：缺省装配的 index 运行页注入场景编辑器区块（serve_console
    运行页区块挂载点）——区块根 id+CRUD 接线+装配期场景卡片内嵌均在位；
    显式 static_pages 直通则不注入（区块注入仅缺省七页产出路径）。"""
    sdir = tmp_path / "scenarios"
    sdir.mkdir()
    (sdir / "tone_seed.yaml").write_text(
        "style: tone\nfs: 1.0e6\npower_dbm: -20\nbands:\n  - [2400.0, 2483.5]\n"
        "shielded_box: true\ndut_scope: self_built\n",
        encoding="utf-8",
    )
    cfg = _base_config(tmp_path)
    cfg["dry_run"] = True
    result = serve_console(cfg)
    with TestClient(result["app"]) as client:
        page = client.get("/pages/index").text
        skeleton = client.get("/pages/overview").text  # 其余六页不受注入影响
    assert 'id="scenario-editor"' in page
    assert "method: 'PUT'" in page and "method: 'DELETE'" in page  # CRUD 接线在位
    assert '<option value="tone_seed">' in page  # 装配期卡片进目标下拉
    assert 'id="scenario-editor"' not in skeleton

    cfg2 = _base_config(tmp_path)
    cfg2["dry_run"] = True
    cfg2["static_pages"] = {"index.html": "<html><body>x</body></html>"}
    result2 = serve_console(cfg2)
    with TestClient(result2["app"]) as client2:
        page2 = client2.get("/pages/index").text
    assert "scenario-editor" not in page2  # 显式直通：不注入


@needs_fastapi
def test_console_api_default_reports_page_injects_report_view_area(tmp_path):
    """R60 wired 回归：缺省装配的 reports 页注入报告查看区（serve_console 报告
    阅读视图挂载点——?run=<id> 驱动 fetch /api/runs/{id}/report 渲染+plots 图
    列表+files 下载链接+溯源徽标）；区块根 id+fetch 接线在位且零外链；其余骨架
    页不受注入影响；显式 static_pages 直通则不注入（同 R57 口径）。"""
    cfg = _base_config(tmp_path)
    cfg["dry_run"] = True
    result = serve_console(cfg)
    with TestClient(result["app"]) as client:
        page = client.get("/pages/reports").text
        overview = client.get("/pages/overview").text
    assert 'id="report-view-area"' in page
    assert "'/api/runs/' + encodeURIComponent(runId)" in page  # fetch 接线在位
    assert "'/report'" in page and "'/files/' + fname" in page  # 三端点消费
    assert "traceability-badge" in page  # 溯源徽标透显接线
    assert "http://" not in page and "https://" not in page  # 零外链
    assert 'id="report-view-area"' not in overview  # 其余骨架页不受影响

    cfg2 = _base_config(tmp_path)
    cfg2["dry_run"] = True
    cfg2["static_pages"] = {"reports.html": "<html><body>x</body></html>"}
    result2 = serve_console(cfg2)
    with TestClient(result2["app"]) as client2:
        page2 = client2.get("/pages/reports").text
    assert "report-view-area" not in page2  # 显式直通：不注入


@needs_fastapi
def test_console_api_default_ai_page_injects_train_eval_infer_areas(tmp_path):
    """R65/R66/R67 wired 回归：缺省装配的 ai 页注入训练/评估/推理三页区
    （train-panel/eval-panel/infer-panel 挂载点——三区块根 id+/api/ai/* 端点
    接线在位且零外链）；其余骨架页不受注入影响；显式 static_pages 直通则
    不注入（同 R57/R60 口径）。"""
    cfg = _base_config(tmp_path)
    cfg["dry_run"] = True
    result = serve_console(cfg)
    with TestClient(result["app"]) as client:
        page = client.get("/pages/ai").text
        overview = client.get("/pages/overview").text
    assert 'id="train-panel-area"' in page  # R65 训练面板
    assert 'id="eval-panel-area"' in page  # R66 评估面板
    assert 'id="infer-panel-area"' in page  # R67 推理面板
    assert "'/api/ai/train'" in page and "'/api/ai/models'" in page  # R65 端点接线
    assert "'/api/ai/evaluate'" in page  # R66 端点接线
    assert "'/api/ai/infer'" in page  # R67 端点接线
    assert "http://" not in page and "https://" not in page  # 零外链
    assert "train-panel-area" not in overview  # 其余骨架页不受影响

    cfg2 = _base_config(tmp_path)
    cfg2["dry_run"] = True
    cfg2["static_pages"] = {"ai.html": "<html><body>x</body></html>"}
    result2 = serve_console(cfg2)
    with TestClient(result2["app"]) as client2:
        page2 = client2.get("/pages/ai").text
    assert "train-panel-area" not in page2  # 显式直通：不注入


@needs_fastapi
def test_console_api_ai_page_infer_domain_display_wiring(tmp_path):
    """B84·域三十五 R152 接线（serve_console 面①）：缺省装配 ai 页推理结果行
    domain 透传展示接线在位——「域：」文案+三形态映射（sim/真机/未定）+带则
    显示判空守卫（无 domain 键的行不展示）；零外链红线不破。"""
    cfg = _base_config(tmp_path)
    cfg["dry_run"] = True
    result = serve_console(cfg)
    with TestClient(result["app"]) as client:
        page = client.get("/pages/ai").text
    assert "'域：' + domainText(data.domain)" in page  # 带则显示透传接线
    assert "sim: 'sim'" in page and "b210: '真机'" in page  # 三形态文案
    assert "undetermined: '未定'" in page
    assert "data.domain != null" in page  # 判空守卫（带则显示）
    assert "http://" not in page and "https://" not in page  # 零外链红线


@needs_fastapi
def test_console_api_infer_endpoint_domain_in_payload(tmp_path, monkeypatch):
    """B84·域三十五 R152 接线（serve_console 面②）：TestClient 实打 POST
    /api/ai/infer（sim 条目+全局 sim 域模型预置，隔离锚 tmp）→200 载荷带
    domain='sim'——AI 页「带则显示」的数据面（带 domain 的载荷；B85
    predict_style 全链出 domain 前的透传口径）。"""
    import json as _json
    import os as _os

    import numpy as _np

    from src.index_dataset.index_dataset import index_dataset
    from src.infer_style_entry import infer_style_entry as _infer_module
    from src.predict_style.predict_style import SEVEN_STYLE_LABELS

    runs_root = _os.path.join(str(tmp_path), "reports")
    rec_dir = _os.path.join(runs_root, "20260101-000000", "recordings")
    _os.makedirs(rec_dir, exist_ok=True)
    iq = _np.exp(1j * 2.0 * _np.pi * 0.1 * _np.arange(4096)).astype(_np.complex64)
    iq.tofile(_os.path.join(rec_dir, "rec.sigmf-data"))
    meta = {
        "global": {
            "core:sample_rate": 1e6,
            "core:datatype": "cf32_le",
            "core:num_samples": int(iq.size),
        },
        "captures": [{"core:sample_start": 0}],
        "annotations": [
            {"core:sample_start": 0, "core:sample_count": int(iq.size), "jam:style": "tone"}
        ],
    }
    with open(_os.path.join(rec_dir, "rec.sigmf-meta"), "w", encoding="utf-8") as fh:
        _json.dump(meta, fh)
    index_dataset(
        "register",
        record={
            "run_id": "20260101-000000",
            "path": rec_dir,
            "style": "tone",
            "freq_mhz": 2400.0,
            "date": "20260101",
            "backend": "sim",  # sim 条目——缺省回落按域解析的入口语境
        },
        index_path=_os.path.join(runs_root, "dataset-index.json"),
        runs_root=runs_root,
    )
    global_models = tmp_path / "global-models"
    global_models.mkdir()
    with open(
        global_models / "style_classifier_sim.json", "w", encoding="utf-8"
    ) as fh:
        _json.dump({"kind": "cnn_dummy", "labels": list(SEVEN_STYLE_LABELS)}, fh)
    monkeypatch.setattr(
        _infer_module, "resolve_models_dir", lambda repo_root=None: global_models
    )
    cfg = _base_config(tmp_path)
    cfg["report_root"] = runs_root  # /api/ai/infer 索引落点（R63 同口径派生）
    cfg["dry_run"] = True
    result = serve_console(cfg)
    with TestClient(result["app"]) as client:
        resp = client.post("/api/ai/infer", json={"run_id": "20260101-000000"})
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["status"] == "ok" and payload["label"] == "tone"
    assert payload["domain"] == "sim"  # 带 domain 的载荷（带则显示的数据面）


@needs_fastapi
def test_console_api_models_endpoint_natural_dual_domain_listing(tmp_path, monkeypatch):
    """B84·域三十五 R152（serve_console 面③核对）：GET /api/ai/models 经
    models 目录 *.json 枚举——双域文件（style_classifier.json+
    style_classifier_sim.json）自然同列（隔离锚 tmp），不为列表加新功能
    （既有 list_model_files 口径零变）。"""
    from src.launch_classifier_training import (
        launch_classifier_training as _launch_module,
    )

    global_models = tmp_path / "global-models"
    global_models.mkdir()
    for name in ("style_classifier.json", "style_classifier_sim.json"):
        (global_models / name).write_text(
            '{"kind": "cnn_dummy", "labels": ["tone"]}', encoding="utf-8"
        )
    monkeypatch.setattr(
        _launch_module, "resolve_models_dir", lambda repo_root=None: global_models
    )
    cfg = _base_config(tmp_path)
    cfg["dry_run"] = True
    result = serve_console(cfg)
    with TestClient(result["app"]) as client:
        resp = client.get("/api/ai/models")
    payload = resp.json()
    names = {row["name"] for row in payload["models"]}
    assert names == {"style_classifier.json", "style_classifier_sim.json"}  # 自然双域
    assert payload["count"] == 2
    assert payload["models_dir"] == str(global_models)


@needs_fastapi
def test_console_api_default_pages_inject_calibration_and_ledger_audit_areas(tmp_path):
    """R70/R71 wired 回归：缺省装配的 instruments 页注入标定看板区（instrument
    挂载点附近——calibration-status 区块：三件只读看板+合成演示一键走，GET
    /api/calibration 接线在位且零外链）、ledger 页注入台账审计页区
    （ledger-audit 区块——audit-report/ledger-detail 挂载点，GET /api/ledger/audit
    只读接线在位）；其余骨架页不受注入影响；显式 static_pages 直通则不注入
    （同 R57/R60 口径）。"""
    cfg = _base_config(tmp_path)
    cfg["dry_run"] = True
    result = serve_console(cfg)
    with TestClient(result["app"]) as client:
        instruments = client.get("/pages/instruments").text
        ledger = client.get("/pages/ledger").text
        overview = client.get("/pages/overview").text
    # R70 标定页区（instruments 页）
    assert 'id="calibration-status-area"' in instruments
    assert "'/api/calibration'" in instruments  # 看板 fetch 接线在位
    assert "'/api/calibration?demo=1'" in instruments  # 合成演示触发接线
    assert "合成数据演示" in instruments and "只读" in instruments
    # R71 台账审计页区（ledger 页）
    assert 'id="ledger-audit-area"' in ledger
    assert "'/api/ledger/audit'" in ledger  # 只读审计 fetch 接线在位
    assert "audit-report" in ledger and "ledger-detail" in ledger  # 两挂载点消费
    assert "无写清单入口" in ledger or "只读" in ledger
    # 零外链+其余骨架页不受影响
    for page in (instruments, ledger):
        assert "http://" not in page and "https://" not in page
    assert "calibration-status-area" not in overview
    assert "ledger-audit-area" not in overview

    cfg2 = _base_config(tmp_path)
    cfg2["dry_run"] = True
    cfg2["static_pages"] = {
        "instruments.html": "<html><body>x</body></html>",
        "ledger.html": "<html><body>y</body></html>",
    }
    result2 = serve_console(cfg2)
    with TestClient(result2["app"]) as client2:
        page2 = client2.get("/pages/instruments").text
        page3 = client2.get("/pages/ledger").text
    assert "calibration-status-area" not in page2  # 显式直通：不注入
    assert "ledger-audit-area" not in page3


@needs_fastapi
def test_console_api_default_instruments_page_injects_demo_three_areas(tmp_path):
    """R72/R73/R74 wired 回归：缺省装配的 instruments 页注入二期演示三页区
    （sitl-bridge SITL 桥 dry_run 映射预览区+rl-policy sim 冒烟区+rff-pipeline
    管道 smoke 区——三区块根 id+/api/demo/sitl|rl|rff 端点接线在位且零外链）；
    其余骨架页不受注入影响；显式 static_pages 直通则不注入（同 R57/R60 口径）。"""
    cfg = _base_config(tmp_path)
    cfg["dry_run"] = True
    result = serve_console(cfg)
    with TestClient(result["app"]) as client:
        instruments = client.get("/pages/instruments").text
        overview = client.get("/pages/overview").text
        ledger = client.get("/pages/ledger").text
    # R72 SITL 桥演示页区（instruments 页）
    assert 'id="sitl-bridge-area"' in instruments
    assert "'/api/demo/sitl'" in instruments  # dry_run 映射预览 fetch 接线
    assert "映射预览" in instruments and "run_id" in instruments
    # R73 RL 策略演示页区（instruments 页）
    assert 'id="rl-policy-area"' in instruments
    assert "'/api/demo/rl'" in instruments  # sim 冒烟 fetch 接线
    assert "reward_history" in instruments and "fallback" in instruments.lower()
    # R74 RFF 管道演示页区（instruments 页）
    assert 'id="rff-pipeline-area"' in instruments
    assert "'/api/demo/rff'" in instruments  # smoke fetch 接线
    assert "阶段进度" in instruments and "产物清单" in instruments
    # 零外链+其余骨架页不受影响
    assert "http://" not in instruments and "https://" not in instruments
    for page in (overview, ledger):
        assert "sitl-bridge-area" not in page
        assert "rl-policy-area" not in page
        assert "rff-pipeline-area" not in page

    cfg2 = _base_config(tmp_path)
    cfg2["dry_run"] = True
    cfg2["static_pages"] = {"instruments.html": "<html><body>x</body></html>"}
    result2 = serve_console(cfg2)
    with TestClient(result2["app"]) as client2:
        page2 = client2.get("/pages/instruments").text
    assert "sitl-bridge-area" not in page2  # 显式直通：不注入
    assert "rl-policy-area" not in page2
    assert "rff-pipeline-area" not in page2


@needs_fastapi
def test_console_api_scenario_dir_uncreatable_console_error(tmp_path):
    """scenario_dir 不可创建（父为文件）→ConsoleError 指明路径（不静默 400 路由）。"""
    blocker = tmp_path / "afile"
    blocker.write_text("not a dir", encoding="utf-8")
    with pytest.raises(ConsoleError) as ei:
        serve_console(
            {
                "scenario_dir": str(blocker / "scenarios"),
                "report_root": str(tmp_path / "runs"),
                "port": 8123,
                "dry_run": True,
            }
        )
    assert "scenario_dir" in str(ei.value)


@pytest.mark.skipif(not _HAS_TESTCLIENT, reason="环境缺 fastapi/httpx——TestClient 不可用")
def test_console_api_real_launch_invokes_uvicorn_run(tmp_path, monkeypatch):
    """⑥ 真拉起：假 uvicorn.run 被调一次（app+host+port），返回 launched True。"""
    fake_uvicorn = types.ModuleType("uvicorn")
    fake_uvicorn.run = MagicMock()
    monkeypatch.setitem(sys.modules, "uvicorn", fake_uvicorn)
    cfg = _base_config(tmp_path)
    cfg["port"] = _free_port()
    result = serve_console(cfg)
    assert result["launched"] is True
    assert result["port"] == cfg["port"]
    fake_uvicorn.run.assert_called_once()
    args, kwargs = fake_uvicorn.run.call_args
    assert args[0] is not None  # 位置参数即 ASGI app
    assert kwargs["host"] == "127.0.0.1"
    assert kwargs["port"] == cfg["port"]


@pytest.mark.skipif(not _HAS_TESTCLIENT, reason="环境缺 fastapi/httpx——TestClient 不可用")
def test_console_api_missing_uvicorn_console_error_pip_hint(tmp_path, monkeypatch):
    """⑦ uvicorn 缺库（sys.modules 注入 None）→ConsoleError 且消息含 pip 提示。"""
    monkeypatch.setitem(sys.modules, "uvicorn", None)
    cfg = _base_config(tmp_path)
    cfg["port"] = _free_port()
    with pytest.raises(ConsoleError) as ei:
        serve_console(cfg)
    assert "pip" in str(ei.value)


# ---- 端口占用 ----


@pytest.mark.skipif(not _HAS_TESTCLIENT, reason="环境缺 fastapi/httpx——TestClient 不可用")
def test_console_api_port_in_use_raises_console_error(tmp_path):
    """⑧ 端口被占→ConsoleError（消息含端口号）；检查先于 uvicorn import。"""
    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    cfg = _base_config(tmp_path)
    cfg["port"] = blocker.getsockname()[1]
    try:
        with pytest.raises(ConsoleError) as ei:
            serve_console(cfg)
        assert str(cfg["port"]) in str(ei.value)
        assert "已被占用" in str(ei.value)  # R114：活动监听仍按占用拒绝
    finally:
        blocker.close()


def test_console_api_port_probe_three_states():
    """R114 三态直测：free=(False,'free')；活动监听=(True,'occupied')。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        free_port = probe.getsockname()[1]
    assert _port_in_use("127.0.0.1", free_port) == (False, "free")

    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    try:
        assert _port_in_use("127.0.0.1", blocker.getsockname()[1]) == (True, "occupied")
    finally:
        blocker.close()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="TIME_WAIT 语义按 Linux 验证")
@needs_fastapi
def test_console_api_time_wait_gives_wait_hint_not_occupied(tmp_path):
    """R114：真实 socket 释放后立即重试——TIME_WAIT 不误报占用，给「等待数秒/
    换端口」提示；活动监听路径仍拒绝（上一用例）。"""
    port, sockets = _time_wait_port()
    try:
        occupied, state = _port_in_use("127.0.0.1", port)
        assert occupied is False and state == "time_wait"
        cfg = _base_config(tmp_path)
        cfg["port"] = port
        with pytest.raises(ConsoleError) as ei:
            serve_console(cfg)
        msg = str(ei.value)
        assert "TIME_WAIT" in msg and "等待数秒" in msg
        assert "已被占用" not in msg  # 区分于活动占用文案
    finally:
        for sock in sockets:
            sock.close()


# ---- B64 改进轮 R119：端口四态（真实 socket 逐一构造）+ 半开全路径提示 ----


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="TIME_WAIT 语义按 Linux 验证")
def test_console_api_port_probe_four_states_real_socket():
    """R119 四态直测（真实 socket 逐一构造）：free=(False,'free')、真 TIME_WAIT=
    (False,'time_wait')（等待提示语义保留）、半开带复用=(True,'occupied')（R119
    修点：不再误归 time_wait）、活动监听=(True,'occupied')。"""
    # ① free（bind(0) 后即释放的空闲端口）
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        free_port = probe.getsockname()[1]
    assert _port_in_use("127.0.0.1", free_port) == (False, "free")

    # ② 真 TIME_WAIT（服务端先关=主动关闭方，内核残留 06）
    port, sockets = _time_wait_port()
    try:
        assert _port_in_use("127.0.0.1", port) == (False, "time_wait")
    finally:
        for sock in sockets:
            sock.close()

    # ③ 半开带复用（bind 未 listen+SO_REUSEADDR）——R119：归占用不归 time_wait
    half_port, occupier = _half_open_reuse_port()
    try:
        assert _port_in_use("127.0.0.1", half_port) == (True, "occupied")
    finally:
        occupier.close()

    # ④ 活动监听
    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    try:
        assert _port_in_use("127.0.0.1", blocker.getsockname()[1]) == (True, "occupied")
    finally:
        blocker.close()


@needs_fastapi
def test_console_api_half_open_reuse_port_occupied_hint_not_wait(tmp_path):
    """R119 全路径（serve_console 真实起服路径，非 dry_run）：半开带复用端口给
    「已被占用/换端口」提示，不得给「等待数秒」——等待不释放 bind 未 listen 的
    占用，是无效等待（本用例即变异自证：改回旧口径归 time_wait 即红）。"""
    port, occupier = _half_open_reuse_port()
    try:
        cfg = _base_config(tmp_path)
        cfg["port"] = port
        with pytest.raises(ConsoleError) as ei:
            serve_console(cfg)
        msg = str(ei.value)
        assert "已被占用" in msg and str(port) in msg
        assert "等待数秒" not in msg and "TIME_WAIT" not in msg
    finally:
        occupier.close()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="TIME_WAIT 语义按 Linux 验证")
def test_console_api_kernel_table_unreadable_falls_back_occupied(monkeypatch):
    """R119 保守口径（错误面）：内核残留表不可读（非 Linux/受限容器）→ 按占用
    处理——reuse 探可绑的端口一律 (True,'occupied')，任何环境都不给无效等待；
    真 TIME_WAIT 在该环境按占用提示换端口（可执行，弱于等待但不误导）。"""
    monkeypatch.setattr(
        "src.serve_console.serve_console._PROC_NET_TCP_FILES",
        ("/proc/net/b64-nonexistent",),
    )
    port, sockets = _time_wait_port()
    try:
        assert _port_in_use("127.0.0.1", port) == (True, "occupied")
    finally:
        for sock in sockets:
            sock.close()


# ---- B64 修订轮 F-1：混态（真 TW 残留+半开占用并存）复探细分（D-2 反例） ----


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="TIME_WAIT 语义按 Linux 验证")
def test_console_api_port_mixed_time_wait_and_half_open_occupied():
    """F-1 混态直测（D-2 反例）：真 TW 残留表项 + 半开占用并存——残留表全 06
    与纯 TW 同形命中，但占用方永不释放：_port_status 两层复探（bind 复探+
    sock_diag 枚举半开 TCP_CLOSE 态）细分须判 (True,'occupied')。既有四态用例
    保证纯 TW 仍归 time_wait（变异自证：去掉 _port_time_wait_verdict 复探即红）。"""
    port, sockets = _mixed_time_wait_half_open_port()
    try:
        assert _port_in_use("127.0.0.1", port) == (True, "occupied")
    finally:
        for sock in sockets:
            sock.close()


@needs_fastapi
def test_console_api_mixed_time_wait_occupied_hint_not_wait(tmp_path):
    """F-1 全路径（serve_console 真实起服路径，非 dry_run）：混态端口给「已被
    占用/换端口」提示，不得含「等待数秒」——TW 残留表项不使半开占用获免。"""
    port, sockets = _mixed_time_wait_half_open_port()
    try:
        cfg = _base_config(tmp_path)
        cfg["port"] = port
        with pytest.raises(ConsoleError) as ei:
            serve_console(cfg)
        msg = str(ei.value)
        assert "已被占用" in msg and str(port) in msg
        assert "等待数秒" not in msg and "TIME_WAIT" not in msg
    finally:
        for sock in sockets:
            sock.close()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="TIME_WAIT 语义按 Linux 验证")
def test_console_api_sock_diag_unavailable_falls_back_occupied(monkeypatch):
    """F-1 错误面：sock_diag 复探不可用（netlink 受限/不可读→None）→ 无法证伪
    混态 → 按占用保守处理——真 TW 在该环境归 (True,'occupied') 提示换端口，
    任何环境都不给无效等待（与 R119「探测异常按占用」同口径）。"""
    monkeypatch.setattr(
        "src.serve_console.serve_console._port_socket_states",
        lambda port: None,
    )
    port, sockets = _time_wait_port()
    try:
        assert _port_in_use("127.0.0.1", port) == (True, "occupied")
    finally:
        for sock in sockets:
            sock.close()


@needs_fastapi
def test_console_index_pages_exclude_illegal_scenario_names(tmp_path):
    """R120 装配期卡片口径：点号 stem 不进 index 页两处装配内嵌（render_console_pages
    运行页卡片 JSON + serve_console._index_cards 编辑器区初值——两者同经
    build_scenario_cards 过滤），合法场景照常出卡：页面与 API 列表同口径。"""
    sdir = tmp_path / "scenarios"
    sdir.mkdir(exist_ok=True)
    (sdir / "a.b.yaml").write_text(
        "# desc: 非法名\nstyle: tone\npower_dbm: -20\n", encoding="utf-8"
    )
    (sdir / "ok.yaml").write_text(
        "# desc: 合法名\nstyle: tone\npower_dbm: -20\n", encoding="utf-8"
    )
    cfg = _base_config(tmp_path)
    cfg["dry_run"] = True
    result = serve_console(cfg)
    assert result["launched"] is False
    with TestClient(result["app"]) as client:
        page = client.get("/pages/index")
    assert page.status_code == 200
    assert '"name": "ok"' in page.text  # 合法卡在（两处装配同格式 json.dumps）
    assert '"name": "a.b"' not in page.text  # 非法名两处装配均不出卡


@needs_fastapi
def test_console_api_dry_run_skips_port_check(tmp_path):
    """⑨ 端口被占但 dry_run=True→不检端口，正常返回装配结果。"""
    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    cfg = _base_config(tmp_path)
    cfg["port"] = blocker.getsockname()[1]
    cfg["dry_run"] = True
    try:
        result = serve_console(cfg)
        assert result["launched"] is False
        assert result["port"] == cfg["port"]
    finally:
        blocker.close()


# ---- config 形状 ----


@pytest.mark.parametrize("bad", [None, "8000", 8000, [("port", 1)], set()])
def test_console_api_config_not_dict_valueerror(bad):
    """⑩ config 非 dict→ValueError。"""
    with pytest.raises(ValueError, match="config"):
        serve_console(bad)


def _drop_scenario_dir(cfg):
    del cfg["scenario_dir"]


def _bad_scenario_dir(cfg):
    cfg["scenario_dir"] = 123


def _bad_report_root(cfg):
    cfg["report_root"] = ""


def _port_str(cfg):
    cfg["port"] = "8123"


def _port_bool(cfg):
    cfg["port"] = True


def _port_zero(cfg):
    cfg["port"] = 0


def _port_overflow(cfg):
    cfg["port"] = 70000


def _dry_run_str(cfg):
    cfg["dry_run"] = "yes"


def _runner_not_callable(cfg):
    cfg["runner"] = "not-callable"


def _stop_flag_list(cfg):
    cfg["stop_flag"] = ["flag"]


def _static_pages_list(cfg):
    cfg["static_pages"] = [("index.html", "x")]


@pytest.mark.parametrize(
    "mutate",
    [
        _drop_scenario_dir,
        _bad_scenario_dir,
        _bad_report_root,
        _port_str,
        _port_bool,
        _port_zero,
        _port_overflow,
        _dry_run_str,
        _runner_not_callable,
        _stop_flag_list,
        _static_pages_list,
    ],
)
def test_console_api_bad_config_fields_valueerror(tmp_path, mutate):
    """⑪ 各键形状错（缺路径/类型不符/端口越界/runner 不可调用…）→ValueError 指错键。"""
    cfg = _base_config(tmp_path)
    mutate(cfg)
    with pytest.raises(ValueError):
        serve_console(cfg)


# ---- stop 复位（B19 对抗中#2：新 run 不吃旧停机信号） ----


@needs_fastapi
def test_console_api_new_run_resets_stale_stop_flag(tmp_path):
    """⑫ /api/stop 置旗后新 POST /api/run→启动即复位共享停旗（flag=False），
    下一轮运行不再吃到上一轮的停机信号（runner 启动时刻快照为证）。"""
    seen: dict = {}

    def runner(scenario):
        seen["flag_at_start"] = cfg["stop_flag"]["flag"]
        return {"ok": True}

    cfg = _base_config(tmp_path)
    cfg["runner"] = runner
    cfg["dry_run"] = True
    result = serve_console(cfg)
    with TestClient(result["app"]) as client:
        stop_resp = client.post("/api/stop")  # 上一轮遗留停机信号
        assert stop_resp.json()["stopped"] is True  # R59 后另携 'emergency_stop' 键
        assert cfg["stop_flag"]["flag"] is True
        run_resp = client.post("/api/run", json={"scenario": {"style": "tone"}})
    assert run_resp.status_code == 202
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and "flag_at_start" not in seen:
        time.sleep(0.01)  # 等 runner 启动快照（线程调度时差容忍）
    assert seen["flag_at_start"] is False  # 新 run 启动时旗标已复位


# ---- 网页「开始」真跑测试（阻断①：缺省 runner=真实运行器） ----


#: 端到端场景文件（gb42590 快路径：dwell 0/judge 2/baseline 10，sim 事件缺省
#: jsr=-20 不触发判据 → completed）——与 run_demo 场景文件路线同形状。
_GB_FAST_YAML = """\
style: tone
fs: 1.0e6
freq_hz: 2.4e9
power_dbm: -10
duration_s: 0.005
backend: sim
scenario_type: gb42590
judge_min_samples: 2
dwell_s: 0.0
baseline_samples: 10
record: false
bands:
  - [2400.0, 2483.5]
shielded_box: true
dut_scope: self_built
"""


@needs_fastapi
def test_console_api_start_button_real_run_end_to_end(tmp_path):
    """阻断① 端到端回归：网页「开始」真跑测试——

    TestClient 起服（dry_run）→ scenario_dir 放场景文件 → POST /api/run 薄载荷
    {name, power_dbm} → 轮询 /api/runs/{id} 至 done → result 为真实运行结果
    （status completed/exit_code 0），report_root 下 run 目录+report.md 真实生成
    （文件存在断言）。修复前缺省 runner 为 noop 占位——「开始」从不跑测试。
    """
    from pathlib import Path

    cfg = _base_config(tmp_path)
    (tmp_path / "scenarios" / "gb_fast.yaml").write_text(_GB_FAST_YAML, encoding="utf-8")
    cfg["dry_run"] = True
    result = serve_console(cfg)
    with TestClient(result["app"]) as client:
        resp = client.post(
            "/api/run", json={"scenario": {"name": "gb_fast", "power_dbm": -20}}
        )
        assert resp.status_code == 202
        run_id = resp.json()["run_id"]
        entry = None
        deadline = time.monotonic() + 60  # sim 快路径秒级，60s 足够宽
        while time.monotonic() < deadline:
            got = client.get(f"/api/runs/{run_id}")
            assert got.status_code == 200
            entry = got.json()
            if entry["status"] != "running":
                break
            time.sleep(0.2)
        assert entry is not None and entry["status"] == "done"  # runner 真实返回
    res = entry["result"]  # /api/runs/{id} 的 result 即真实运行结果
    assert res["status"] == "completed"
    assert res["exit_code"] == 0
    report = Path(res["report_path"])
    assert report.name == "report.md" and report.is_file()  # 报告真实生成
    run_dir = Path(res["run_dir"])
    assert run_dir.is_dir()
    assert str(run_dir).startswith(str(tmp_path / "reports"))  # report_root 落位


@needs_fastapi
def test_console_api_explicit_runner_not_overridden(tmp_path):
    """阻断① 补充：config['runner'] 显式注入→原对象直通（真实运行器不越权覆盖）。"""
    cfg = _base_config(tmp_path)
    cfg["runner"] = lambda scenario: {"echo": scenario}
    cfg["dry_run"] = True
    result = serve_console(cfg)
    assert result["app"].state.deps["runner"] is cfg["runner"]  # 同一对象身份


# ---- B24 C1：缺省 runner 急停接线（stop 容器贯通 + run_ctx 注册） ----


@needs_fastapi
def test_console_api_default_runner_threads_shared_stop_into_run_scenario(
    tmp_path, monkeypatch
):
    """B24 C1 接线回归：缺省 runner 把共享停容器（config['stop_flag'] 原对象）
    经 run_scenario(stop=…) 贯通管线协作停——猴补 run_scenario 捕获 kwargs 证
    同一性；run_ctx 注册进 deps 并直通 app.state.run_ctx（含 backend 通道）。"""
    import src.serve_console.serve_console as svs

    seen: dict = {}

    def fake_run_scenario(scenario, **kwargs):
        seen["stop"] = kwargs.get("stop")
        return {"status": "completed", "exit_code": 0, "run_dir": None,
                "report_path": None, "failure_levels": 0, "summary": "stub"}

    monkeypatch.setattr(svs, "run_scenario", fake_run_scenario)
    cfg = _base_config(tmp_path)  # 先建目录再落场景文件
    cfg["dry_run"] = True
    (tmp_path / "scenarios" / "gb_stub.yaml").write_text(_GB_FAST_YAML, encoding="utf-8")
    result = serve_console(cfg)
    with TestClient(result["app"]) as client:
        resp = client.post("/api/run", json={"scenario": {"name": "gb_stub"}})
        assert resp.status_code == 202
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and "stop" not in seen:
            time.sleep(0.02)
    assert seen["stop"] is cfg["stop_flag"]  # 共享停容器原对象贯通（/api/stop 同一 dict）
    # run_ctx 注册：deps 与 app.state.run_ctx 同一对象（backend 通道容器）
    assert result["app"].state.deps["run_ctx"] is result["app"].state.run_ctx


# ---- R109④：薄载荷合并保留（未触碰功率不覆盖）+ atten_db 并入 ----


@needs_fastapi
def test_console_api_thin_payload_r109_atten_db_merges_power_preserved(
    tmp_path, monkeypatch
):
    """R109④ 服务端半边：薄载荷 {name, atten_db}（功率滑杆未触碰——前端不带
    power_dbm 键）经缺省 runner 合并后——运行副本保留场景文件 power_dbm=-15、
    注入 atten_db=30（_MERGEABLE_KEYS 随 _KNOWN_KEYS 同源放行）；带 power_dbm
    的薄载荷照旧覆盖（拖功率态的服务端对拍）。猴补 run_scenario 捕获合并副本
    （B24 C1 用例同款手法），不真跑。"""
    import src.serve_console.serve_console as svs

    (tmp_path / "scenarios").mkdir(parents=True, exist_ok=True)
    (tmp_path / "scenarios" / "demo.yaml").write_text(
        _GB_FAST_YAML.replace("power_dbm: -10", "power_dbm: -15"),
        encoding="utf-8",
    )
    seen: list[dict] = []

    def fake_run_scenario(scenario, **kwargs):
        seen.append(scenario)
        return {"status": "completed", "exit_code": 0, "run_dir": None}

    monkeypatch.setattr(svs, "run_scenario", fake_run_scenario)
    runner = svs._make_default_runner(
        str(tmp_path / "scenarios"), str(tmp_path / "reports"), {}, {"flag": False}
    )

    # ① 未触碰功率：{'name','atten_db'} → 合并副本保留场景 -15、并入 atten_db=30
    runner({"name": "demo", "atten_db": 30})
    merged = seen[-1]
    assert merged["power_dbm"] == -15  # 场景文件功率保留（不覆盖）
    assert merged["atten_db"] == 30  # R109 顶层键经合并白名单并入
    assert merged["style"] == "tone"  # 全口径装载同源

    # ② 拖功率：{'name','atten_db','power_dbm'} → power_dbm 覆盖场景值
    runner({"name": "demo", "atten_db": 0, "power_dbm": -5})
    assert seen[-1]["power_dbm"] == -5
    assert seen[-1]["atten_db"] == 0
