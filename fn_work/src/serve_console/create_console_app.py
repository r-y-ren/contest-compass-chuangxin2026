"""ASGI 应用纯工厂（路由/WS hub/异常处理）——重写规约与签名意图详见 fn_docs/responsibility.md。

可测试性设计（不绑端口，依赖全注入）：
- deps 五键必查（runner/stop_flag/scenario_dir/report_root/static_pages）——缺键/类型
  不符→AppError（ValueError 子类，携 field 指错字段）；ledger_path 为可选附加键
  （缺省取仓内默认清单路径）；hub 为可选附加键（R58：serve_console 预建共享
  /ws hub 容器传入则原对象优先，缺省就地新建）。
- FastAPI 延迟 import：缺库→AppError 带 pip 提示——本模块在无 fastapi 环境仍可
  import（AppError/依赖校验路径可独立测试）。
- 路由内一切参数/配置错误统一抛 AppError→400 JSON {'detail': {'field', 'error'}}
  （字段级指错口径，R47）；runner 后台线程异常只记入运行表，绝不炸服务。
- R59 快速通道（急停硬接线，申报）：POST /api/stop 委托 harden_emergency_stop
  （先 trigger_emergency_stop 停发射+事件留痕，再置共享 stop_flag——安全顺序
  不可倒置）；急停运行上下文 deps 可选 'run_ctx' 注入（backend/run_token 等，
  console 拿不到 backend 时缺省 None），app.state.run_ctx 承接（急停结果落
  run_ctx['emergency_stop']）。B24 C1 补全（急停真停）：停止路由把共享停容器
  deps['stop_flag'].get('backend')（run_scenario 后端打开后写回）同步进 run_ctx
  ——trigger 直停真后端；harden 后经 hub 广播 emergency_stopped 帧（叶子红标）。

注意：本模块**不可**使用 `from __future__ import annotations`——FastAPI 以字符串形式
对路由签名做注解解析时只查模块全局名，而 Request/WebSocket 等是工厂内延迟 import
的局部名；注解一旦变字符串，参数会被误判为 query 参数（POST 422/WS 1008 关闭）。
路由签名注解须在 def 时求值为真实类（工厂局部作用域内即可解析）。
"""
import asyncio
import json
import os
import re
import tempfile
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

from src.guard_scenario_update.guard_scenario_update import guard_scenario_update
from src.harden_emergency_stop.harden_emergency_stop import harden_emergency_stop
from src.load_scenario.load_scenario import load_scenario
from src.load_scenario.validate_scenario_schema import ScenarioError
from src.localize_console_assets.mount_console_extensions import mount_console_extensions
from src.read_scenario.read_scenario import read_scenario
from src.render_console_pages.build_scenario_cards import build_scenario_cards

if TYPE_CHECKING:  # 仅类型标注用——运行时延迟 import（缺库不炸模块装载）
    from fastapi import FastAPI

__all__ = ["AppError", "create_console_app", "DEFAULT_LEDGER_PATH", "FASTAPI_PIP_HINT"]

#: 必需依赖键（缺一即 AppError，消息点名缺失键）。
_REQUIRED_DEPS = ("runner", "stop_flag", "scenario_dir", "report_root", "static_pages")

#: 缺库安装提示（AppError 消息原文含 'pip'，测试据此断言）。
FASTAPI_PIP_HINT = "pip install fastapi（见 requirements.txt）"

#: 清单完成度默认读数路径：锚定仓库根（本文件 fn_work/src/serve_console/
#: create_console_app.py 的 parents[3] 即仓库根）——与 run_demo.DEFAULT_LEDGER_PATH/
#: update_ledger.locate_ledger_row.DEFAULT_LEDGER_PATH 同式，从 fn_work、仓库根
#: 或任意其他 cwd 起服都指向同一份清单（修复前 'docs/…' 为 cwd 相对路径，离开
#: 仓库根即 total=0 available=False 的空读数误导）。实际部署由上层以
#: deps['ledger_path'] 显式注入。
DEFAULT_LEDGER_PATH = str(
    Path(__file__).resolve().parents[3] / "docs" / "全功能实现清单-技术支持版.md"
)

# 清单条目行（A–L 域，含 ▶ 进行中前缀变体）——与 locate_ledger_row 同口径的行判定；
# done 判定同源 B17 中#5：行内含 ✅ 或 'wired' 字样即完成。
_LEDGER_ROW_RE = re.compile(r"^\|\s*(?:▶\s*)?[A-L]\d{1,2}\s*\|")

#: WS 广播历史环形上限（hub['history'] 不无界增长）。
_HUB_HISTORY_MAX = 200


class AppError(ValueError):
    """工厂装配/路由参数错误（ValueError 子类）。

    field 属性携带指错字段名（如 'scenario'/'body'/'scenario_dir'），路由内抛出
    时由统一异常处理器转 400 JSON；工厂阶段抛出即直接异常（缺键/缺库）。
    """

    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.field = field


def _now_iso() -> str:
    """UTC ISO 时间戳（与 stop_transmit_safely 同口径）。"""
    return datetime.now(timezone.utc).isoformat()


def _validate_deps(deps: dict) -> None:
    """依赖前置校验：非 dict、缺键、类型不符→AppError（消息点名问题键）。"""
    if not isinstance(deps, dict):
        raise AppError(
            f"deps 必须为 dict，实际收到 {type(deps).__name__}: {deps!r}", field="deps"
        )
    missing = [key for key in _REQUIRED_DEPS if key not in deps]
    if missing:
        raise AppError(
            f"deps 缺少必需键: {missing}（需要全部 {_REQUIRED_DEPS}）",
            field=missing[0],
        )
    if not callable(deps["runner"]):
        raise AppError(
            f"deps['runner'] 必须可调用（scenario dict→result dict），实际 {deps['runner']!r}",
            field="runner",
        )
    if not isinstance(deps["stop_flag"], dict):
        raise AppError(
            f"deps['stop_flag'] 必须为共享 dict（{{'flag': False}}），实际 "
            f"{type(deps['stop_flag']).__name__}",
            field="stop_flag",
        )
    for key in ("scenario_dir", "report_root"):
        if not isinstance(deps[key], str) or not deps[key]:
            raise AppError(
                f"deps[{key!r}] 必须为非空 str 路径，实际 {deps[key]!r}", field=key
            )
    if deps["static_pages"] is not None and not isinstance(deps["static_pages"], dict):
        raise AppError(
            f"deps['static_pages'] 须为 dict|None，实际 {type(deps['static_pages']).__name__}",
            field="static_pages",
        )
    # R58 快速通道（极小改造，申报）：可选 'hub'——serve_console 预建的共享 hub
    # 容器（缺省 runner 的实时流桥要在 app 创建前拿到 hub 引用）；非 dict 拒。
    if "hub" in deps and not isinstance(deps["hub"], dict):
        raise AppError(
            f"deps['hub'] 须为 dict（操控台 /ws hub 共享容器），实际 "
            f"{type(deps['hub']).__name__}",
            field="hub",
        )
    # R59 快速通道（急停硬接线，申报）：可选 'run_ctx'——急停运行上下文
    # （harden_emergency_stop→trigger_emergency_stop 消费：backend/run_token
    # 等；console 上下文拿不到 backend 时缺省 None）；非 dict 拒。
    if "run_ctx" in deps and not isinstance(deps["run_ctx"], dict):
        raise AppError(
            f"deps['run_ctx'] 须为 dict（急停运行上下文），实际 "
            f"{type(deps['run_ctx']).__name__}",
            field="run_ctx",
        )


def _count_ledger(path: str) -> dict:
    """读清单 Markdown 数完成度：条目行总数与 ✅/wired 行数（缺文件→零值+False 标志）。"""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            lines = fh.readlines()
    except OSError:
        return {"done": 0, "total": 0, "available": False, "path": path}
    total = done = 0
    for line in lines:
        if _LEDGER_ROW_RE.match(line):
            total += 1
            if "✅" in line or "wired" in line.lower():
                done += 1
    return {"done": done, "total": total, "available": True, "path": path}


#: 场景名 stem 禁含字符（路径分隔/点号[穿越与双后缀]/#?[URL 片段与查询分界符——
#: 落卡链接与控制台路由按 URL 寻址，含这两字符「看得见点不动」，B64 修订轮收窄]/
#: NUL）——落盘统一 <name>.yaml。
_FORBIDDEN_NAME_CHARS = ("/", "\\", ".", "#", "?", "\x00")

#: 场景文件后缀（与 GET /api/scenarios 的 *.yaml|*.yml 扫描口径一致；
#: 读取/覆写按此优先级解析既有文件，POST 新建固定落 .yaml）。
_SCENARIO_SUFFIX = ".yaml"
_SCENARIO_SUFFIXES = (".yaml", ".yml")


def _resolve_scenario_path(scenario_dir: str, name: str) -> str | None:
    """按 .yaml→.yml 优先级解析既有场景文件；双后缀并存取 .yaml（确定性）。"""
    for suffix in _SCENARIO_SUFFIXES:
        path = os.path.join(scenario_dir, name + suffix)
        if os.path.isfile(path):
            return path
    return None


def _read_scenario_text(path: str) -> str:
    """读取既有场景全文（newline='' 保原文换行）——供 PUT 守卫比较新旧。

    不可读→AppError(field='scenario_dir')；非 UTF-8→AppError(field='content')
    （损坏旧文件如实报错，绝不当作「无丢失」放行）。
    """
    try:
        with open(path, "r", encoding="utf-8", newline="") as fh:
            return fh.read()
    except UnicodeDecodeError as exc:
        raise AppError(
            f"旧场景不是合法 UTF-8（损坏文件，无法比较）：{path}（{exc}）",
            field="content",
        ) from exc
    except OSError as exc:
        raise AppError(
            f"旧场景读取失败（scenario_dir 不可读）: {path}（{exc}）",
            field="scenario_dir",
        ) from exc


#: allow_drop 查询参数/JSON 体接受的显式真值与假值（其余值→400 指错，不猜）。
_ALLOW_DROP_TRUE = frozenset({"true", "1", "yes", "on"})
_ALLOW_DROP_FALSE = frozenset({"false", "0", "no", "off", ""})


def _allow_drop_from_query(value: str | None) -> bool:
    """解析 ?allow_drop= 查询参数：缺省 False；非法字面量→AppError(field='allow_drop')。"""
    if value is None:
        return False
    token = value.strip().lower()
    if token in _ALLOW_DROP_TRUE:
        return True
    if token in _ALLOW_DROP_FALSE:
        return False
    raise AppError(
        f"allow_drop 查询参数非法: {value!r}（只接受 true/false/1/0/yes/no/on/off）",
        field="allow_drop",
    )


def _allow_drop_from_body(body: dict) -> bool:
    """解析 JSON 体 allow_drop：缺省 False；非布尔（含 'true'/1）→AppError 指错。"""
    if "allow_drop" not in body:
        return False
    value = body["allow_drop"]
    if not isinstance(value, bool):
        raise AppError(
            f"allow_drop 必须为 JSON 布尔 true/false（显式放行才合法），实际: {value!r}",
            field="allow_drop",
        )
    return value


def _format_guard_rejection(verdict: dict) -> str:
    """守卫拒绝→400 detail.error 多行明细（丢失频段+丢失键逐项可读）。"""
    parts = []
    if verdict["dropped_bands"]:
        parts.append(
            f"丢失频段 {len(verdict['dropped_bands'])} 个: {verdict['dropped_bands']!r}"
        )
    if verdict["dropped_keys"]:
        parts.append(
            f"丢失顶层键 {len(verdict['dropped_keys'])} 个: {verdict['dropped_keys']!r}"
        )
    return (
        "场景更新被拒绝（新内容将丢失原有频段/字段）："
        + "；".join(parts)
        + "——如确属有意删减，请显式加 allow_drop=true 后重试"
    )


def _validate_scenario_name(name: object) -> str:
    """场景名消毒：非空 str、纯文件名 stem（无 / \\ . # ? NUL、无首尾空白、非 ./..）。

    合法→原样返回（落盘 scenario_dir/<name>.yaml）；非法→AppError(field='name')
    ——路径穿越（../evil、a/b）与非 stem 名（demo.yaml/demo.txt——避免
    <name>.yaml 双后缀与狸猫换后缀）一律拒 400。
    """
    if not isinstance(name, str) or not name.strip():
        raise AppError(
            f"场景名必须为非空 str（纯文件名 stem，落盘 <name>.yaml），实际: {name!r}",
            field="name",
        )
    if name != name.strip():
        raise AppError(f"场景名不得含首尾空白: {name!r}", field="name")
    if any(ch in name for ch in _FORBIDDEN_NAME_CHARS) or name in {".", ".."}:
        printable = "/".join(
            repr(ch) for ch in _FORBIDDEN_NAME_CHARS if ch != "\x00"
        )
        raise AppError(
            f"非法场景名 {name!r}（路径穿越或非纯 stem 名——仅允许不含 "
            f"{printable} 的文件名 stem，落盘为 <name>.yaml）",
            field="name",
        )
    return name


def _check_scenario_content(content: object) -> str:
    """场景写前校验：内容先落临时文件→load_scenario 全口径把关（schema+guard
    红线，不可跳）——失败即 AppError(field='content') 附原因，目标目录绝不落盘。"""
    if not isinstance(content, str) or not content.strip():
        raise AppError(
            f"场景内容必须为非空 str（YAML 文本），实际: {type(content).__name__}",
            field="content",
        )
    with tempfile.TemporaryDirectory(prefix="console-scenario-check-") as tmpdir:
        probe = os.path.join(tmpdir, "probe.yaml")
        try:
            with open(probe, "w", encoding="utf-8") as fh:
                fh.write(content)
            load_scenario(probe)  # 校验即弃——规范化产物不落盘
        except ScenarioError as exc:
            raise AppError(
                f"场景内容未过装载校验（schema/guard 红线）: {exc}", field="content"
            ) from exc
        except OSError as exc:
            raise AppError(
                f"校验临时文件不可写（内容校验无法进行）: {exc}", field="content"
            ) from exc
    return content


def _write_scenario(
    deps: dict, name: str, content: str, *, path: str | None = None
) -> str:
    """把已校验的场景文本写盘，返回落盘路径。

    path 缺省 scenario_dir/<name>.yaml（POST 新建口径）；PUT 传入既有路径以
    覆写原后缀（.yml 场景不回写成第二份 .yaml）。
    scenario_dir 缺失/不可写→AppError(field='scenario_dir')（与 GET 列表同口径）。
    """
    if path is None:
        path = os.path.join(deps["scenario_dir"], name + _SCENARIO_SUFFIX)
    try:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
    except OSError as exc:
        raise AppError(
            f"场景写盘失败（scenario_dir 不存在或不可写）: {exc}",
            field="scenario_dir",
        ) from exc
    return path


def create_console_app(deps: dict) -> "FastAPI":
    """ASGI 应用纯工厂：组装路由/WS hub/静态资源/异常处理为 FastAPI 实例。

    路由合约（R47）：
      - GET  /api/scenarios——扫 scenario_dir 下 *.yaml|*.yml→build_scenario_cards
        卡片数据（损坏场景以 error 卡占位，不炸请求）；目录缺失→400 field='scenario_dir'；
        R120 名口径：stem 过不了场景名消毒的文件（点号 `a.b.yaml` 等）**不出卡**
        ——与 GET/PUT/DELETE 的 name 消毒同源（过滤在 build_scenario_cards 单点，
        装配期卡片同口径，见该函数），消除「列表看得见、端点点不动」；
      - GET  /api/scenarios/{name}——读取单场景原文（R103）：JSON
        {'name','content'}，content 与落盘字节逐字一致（不解析/不重排，UTF-8；
        .yaml 优先、.yml 次之）；不存在→404，读取/解码失败→500 含原因，name
        非法→400（选型：JSON 与既有 CRUD/前端 errorLinesFromBody 同口径，最简消费）；
      - POST /api/scenarios——保存场景：body {'name', 'content'}→写
        scenario_dir/<name>.yaml；name 非法（路径穿越/空/非纯 stem 名）→400
        field='name'；content 写前经 load_scenario 全口径校验（schema+guard 红线，
        临时文件承载）——失败 400 field='content' 附原因，目录不落盘；成功 201；
      - PUT  /api/scenarios/{name}——覆写既有场景（R103 双防线）：name 消毒+内容
        红线把关同 POST；再从磁盘读旧文经 guard_scenario_update 比较——新内容
        丢频段/丢表单不表达的顶层键→400 field='content' 且 error 列出丢失明细，
        除非显式 allow_drop（?allow_drop=true 或 body {'allow_drop': true}，
        缺省/非法值不放行）；正常编辑保留原后缀（.yml 覆写 .yml）；旧文缺失→404
        （PUT 不再 upsert，新建走 POST）；旧文损坏/不可解析→400 如实报错；
      - DELETE /api/scenarios/{name}——删除既有场景（.yaml 优先、.yml 次之；
        不存在→404；name 非法→400 同 POST 口径）；
      - POST /api/run——JSON body {'scenario': dict}→后台线程调 runner，202 {'run_id'}；
        启动即复位 stop_flag（flag 置 False+清遗留 'backend' 旧句柄——新 run 不吃
        旧停机信号、不误停旧后端，B24 观察① B31 随批）；body 非 JSON 对象→400
        field='body'，scenario 缺失/非 dict→400 field='scenario'；
      - GET  /api/runs——report_root 子目录名列表（新建在前）；根缺失→400
        field='report_root'；
      - GET  /api/runs/{run_id}——运行状态查询（app.state.runs：running/failed/
        done+result/error 摘要；未知 run_id→404）；
      - POST /api/stop——委托 harden_emergency_stop（R59 快速通道）：先
        trigger_emergency_stop（内部先 stop_transmit_safely 停发射并记录急停
        事件）再置 deps['stop_flag']['flag']=True（安全顺序不可倒置，停发射
        失败仍保证旗置位并在结果报错）；响应向后兼容——保留 'stopped' 键
        （编排旗已置 True），新增 'emergency_stop' 硬停结果键
        （harden_emergency_stop 返回值原样：停发射状态/事件序/来源）；
      - GET  /api/ledger——清单完成度 done/total 简数（deps 可选 'ledger_path'，
        缺省 DEFAULT_LEDGER_PATH；文件缺失→零值+available False）；
      - GET  /api/openapi.json——OpenAPI schema（R116）：app.openapi() 同源输出
        200 可解析 JSON（openapi 版本+components.schemas+paths；FastAPI 默认
        /openapi.json 随路由注解修复一并 200）；schema 生成不可用→该端点如实
        5xx 且不牵连其他端点（错误面不反杀）；
      - WS   /ws——实时流 hub：app.state.hub（sockets/history/broadcast dict），
        连接即入册回 connected 帧，收到消息向全体广播（简易实时流回路）；
      - GET  /pages/{name}——static_pages 资产托管（str→HTML，dict→JSON；缺→404；
        无后缀名回退 name+'.html'：/pages/index → index.html，对齐
        render_console_pages 产物键）。

    Raises:
        AppError: deps 非 dict/缺必需键/类型不符；fastapi 缺库（消息含 pip 提示）。
    """
    _validate_deps(deps)

    # 延迟 import：无 fastapi 环境本工厂给 AppError+pip 提示（模块装载不受影响）。
    try:
        from fastapi import FastAPI, HTTPException, Request, WebSocket
        from fastapi.responses import HTMLResponse, JSONResponse
    except ImportError as exc:  # pragma: no cover - 由 test_fastapi_missing_* 覆盖
        raise AppError(f"FastAPI 运行库缺失——{FASTAPI_PIP_HINT}") from exc

    app = FastAPI(title="rf-console", docs_url=None, redoc_url=None)

    # ---- 工厂级状态（测试探针口）：hub dict / 运行表 / 原始 deps ----
    # R58 快速通道（极小改造，申报）：deps 携 'hub'（serve_console 预建共享
    # 容器）则原对象优先（缺省 runner 的实时流桥与路由共用同一 hub），
    # 否则就地新建；两路都保证 sockets/history/broadcast 三件套齐备。
    hub: dict = deps["hub"] if isinstance(deps.get("hub"), dict) else {}
    hub.setdefault("sockets", set())
    hub.setdefault("history", deque(maxlen=_HUB_HISTORY_MAX))

    async def _broadcast(message: dict) -> int:
        """向全部在线 WS 发 JSON；失效连接剔除，返回成功发送数。"""
        sent = 0
        for sock in list(hub["sockets"]):
            try:
                await sock.send_json(message)
                sent += 1
            except Exception:  # noqa: BLE001 - 掉线剔除属于正常路径
                hub["sockets"].discard(sock)
        hub["history"].append(message)
        return sent

    hub["broadcast"] = _broadcast

    app.state.deps = deps
    app.state.hub = hub
    app.state.runs: dict = {}

    # ---- R59 快速通道（急停硬接线）：急停运行上下文 ----
    # console 侧通常拿不到发射后端句柄（backend 缺省 None——
    # harden_emergency_stop→trigger_emergency_stop→stop_transmit_safely 幂等
    # 口径兜底 no_backend）；deps 可选 'run_ctx' 显式注入（backend/run_token
    # 等）则原对象直通（急停结果落 run_ctx['emergency_stop'] 供 deps 注入方
    # 观察）；'runs' 挂操控台活跃运行信息容器（观测用，已携则不越权覆盖）。
    run_ctx: dict = deps["run_ctx"] if isinstance(deps.get("run_ctx"), dict) else {}
    run_ctx.setdefault("runs", app.state.runs)
    app.state.run_ctx = run_ctx

    # ---- 统一 400：路由内 AppError→JSON 字段级指错 ----
    @app.exception_handler(AppError)
    async def _apperror_to_400(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content={"detail": {"field": exc.field, "error": str(exc)}},
        )

    @app.get("/api/scenarios")
    async def list_scenarios() -> dict:
        sdir = deps["scenario_dir"]
        if not os.path.isdir(sdir):
            raise AppError(f"scenario_dir 不存在或非目录: {sdir}", field="scenario_dir")
        try:
            names = os.listdir(sdir)
        except OSError as exc:
            raise AppError(f"scenario_dir 不可读: {sdir}（{exc}）", field="scenario_dir")
        files = sorted(
            os.path.join(sdir, n) for n in names if n.endswith((".yaml", ".yml"))
        )
        cards = build_scenario_cards(files)
        return {"cards": cards, "count": len(cards)}

    @app.get("/api/scenarios/{name}")
    async def get_scenario(name: str) -> dict:
        # R103：场景编辑器「选中即载入原文」的读取端点——返回原文而非卡片摘要；
        # content 与落盘字节逐字一致（read_scenario 不解析/不重排）。
        name = _validate_scenario_name(name)
        try:
            return read_scenario(deps["scenario_dir"], name)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except UnicodeDecodeError as exc:
            raise HTTPException(
                status_code=500,
                detail=f"场景读取失败（非 UTF-8 损坏文件）: {name}（{exc}）",
            ) from exc
        except ValueError as exc:
            raise AppError(str(exc), field="name") from exc
        except OSError as exc:
            raise HTTPException(
                status_code=500, detail=f"场景读取失败: {name}（{exc}）"
            ) from exc

    @app.post("/api/scenarios", status_code=201)
    async def save_scenario(request: Request) -> JSONResponse:
        try:
            body = await request.json()
        except Exception as exc:  # JSONDecodeError/空 body 等→统一 400 field='body'
            raise AppError(
                f"请求体须为 JSON 对象 {{'name', 'content'}}: {type(exc).__name__}: {exc}",
                field="body",
            ) from exc
        if not isinstance(body, dict):
            raise AppError(
                f"请求体须为 JSON 对象，实际 {type(body).__name__}: {body!r}", field="body"
            )
        name = _validate_scenario_name(body.get("name"))
        content = _check_scenario_content(body.get("content"))
        # R103 门禁 I2：POST 是新建路径——同名已存在时拒绝（409），
        # 否则可绕过 PUT 守卫静默覆盖既有场景的未表达字段。
        if _resolve_scenario_path(deps["scenario_dir"], name) is not None:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"场景已存在: {name}（新建请换名；覆盖既有场景请走编辑/PUT 守卫）"
                ),
            )
        path = _write_scenario(deps, name, content)
        return JSONResponse(
            status_code=201, content={"saved": True, "name": name, "path": path}
        )

    @app.put("/api/scenarios/{name}")
    async def overwrite_scenario(
        name: str, request: Request, allow_drop: str | None = None
    ) -> dict:
        # R103 服务端双防线：内容红线（load_scenario）+ 更新守卫（丢频段/丢键）。
        name = _validate_scenario_name(name)  # 与 POST 同口径消毒（URL 侧穿越也拒）
        try:
            body = await request.json()
        except Exception as exc:
            raise AppError(
                f"请求体须为 JSON 对象 {{'content'}}: {type(exc).__name__}: {exc}",
                field="body",
            ) from exc
        if not isinstance(body, dict):
            raise AppError(
                f"请求体须为 JSON 对象，实际 {type(body).__name__}: {body!r}", field="body"
            )
        content = _check_scenario_content(body.get("content"))
        # allow_drop 仅显式真值放行：query 与 body 任一显式 true 即放行（缺省 False；
        # 非法字面量/非布尔 400 指错，绝不按 Python 真值宽松猜测）。
        # 两路都解析校验（短路会让 query=true 掩盖 body 非法值——门禁 M5）。
        query_allow_drop = _allow_drop_from_query(allow_drop)
        body_allow_drop = _allow_drop_from_body(body)
        allow_drop_flag = query_allow_drop or body_allow_drop

        old_path = _resolve_scenario_path(deps["scenario_dir"], name)
        if old_path is None:
            raise HTTPException(
                status_code=404,
                detail=f"场景不存在: {name}（PUT 只覆写既有场景；新建请用 POST）",
            )
        old_text = _read_scenario_text(old_path)
        try:
            verdict = guard_scenario_update(old_text, content, allow_drop=allow_drop_flag)
        except ValueError as exc:
            raise AppError(
                f"场景更新守卫无法比较（旧文损坏或新内容形状错误）: {exc}",
                field="content",
            ) from exc
        if not verdict["ok"]:
            raise AppError(_format_guard_rejection(verdict), field="content")
        # 覆写原后缀（.yml 场景不回写成第二份 .yaml）；无锁边界见 R103 实施注记。
        path = _write_scenario(deps, name, content, path=old_path)
        return {"saved": True, "name": name, "path": path}

    @app.delete("/api/scenarios/{name}")
    async def delete_scenario(name: str) -> dict:
        name = _validate_scenario_name(name)
        path = _resolve_scenario_path(deps["scenario_dir"], name)
        if path is None:
            raise HTTPException(status_code=404, detail=f"场景不存在: {name}")
        try:
            # R103 门禁 M2：双后缀并存时一并删除（否则删后同名仍可读/仍占卡）。
            for suffix in _SCENARIO_SUFFIXES:
                candidate = os.path.join(deps["scenario_dir"], name + suffix)
                if os.path.isfile(candidate):
                    os.remove(candidate)
        except OSError as exc:
            raise AppError(
                f"场景删除失败（scenario_dir 不可写）: {exc}", field="scenario_dir"
            ) from exc
        return {"deleted": True, "name": name}

    @app.post("/api/run")
    async def start_run(request: Request) -> JSONResponse:
        try:
            body = await request.json()
        except Exception as exc:  # JSONDecodeError/空 body 等→统一 400 field='body'
            raise AppError(
                f"请求体须为 JSON 对象 {{'scenario': dict}}: {type(exc).__name__}: {exc}",
                field="body",
            ) from exc
        if not isinstance(body, dict):
            raise AppError(
                f"请求体须为 JSON 对象，实际 {type(body).__name__}: {body!r}", field="body"
            )
        scenario = body.get("scenario")
        if scenario is None:
            raise AppError("缺少必填字段 'scenario'（场景 dict）", field="scenario")
        if not isinstance(scenario, dict):
            raise AppError(
                f"scenario 必须为 dict，实际 {type(scenario).__name__}: {scenario!r}",
                field="scenario",
            )
        run_id = uuid.uuid4().hex[:8]
        # 启动即复位共享停机旗标——上一轮 /api/stop 的遗留信号不牵连本次运行
        # （新 run 不吃旧停机信号；对在途旧 run 的共享旗影响属共享旗设计固有口径）。
        deps["stop_flag"]["flag"] = False
        # B24 观察①（B31 随批顺修，2026-10-14）：同步清上一轮写回的 'backend'
        # 旧后端句柄——防新 run 启动窗口内 /api/stop 拿到已关闭后端误停
        # （run_scenario 后端打开后会重新写回；窗口期内急停走 no_backend 幂等
        # 口径，结果仍正确——本清理由"理论竞态窗"收敛为"句柄生命周期对齐"）。
        deps["stop_flag"].pop("backend", None)
        app.state.runs[run_id] = {
            "run_id": run_id,
            "status": "running",
            "started_at": _now_iso(),
            "scenario": scenario,
        }

        def _run_in_background() -> None:
            # runner 一切异常（含 BaseException 族）只落运行表——服务绝不因单次运行炸掉。
            try:
                result = deps["runner"](scenario)
                app.state.runs[run_id]["status"] = "done"
                app.state.runs[run_id]["result"] = (
                    result if isinstance(result, dict) else {"result": result}
                )
            except BaseException as exc:  # noqa: BLE001 - 后台线程隔离边界
                app.state.runs[run_id]["status"] = "failed"
                app.state.runs[run_id]["error"] = f"{type(exc).__name__}: {exc}"

        threading.Thread(
            target=_run_in_background, daemon=True, name=f"console-run-{run_id}"
        ).start()
        return JSONResponse(status_code=202, content={"run_id": run_id})

    @app.post("/api/stop")
    async def stop_run() -> dict:
        # R59 快速通道（急停硬接线，申报）：从「仅置 stop_flag」升级为委托
        # harden_emergency_stop——先 trigger_emergency_stop（内部先
        # stop_transmit_safely 停发射并记录急停事件）再置共享 stop_flag（安全
        # 顺序不可倒置；停发射失败仍保证旗置位并在结果报错，绝不 500）。
        # 响应向后兼容：保留既有 'stopped' 键（编排旗已置 True），新增
        # 'emergency_stop' 硬停结果键（停发射状态/事件序/来源——页面按钮
        # 状态与广播帧消费；真停 vs no_backend 如实呈现，不虚报「发射已停」）。
        #
        # B24 C1（急停真停接线，申报）：
        # ① 后端句柄贯通——serve_console 缺省 runner 的共享停容器
        #   （deps['stop_flag']）在 run_scenario 后端打开后写回 'backend' 键
        #   （stop 容器形状登记见 run_demo.run_scenario docstring）：此处同步
        #   进急停上下文 run_ctx，trigger_emergency_stop 即直停真后端（此前
        #   console 侧恒拿不到句柄→no_backend 空转）；显式 runner 未写回时
        #   维持缺省（no_backend 幂等口径）。
        # ② 旗真终止编排——stop_flag 即缺省 runner 传入 run_scenario(stop=…)
        #   的同一容器：置位后管线在功率档间/阶段边界协作检查并走「先停发射
        #   再退出」中止路径（status='stopped'），不再是仅置旗空转。
        # ③ harden 完成后经 hub 广播 emergency_stopped 帧（形状对齐
        #   push_realtime_kpi 既有控制帧族：type/origin/status/stopped_at+
        #   sent_ms 发送戳）——叶子三路图区已会渲染急停红标，此处补发送方；
        #   广播失败不影响急停响应（安全动作已完成，帧尽力而为）。
        shared_stop = deps["stop_flag"]
        if isinstance(shared_stop, dict) and shared_stop.get("backend") is not None:
            run_ctx["backend"] = shared_stop["backend"]
        result = harden_emergency_stop(
            source="console", run_ctx=run_ctx, stop_flag=deps["stop_flag"]
        )
        frame = {
            "type": "emergency_stopped",
            "origin": result.get("source"),
            "status": result.get("status"),
            "stopped_at": result.get("stopped_at"),
            "sent_ms": int(time.time() * 1000),
        }
        try:
            await hub["broadcast"](frame)
        except Exception:  # noqa: BLE001 - 广播尽力而为：绝不反杀急停响应
            pass
        return {"stopped": result.get("stop_flag_set") is True, "emergency_stop": result}

    @app.get("/api/runs")
    async def list_runs(
        limit: str = "20", offset: str = "0", q: str | None = None
    ) -> dict:
        """运行清单（R146·域三十四 2026-11-07 分页搜索）：缺省每页 20、最新在前。

        - limit/offset 以 str 接收自转（越界/类型错统一 AppError 400 field
          指名——避免 FastAPI 原生 422 与项目 400 口径分裂）：limit∈[1,200]、
          offset≥0、q=run_id 子串匹配（目录名原样大小写敏感）；
        - 响应五键：runs=本页 / count=本页条数 / total=过滤后总数 /
          offset=回显——count 语义变更注记（旧=全量总数，total 承载之；
          旧全量行为废除，仓内三消费方随 R147/R148 改造，limit=200 大批量
          逃生口）。
        """
        root = deps["report_root"]
        if not os.path.isdir(root):
            raise AppError(f"report_root 不存在或非目录: {root}", field="report_root")
        try:
            _limit = int(limit)
        except ValueError:
            raise AppError(f"limit 须为 [1,200] 整数，收到: {limit!r}", field="limit")
        if not 1 <= _limit <= 200:
            raise AppError(f"limit 须为 [1,200] 整数，收到: {limit!r}", field="limit")
        try:
            _offset = int(offset)
        except ValueError:
            raise AppError(f"offset 须为非负整数，收到: {offset!r}", field="offset")
        if _offset < 0:
            raise AppError(f"offset 须为非负整数，收到: {offset!r}", field="offset")
        try:
            entries = os.listdir(root)
        except OSError as exc:
            raise AppError(f"report_root 不可读: {root}（{exc}）", field="report_root")
        names = sorted(
            (n for n in entries if os.path.isdir(os.path.join(root, n))), reverse=True
        )
        if q:
            names = [n for n in names if q in n]
        page = names[_offset : _offset + _limit]
        return {
            "runs": page,
            "count": len(page),
            "total": len(names),
            "offset": _offset,
        }

    @app.get("/api/runs/{run_id}")
    async def get_run(run_id: str) -> dict:
        # 运行状态可查（app.state.runs 运行表）：running/failed/done+result/error
        # 摘要；POST /api/run 的 202 只给 run_id，客户端凭此端点轮询终态。
        entry = app.state.runs.get(run_id)
        if entry is None:
            raise HTTPException(status_code=404, detail=f"运行不存在: {run_id}")
        return dict(entry)

    @app.get("/api/ledger")
    async def ledger_progress() -> dict:
        return _count_ledger(deps.get("ledger_path", DEFAULT_LEDGER_PATH))

    @app.websocket("/ws")
    async def ws_endpoint(websocket: WebSocket) -> None:
        await websocket.accept()
        hub["sockets"].add(websocket)
        # R58 快速通道：首连捕获服务事件循环——实时流桥线程经
        # run_coroutine_threadsafe 入环推送（跨线程 send_json 的正确驱动环）。
        hub["loop"] = asyncio.get_running_loop()
        try:
            await websocket.send_json({"type": "connected", "ts": _now_iso()})
            while True:
                raw = await websocket.receive_text()
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    msg = {"type": "text", "data": raw}
                if not isinstance(msg, dict):
                    msg = {"type": "text", "data": raw}
                await _broadcast(msg)
        except Exception:  # noqa: BLE001 - 断开/坏帧均为连接生命周期常态
            pass
        finally:
            hub["sockets"].discard(websocket)

    # ---- R116：OpenAPI schema 端点（API 面口径 /api/openapi.json） ----
    # FastAPI 自带的默认 /openapi.json 随路由注解修复（mount_console_extensions
    # 三处 _JSONResponse 字符串注解→真类，ForwardRef 序列化炸已除）一并恢复 200；
    # R116 验收口径在 /api 命名空间同源暴露一份（app.openapi() 同一 schema，
    # include_in_schema=False 不自指入图）。schema 生成不可用时异常原样上抛→
    # 该端点如实 5xx，其他端点不受牵连（不反杀，R116 错误面）。
    @app.get("/api/openapi.json", include_in_schema=False)
    async def openapi_schema() -> JSONResponse:
        return JSONResponse(app.openapi())

    @app.get("/", include_in_schema=False)
    async def _root_redirect():
        # 用户直访根路径 → 落到操控台首页（真实用户第一个动作就是开 http://host:port/）
        from fastapi.responses import RedirectResponse
        return RedirectResponse(url="/pages/index", status_code=307)

    @app.get("/pages/{name}")
    async def static_page(name: str):  # noqa: ANN201 - HTML/JSON 双响应形态
        pages = deps["static_pages"]
        asset = pages.get(name) if pages else None
        if asset is None and not name.endswith(".html"):
            # 无后缀名回退 name+'.html'（/pages/index → index.html）——对齐
            # render_console_pages 产物键（pages 恒带 .html 后缀），README
            # 方式三的 /pages/index 直达无需用户知道后缀细节。
            asset = pages.get(name + ".html") if pages else None
        if asset is None:
            raise HTTPException(status_code=404, detail=f"页面资产不存在: {name}")
        if isinstance(asset, str):
            return HTMLResponse(asset)
        return JSONResponse(asset)

    # ---- 演进端点集中挂载（R56 快速通道②：唯一一处接线）----
    # R57–R74 各批次服务端点一律经 mount_console_extensions 按序注册，本工厂
    # 不再逐端点改动（vendor 资产路由等扩展路由自此有了单点挂载口）。
    mount_console_extensions(app, deps)

    return app
