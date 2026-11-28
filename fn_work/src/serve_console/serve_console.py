"""Web 服务入口：create_console_app 装配+uvicorn 拉起——重写规约与签名意图详见 fn_docs/responsibility.md。

可测试性设计（测试不真起服务）：
- config 形状错→ValueError（装配前拦截，消息指错键）；deps 由 config 组装——
  runner 缺省构造**真实运行器**（_make_default_runner：薄载荷名解析→场景文件
  全口径装载→薄字段覆盖合并→run_scenario 真跑测试，「开始」即真跑；R58 快速
  通道：缺省 runner 同时挂实时流桥——运行期三路帧经 push_realtime_kpi 推共享
  hub，延迟统计并入运行结果 'realtime' 键）、stop_flag 共享 dict（config 提供
  则原对象直通，供 /api/stop 与急停路径共享；B24 C1：缺省 runner 把它经
  run_scenario(stop=…) 贯通管线协作停，后端句柄写回其 'backend' 键）、
  run_ctx 急停运行上下文（B24 C1：deps['run_ctx']→app.state.run_ctx——停止
  路由把 stop_flag['backend'] 同步进去供 trigger_emergency_stop 直停真后端）、
  scenario_dir/report_root/static_pages 直传 create_console_app（deps 另携
  'hub' 共享 /ws hub 容器——create_console_app 原对象优先，极小改造已申报；
  显式 runner 不挂桥也不接停容器贯通）；
- 开箱即用（README 方式三）：scenario_dir 缺失→os.makedirs(exist_ok=True) 按
  config 路径建空目录（相对 cwd），/api/scenarios 即空卡而非 400；
- static_pages 未传（None）→ 七页产出（R56 断网全可用口径）：localize_console_assets
  缺省产出七区骨架（vendor 不向 scenario_dir 落死副本——/assets/vendor 路由恒
  服务仓内源文件，落盘无人消费即 157KB 白写；assets_dir 传仓内 vendor 自身位置，
  samefile 守卫短路跳过复制），运行页 index 的真实内容由 render_console_pages(
  scenario_dir, {}) 产出后经 replace_cdn_with_vendor 切本地 vendor（CDN script→
  /assets/vendor/vue.global.prod.js）覆盖注入 deps——用户无需预渲染即可 GET
  /pages/<七页 slug>，全站零 CDN；运行页另在 </body> 前注入 R57 场景编辑器
  区块（edit_scenario_ui 产出，装配期场景卡片为下拉/卡片视图初值）与 R58
  三路实时图区（stream_realtime_console 装配助手产出——KPI/频谱瀑布/事件
  时间线，消费 /ws 三路帧）；reports 页同式注入 R60 报告查看区
  （serve_run_artifacts 产出——?run=<id> 驱动 fetch /api/runs/{id}/report
  渲染上屏+plots 图列表+files 下载链接+溯源结论徽标）；reports 页另注入 R61
  运行列表区（run-list 挂载点——GET /api/runs/summaries 元数据表格：时间/
  场景/样式/后端/状态/失效电平列+「查看报告」钻取链接+对比勾选框）与 R62
  跨轮对比区（comparison 挂载点——勾选运行集 POST /api/runs/compare 出对比
  表+薄弱环节结论，与 R60 报告查看区共页协作）；data 页注入 R63 录音库页区
  （dataset-library 区块——dataset-grid/filters 挂载点：GET /api/dataset
  SigMF 真值对卡片+样式/日期过滤+索引未建提示与重建按钮，卡片「回放此条」
  →POST /api/run/replay 一键回放（R64），轮询运行终态上屏）；ai 页注入
  R65/R66/R67 AI 三页区（train/eval/infer-panel 挂载点：训练任务发起+轮询+
  模型列表、分组 CV 评测矩阵+泄漏警告、主动推理样式+真值对照——零外链原生
  fetch，端点经 mount_console_extensions R65-R67 块注册）；instruments 页注入
  R68/R69 仪表两页区（emc-flows EMC 三流程表单区+instrument-panels 五台 sim
  仪表面板与 visa-status VISA 槽位状态——零外链原生 fetch，端点经
  mount_console_extensions R68/R69 块注册）与 R70 标定页区（calibration-status
  区块——标定四件只读看板+合成数据演示一键走，GET /api/calibration——端点经
  mount_console_extensions R70 块注册）与 R72-R74 二期演示三页区（sitl-bridge
  SITL 桥 dry_run 映射预览区+rl-policy sim 冒烟区+rff-pipeline 管道 smoke 区
  ——POST /api/demo/sitl|rl|rff 同步演示，端点经 mount_console_extensions
  R72-R74 块注册）；ledger 页注入 R71 台账审计页区
  （ledger-audit 区块——audit-report/ledger-detail 挂载点：GET /api/ledger/audit
  done/total 明细+锚点失效清单+注释率，只读无写清单入口——端点经
  mount_console_extensions R71 块注册）；overview 页注入 R104 总览四块
  （run-overview 区块——后端链路/时钟/清单完成度/近期运行，分别消费
  GET /api/status/backend、/api/status/clock、/api/ledger、/api/runs/summaries；
  无设备/无记录如实 unavailable，时钟标最近运行/实时口径——端点经
  mount_console_extensions R104 块注册）；
- config['dry_run']=True→不拉起不检端口，返回 {'app', 'launched': False, 'port',
  'host'}（测试经 TestClient 直接打 create 路由）；
- 真拉起序：先探端口占用→ConsoleError（dry_run 下不检）；再延迟 import uvicorn
  （缺库→ConsoleError 含 pip 提示）；uvicorn.run(app, host, port) 阻塞式服务，
  返回 {'launched': True, 'port', 'host'}。
- create_console_app 的装配错误（deps 缺键/fastapi 缺库）以 AppError 原样上抛
  （ValueError 子类，fastapi 缺库消息自带 pip 提示，不在此重复包装）。
"""
import json
import os
import socket
import struct
import threading

from src.browse_dataset_library.dataset_area import build_dataset_area
from src.build_link_quality_area.build_link_quality_area import build_link_quality_area
from src.build_overview_area.build_overview_area import build_overview_area
from src.demo_calibration_walkthrough.run_calibration_walkthrough import (
    clear_calibration_sandbox,
)
from src.demo_calibration_walkthrough.walkthrough_area import (
    build_calibration_walkthrough_area,
)
from src.demo_emc_flows.emc_area import build_emc_area
from src.demo_instrument_panels.panels_area import build_instrument_panels_area
from src.demo_rff_pipeline.rff_area import build_rff_pipeline_area
from src.demo_rl_policy.rl_area import build_rl_policy_area
from src.demo_sitl_bridge.sitl_area import build_sitl_bridge_area
from src.edit_scenario_ui.edit_scenario_ui import edit_scenario_ui
from src.infer_style_entry.infer_area import build_infer_area
from src.launch_classifier_training.train_area import build_train_area
from src.list_run_summaries.run_list_area import build_run_list_area
from src.load_scenario.load_scenario import ScenarioError, load_scenario
from src.load_scenario.load_scenario import _ENVELOPE_KEYS as _SCENARIO_ENVELOPE_KEYS
from src.load_scenario.validate_scenario_schema import _KNOWN_KEYS as _SCENARIO_KNOWN_KEYS
from src.localize_console_assets.localize_console_assets import (
    localize_console_assets,
    replace_cdn_with_vendor,
)
from src.localize_console_assets.mount_console_extensions import VENDOR_VUE_PATH
from src.render_console_pages.build_scenario_cards import build_scenario_cards
from src.render_console_pages.render_console_pages import render_console_pages
from src.run_demo.run_demo import run_scenario
from src.serve_run_artifacts.report_view_area import build_report_view_area
from src.stream_realtime_console.stream_realtime_console import (
    build_realtime_charts,
    stream_realtime_console,
)
from src.view_calibration_status.calibration_area import build_calibration_status_area
from src.view_cv_evaluation.eval_area import build_eval_area
from src.view_failure_comparison.comparison_area import build_comparison_area
from src.view_ledger_audit.audit_area import build_ledger_audit_area

from .create_console_app import AppError, create_console_app

__all__ = [
    "AppError",
    "ConsoleError",
    "DEFAULT_HOST",
    "DEFAULT_PORT",
    "UVICORN_PIP_HINT",
    "serve_console",
]

#: 缺省监听端口/地址（可用 config['port']/config['host'] 覆盖）。
DEFAULT_PORT = 8000
DEFAULT_HOST = "127.0.0.1"

#: uvicorn 缺库安装提示（ConsoleError 消息原文含 'pip'，测试据此断言）。
UVICORN_PIP_HINT = "pip install 'uvicorn[standard]'（见 requirements.txt）"

#: 薄载荷可覆盖合并的键域：validate_scenario_schema 在册键（场景字段+执行信封）
#: ∪ load_scenario 信封键（bands/shielded_box/dut_scope/declarations）——
#: 'name'（名解析专用）与 UI 专用键（schema 不在册的展示键）不并入，
#: 否则合并产物过不了 run_scenario 的未知键校验。
#: （R109 后 'atten_db' 已入册 _KNOWN_KEYS 并同源进入本白名单——65 键。）
_MERGEABLE_KEYS = frozenset(_SCENARIO_KNOWN_KEYS) | frozenset(_SCENARIO_ENVELOPE_KEYS)


def _index_cards(scenario_dir: str) -> list:
    """index 页编辑器区块的装配期卡片数据（与 render_console_pages 的内嵌口径
    一致：*.yaml|*.yml 排序→build_scenario_cards；目录不可读→[] 空卡不报错）。"""
    try:
        names = os.listdir(scenario_dir)
    except OSError:
        return []
    files = sorted(
        os.path.join(scenario_dir, n) for n in names if n.endswith((".yaml", ".yml"))
    )
    return build_scenario_cards(files)


class ConsoleError(RuntimeError):
    """服务拉起失败：端口被占用 / uvicorn 运行库缺失。"""


def _snapshot_run_dirs(report_root: str) -> "list[str]":
    """report_root 下既有运行目录名清单（不可读→[]——实时流桥发现基线素材）。"""
    try:
        names = os.listdir(report_root)
    except OSError:
        return []
    return [n for n in names if os.path.isdir(os.path.join(report_root, n))]


def _make_default_runner(scenario_dir: str, report_root: str, hub: dict, stop_flag: dict):
    """构造缺省真实 runner（config['runner'] 未注入时）：网页「开始」真跑测试。

    载荷两形态（POST /api/run 的 scenario dict）：
    - 全载荷（含非空 'style'）→ 原样交 run_scenario（未知键如实报校验失败）；
    - 薄载荷（缺 'style'）→ 须携 'name'：读 scenario_dir/<name>.yaml 经
      load_scenario 全口径装载（schema+红线+规范化，与 CLI 文件路线同纪律），
      薄字段（power_dbm/atten_db/judge_per_threshold 等在册键）作覆盖合并——
      'name' 与 schema 不在册的 UI 键不并入（R109：atten_db 已入册 _KNOWN_KEYS
      随 _MERGEABLE_KEYS 同源放行——运行页衰减滑杆提交体经此并入；R109④：功率
      滑杆未触碰时前端不带 power_dbm 键，合并后运行副本保留场景文件 power_dbm）。
    落位 run_scenario(out_root=report_root)：运行目录与 report.md 真实生成，
    /api/runs/{id} 的 result 即真实运行结果；台账不动（ledger=False，操控台
    不写清单——CLI --no-ledger 语义缺省化）。

    R58 快速通道（改造点，申报）：hub 挂实时流桥——run_scenario 为无头管线，
    不内嵌推帧钩子；runner 发起运行的同时启动 stream_realtime_console 尾随
    report_root 下新运行目录（发现基线在运行前快照，规避竞态），其 kpi.csv/
    monitor.csv/events.jsonl 三路增量转帧（叶子 render_triple_stream_charts
    帧协议）经 push_realtime_kpi 推入 hub（操控台 /ws）；运行收尾（stop 信号
    或 result.json 出现）桥退出，端到端延迟统计（行落盘→广播发送戳 P50/P95，
    measure_refresh_latency 口径）并入运行结果 'realtime' 键——
    app.state.runs 条目即「写入运行结果 JSON」的操控台侧落点。runner 的
    装载/合并语义不变；桥线程异常隔离（统计缺省不并入，绝不反杀运行）。

    B24 C1（急停真停接线，申报）：stop_flag 由 serve_console 传入（共享停容器
    ——/api/run 启动复位、/api/stop 置位的同一 dict）：① 经 run_scenario(stop=…)
    贯通管线协作检查（功率档间/阶段边界），后端打开后管线把句柄写回
    stop_flag['backend']，停止路由（create_console_app）同步进 deps['run_ctx']
    供 trigger_emergency_stop 直停真后端；② 桥停旗同用 stop_flag——/api/stop
    即刻冻结帧流（不再等运行收尾）；③ 运行收尾的 finally 置
    stop_flag['flag']=True（桥冲刷退出语义不变——共享旗由下一次 /api/run
    启动复位）。
    """

    def _runner(scenario: dict) -> dict:
        if not isinstance(scenario, dict):
            raise ValueError(
                f"scenario 必须为 dict（全载荷或薄载荷 {{'name', …}}），实际 "
                f"{type(scenario).__name__}: {scenario!r}"
            )
        merged = {k: v for k, v in scenario.items() if k != "name"}
        style = merged.get("style")
        thin_name: "str | None" = None  # 走查环 F5：薄载荷源场景名（收尾落 result.json）
        if not (isinstance(style, str) and style.strip()):
            # 薄载荷：name→场景文件全口径装载，薄字段（在册键）覆盖合并。
            name = scenario.get("name")
            if not isinstance(name, str) or not name.strip():
                raise ValueError(
                    "薄载荷缺 'style' 时须携 'name'（场景名→"
                    f"{scenario_dir}/<name>.yaml 全口径装载），实际: {scenario!r}"
                )
            thin_name = name.strip()
            try:
                base = load_scenario(
                    os.path.join(scenario_dir, thin_name + ".yaml")
                )
            except ScenarioError as exc:
                raise ValueError(
                    f"场景文件装载失败（{thin_name}.yaml）: {exc}"
                ) from exc
            base.update(
                {k: v for k, v in merged.items() if k in _MERGEABLE_KEYS}
            )
            merged = base
        # R58：实时流桥——尾随线程与运行线程并行，收尾 stop→join 后并入统计。
        # B24 C1：桥停旗=共享停容器 stop_flag（/api/stop 即刻冻结帧流）。
        run_ctx_local = {
            "report_root": report_root,
            "baseline_runs": set(_snapshot_run_dirs(report_root)),
            "result": {},
            "stop": stop_flag,
        }
        bridge_stats: dict = {}

        def _run_bridge() -> None:
            try:
                bridge_stats["realtime"] = stream_realtime_console(run_ctx_local, hub)
            except Exception:  # noqa: BLE001 - 桥绝不反杀运行（统计缺省不并入）
                bridge_stats["realtime"] = None

        bridge = threading.Thread(
            target=_run_bridge, daemon=True, name="console-realtime-bridge"
        )
        bridge.start()
        try:
            result = run_scenario(merged, out_root=report_root, stop=stop_flag)
        finally:
            stop_flag["flag"] = True  # 运行收尾：桥最终冲刷后退出
            bridge.join(timeout=10)
        if thin_name is not None and isinstance(result, dict):
            # 走查环 F5：薄载荷源场景名就近落 result.json 的 'scenario_name' 键
            # （场景副本不含 name——运行列表场景列此前后退'未知'）；补写尽力而
            # 为绝不反杀运行（排版对齐 finalize：indent=2、ensure_ascii=False）。
            run_dir = result.get("run_dir")
            if isinstance(run_dir, str) and run_dir.strip():
                try:
                    path = os.path.join(run_dir, "result.json")
                    with open(path, encoding="utf-8") as handle:
                        payload = json.load(handle)
                    if isinstance(payload, dict):
                        payload["scenario_name"] = thin_name
                        with open(path, "w", encoding="utf-8") as handle:
                            json.dump(payload, handle, ensure_ascii=False, indent=2)
                except Exception:  # noqa: BLE001 - 补名尽力而为：不反杀已成功的运行
                    pass
        realtime = bridge_stats.get("realtime")
        if isinstance(result, dict) and isinstance(realtime, dict):
            result["realtime"] = realtime  # 延迟统计入运行结果 JSON（操控台侧）
        return result

    return _runner


def _validate_config(config: dict) -> "tuple[int, str, bool]":
    """config 形状校验：非 dict/路径端口类型不符→ValueError；返回 (port, host, dry_run)。"""
    if not isinstance(config, dict):
        raise ValueError(
            f"config 必须为 dict（端口/运行根目录/runner 等），实际 "
            f"{type(config).__name__}: {config!r}"
        )
    for key in ("scenario_dir", "report_root"):
        value = config.get(key)
        if not isinstance(value, str) or not value:
            raise ValueError(f"config[{key!r}] 必须为非空 str 路径，实际 {value!r}")
    host = config.get("host", DEFAULT_HOST)
    if not isinstance(host, str) or not host:
        raise ValueError(f"config['host'] 必须为非空 str，实际 {host!r}")
    port = config.get("port", DEFAULT_PORT)
    if isinstance(port, bool) or not isinstance(port, int):
        raise ValueError(f"config['port'] 必须为 int（1-65535），实际 {port!r}")
    if not 0 < port < 65536:
        raise ValueError(f"config['port'] 超出合法范围 1-65535: {port}")
    dry_run = config.get("dry_run", False)
    if not isinstance(dry_run, bool):
        raise ValueError(f"config['dry_run'] 必须为 bool，实际 {dry_run!r}")
    if "runner" in config and not callable(config["runner"]):
        raise ValueError(
            f"config['runner'] 必须可调用（scenario dict→result dict），实际 "
            f"{config['runner']!r}"
        )
    if "stop_flag" in config and not isinstance(config["stop_flag"], dict):
        raise ValueError(
            f"config['stop_flag'] 必须为共享 dict（{{'flag': False}}），实际 "
            f"{type(config['stop_flag']).__name__}"
        )
    if config.get("static_pages") is not None and not isinstance(config["static_pages"], dict):
        raise ValueError(
            f"config['static_pages'] 须为 dict|None，实际 "
            f"{type(config['static_pages']).__name__}"
        )
    return port, host, dry_run


_PORT_FREE = "free"  # 可直接 bind（无监听也无残留连接）
_PORT_TIME_WAIT = "time_wait"  # 无活动监听且内核残留表为**纯** TIME_WAIT（SO_REUSEADDR 可绑）
_PORT_OCCUPIED = "occupied"  # 活动监听占用（SO_REUSEADDR 也绑不上）；或半开带复用占用（R119）

#: 内核残留表读取源（R119 细分判据专用；仅 reuse 探测成功、需细分二义时才读）。
_PROC_NET_TCP_FILES = ("/proc/net/tcp", "/proc/net/tcp6")

#: NETLINK_SOCK_DIAG 复探常量（F-1 混态细分：bind 未 listen 的半开占用不出
#: /proc/net/tcp，仅 sock_diag 全量枚举可见——见 _port_socket_states）。
_NETLINK_SOCK_DIAG = 4
_SOCK_DIAG_BY_FAMILY = 20
_NLM_F_REQUEST = 0x01
_NLM_F_DUMP = 0x300
_NLMSG_DONE = 3
_NLMSG_ERROR = 2
_TCP_STATE_TIME_WAIT = 6  # inet_diag 内核态枚举：TIME_WAIT；bind 未 listen=7（TCP_CLOSE）


def _probe_bind(host: str, port: int, *, reuse: bool) -> bool:
    """单次 bind 探测：True=成功（端口可绑定），False=被占。

    reuse=True 时置 SO_REUSEADDR——Linux 上它放宽 TIME_WAIT 复用，活动监听
    仍冲突；但「占用方 bind 未 listen 且自身带 SO_REUSEADDR」的半开占用同样
    允许复用绑定，与真 TIME_WAIT **同形**（R119 修点），故两探只分辨到
    「无活动监听」一级，二义细分交 _time_wait_residual（内核残留表）。
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        if reuse:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((host, port))
        except OSError:
            return False
    return True


def _time_wait_residual(port: int) -> bool:
    """该端口在 /proc/net/tcp(+6) 的本地条目是否**非空且全为 06（TIME_WAIT）**。

    R119 细分判据：两探（无 reuse 失败 + 有 reuse 成功）对两种情形同形——
    ①真 TIME_WAIT 残留（等待即释放→可提示等待）；②占用方 bind 未 listen
    且带 SO_REUSEADDR 的半开占用（等待并不释放→须提示换端口，不得给无效等待）。
    内核残留表可分其一：TIME_WAIT 连接有条目（状态 06），半开占用（TCP_CLOSE
    仅 bind 不 listen）不出表——故本地地址含该端口的条目**非空且全为 06 才
    命中**；无条目或混入其他态（LISTEN/ESTABLISHED/…）判 False（归
    occupied，保守）。
    F-1 修点（B64 修订轮）：命中≠定论——「真 TIME_WAIT 残留 + 半开占用并存」
    的**混态**下，半开占用不出表，残留表条目仍全为 06，本判据同形命中，但
    占用方永不释放、等待无效（D-2 反例）。故命中后必须续走
    _port_time_wait_verdict 复探细分，本函数只负责表检一义。
    /proc 不可读（非 Linux/受限容器）同样 False——按占用保守处理，与
    _port_in_use「探测异常按占用处理」同口径，任何环境都不给无效等待。
    """
    needle = f":{int(port):04X}"
    saw_time_wait = False
    for path in _PROC_NET_TCP_FILES:
        try:
            with open(path, encoding="utf-8") as handle:
                lines = handle.read().splitlines()
        except OSError:
            continue  # 该表不可读→跳过（saw_time_wait 维持保守口径）
        for line in lines[1:]:  # 首行为表头
            fields = line.split()
            if len(fields) < 4:
                continue
            local, state = fields[1], fields[3]
            if not local.endswith(needle):
                continue
            if state != "06":  # 非 TIME_WAIT 态（LISTEN/ESTABLISHED/…）→ 不可等待
                return False
            saw_time_wait = True
    return saw_time_wait


def _port_socket_states(port: int) -> list[int] | None:
    """NETLINK_SOCK_DIAG 枚举该端口本机 TCP 套接字的内核态列表（v4+v6 合并）。

    F-1 混态细分复探（D-2 反例修点）：/proc/net/tcp 只列 ehash 内的套接字
    （TW/监听/连接中），「bind 未 listen 的半开占用」不在 ehash、不出表——
    混态（真 TW 残留+半开占用并存）下残留表条目仍全为 06，与纯 TW 同形。
    实测（B64 修订轮）：内核 bind 逻辑对「TCP_CLOSE+SO_REUSEADDR 半开占用」
    与 TW 残留**完全同待遇**——reuse-bind、bind+listen、二次 bind 等全部
    探针对两态返回一致（混态同样可绑可听），bind 层无任何区分信号；唯一
    廉价可见信号是 sock_diag：它经 netlink 全量枚举，半开占用以 TCP_CLOSE
    （7，UNCONN）态现身，纯 TW 端口则只有 6（TIME_WAIT）。

    返回本地端口命中套接字的内核态 int 列表（如 [6]=纯 TW、[7,6]=混态）；
    netlink 不可用/读写失败返回 None——调用方按占用保守处理（无法证伪即不
    给等待提示，与「探测异常按占用」同口径）。复探直接收发 netlink 报文
    （无 sleep，带 1s 收超时护栏），微秒~毫秒级。
    """
    states: list[int] = []
    for family in (socket.AF_INET, socket.AF_INET6):
        # inet_diag_req_v2：family/protocol/ext/pad + 全态掩码 + sockid 通配
        req_v2 = struct.pack("BBBBI", family, socket.IPPROTO_TCP, 0, 0, 0xFFFFFFFF)
        req_v2 += struct.pack("!HH4I4II2I", *([0] * 13))  # sockid 全零=不过滤
        nlh = struct.pack(
            "IHHII",
            16 + len(req_v2),
            _SOCK_DIAG_BY_FAMILY,
            _NLM_F_REQUEST | _NLM_F_DUMP,
            1,
            0,
        )
        try:
            with socket.socket(
                socket.AF_NETLINK, socket.SOCK_RAW, _NETLINK_SOCK_DIAG
            ) as sock:
                sock.settimeout(1.0)  # 护栏超时（正常单次往返，毫秒级）
                sock.send(nlh + req_v2)
                done = False
                while not done:
                    data = sock.recv(65535)
                    offset = 0
                    while offset + 16 <= len(data):
                        length, msg_type, _flags, _seq, _pid = struct.unpack_from(
                            "IHHII", data, offset
                        )
                        if length < 16:
                            break
                        if msg_type in (_NLMSG_DONE, _NLMSG_ERROR):
                            if msg_type == _NLMSG_ERROR:
                                err = struct.unpack_from("i", data, offset + 16)[0]
                                if err:  # 内核报错→本族枚举失败（整体 None）
                                    raise OSError(-err, "NETLINK_SOCK_DIAG 报错")
                            done = True
                            break
                        payload = data[offset + 16 : offset + length]
                        if len(payload) >= 52:  # inet_diag_msg：state@1、sport@4(BE)
                            local_port = struct.unpack_from("!H", payload, 4)[0]
                            if local_port == port:
                                states.append(payload[1])
                        offset += (length + 3) // 4 * 4  # NLMSG_ALIGN
        except OSError:
            return None
    return states


def _port_time_wait_verdict(host: str, port: int) -> str:
    """残留表命中后的 time_wait/occupied 终判（F-1 两层复探，均亚秒廉价）。

    _time_wait_residual 命中只说明「表内条目全为 TW」，混态（真 TW 残留 +
    bind 未 listen 的 SO_REUSEADDR 半开占用并存，D-2 反例）与之同形，而半开
    占用永不释放、给「等待」提示即无效等待。两层复探：
    ① bind 复探——与 serve_console 自身起服 bind 完全同参（uvicorn 起服即
      SO_REUSEADDR + bind，见 uvicorn.config bind_socket）：失败
      EADDRINUSE=探测窗口内已转活动占用（TOCTOU 守卫）→ occupied；
    ② sock_diag 复探（_port_socket_states）——bind 层对混态/纯 TW 无区分
      （内核对 TCP_CLOSE+reuse 半开占用与 TW 残留同待遇，实测 reuse-bind/
      bind+listen 全同形），唯一信号是 sock_diag 可见半开占用的 TCP_CLOSE
      态：命中端口存在**非 TIME_WAIT 态**套接字（[7,6] 混态 / [7] 半开
      / [10] 监听…）→混态/占用→occupied；仅 [6]（纯 TW）→time_wait；
      枚举不可用（None）→无法证伪→occupied（保守，不给无效等待）。
    """
    if not _probe_bind(host, port, reuse=True):
        return _PORT_OCCUPIED  # 复探窗口内转活动占用（TOCTOU）
    states = _port_socket_states(port)
    if states is None or any(s != _TCP_STATE_TIME_WAIT for s in states):
        return _PORT_OCCUPIED
    return _PORT_TIME_WAIT


def _port_status(host: str, port: int) -> str:
    """端口三态：free / time_wait / occupied（R114 两探 + R119 内核细分 + F-1 混态复探）。

    先按上游缺省 bind（无 SO_REUSEADDR）——成功即 free；失败再按 SO_REUSEADDR
    探测——成功=无活动监听，但含两种同形情形：真 TIME_WAIT 残留（可等待）与
    「bind 未 listen+SO_REUSEADDR」半开占用（等待不释放，R119 修点）。两探对
    此二义无能为力，故续查内核残留表细分：表检命中（条目非空且全为 06）后
    **再经 _port_time_wait_verdict 两层复探终判**（F-1：混态——真 TW 残留与
    半开占用并存——表检同形命中但占用方永不释放，bind 复探+sock_diag 复探
    剔除后才归 time_wait 提示等待）；其余（含半开占用、表不可读、复探证伪）
    归 occupied（提示换端口）；再失败=活动占用。
    """
    if _probe_bind(host, port, reuse=False):
        return _PORT_FREE
    if _probe_bind(host, port, reuse=True):
        if _time_wait_residual(port):
            return _port_time_wait_verdict(host, port)
        return _PORT_OCCUPIED
    return _PORT_OCCUPIED


def _port_in_use(host: str, port: int) -> tuple[bool, str]:
    """探测 (host, port) 占用态：返回 (是否活动占用, 三态字符串)。

    TIME_WAIT（刚退出进程的残留连接）不属「仍被占用」——bool 为 False 且
    state='time_wait'，调用方据此给「等待数秒/换端口」提示；活动监听
    (True, 'occupied') 拒绝；'free' 可启动（R114）。R119：半开占用（bind 未
    listen+SO_REUSEADDR，旧口径误归 time_wait 提示无效等待）归 (True,
    'occupied')——等待不释放，按占用提示换端口；F-1：**混态**（真 TW 残留与
    半开占用并存——表检同形命中）同样归 (True, 'occupied')（_port_status 两层
    复探细分），不给无效等待；探测/残留表异常一律按占用保守处理。
    """
    state = _port_status(host, port)
    return state == _PORT_OCCUPIED, state


def serve_console(config: dict) -> dict:
    """Web 服务入口：组装 deps→create_console_app→按 dry_run 决定是否 uvicorn 拉起。

    Args:
        config: 服务配置 dict——必需 'scenario_dir'/'report_root'（非空 str 路径；
            scenario_dir 缺失即按该路径建空目录——相对 cwd 解析，空态页面/空卡
            列表开箱即用）；可选 'port'（int 1-65535，缺省 8000）、'host'（str，
            缺省 127.0.0.1）、'runner'（callable，缺省 _make_default_runner 构造
            真实运行器——薄载荷合并场景文件后 run_scenario 真跑）、'stop_flag'
            （共享 dict，缺省新建）、'static_pages'（dict|None，缺省 None=七页
            产出：localize_console_assets 骨架+render_console_pages 运行页经
            CDN→vendor 切换，全站零 CDN）、'dry_run'
            （bool，缺省 False）。

    Returns:
        dry_run: {'app': FastAPI 实例, 'launched': False, 'port', 'host'}；
        真拉起（uvicorn.run 返回后）: {'launched': True, 'port', 'host'}。

    Raises:
        ValueError: config 形状错（非 dict/键类型不符/端口越界）。
        ConsoleError: scenario_dir 创建失败 / 端口被占用（活动监听拒绝；TIME_WAIT
            给「等待数秒或换端口」提示）/ uvicorn 运行库缺失（消息含 pip 提示）。
        AppError: deps 装配失败或 fastapi 缺库（create_console_app 原样透传）。
    """
    port, host, dry_run = _validate_config(config)

    # ---- 开箱即用：scenario_dir 缺失即建空目录（相对 cwd；空态页面/空卡） ----
    scenario_dir = config["scenario_dir"]
    try:
        os.makedirs(scenario_dir, exist_ok=True)
    except OSError as exc:  # 路径不可达/无权限等：起服务也无从服务场景列表
        raise ConsoleError(
            f"scenario_dir 创建失败: {scenario_dir}（{exc}）——请检查路径与权限"
        ) from exc

    # ---- 开箱即用：static_pages 未传 → 七页产出（R56 断网全可用口径） ----
    # localize_console_assets 缺省产出七区骨架；assets_dir 指到仓内 vendor 自身
    # 所在位置（VENDOR_VUE_PATH 的上两级=localize 模块目录），落盘目标恰为仓内
    # vendor 源文件自身——samefile 守卫短路跳过复制，scenario_dir 零 vendor 落盘
    # （/assets/vendor 路由恒服务仓内文件，副本无人消费即白写；vendor 源缺失仍
    # 照常 ConsoleAssetError 禁回退 CDN）。运行页 index 的真实内容由
    # render_console_pages 产出后经 replace_cdn_with_vendor 切本地 vendor 覆盖
    # （键带 .html 后缀，对齐 /pages 无后缀名回退口径）。
    static_pages = config.get("static_pages")
    if static_pages is None:
        skeleton = localize_console_assets(str(VENDOR_VUE_PATH.parent.parent))
        static_pages = {f"{slug}.html": doc for slug, doc in skeleton.items()}
        index_html = replace_cdn_with_vendor(
            render_console_pages(scenario_dir, {})["pages"]["index.html"]
        )
        # R57 快速通道：场景编辑器区块注入 index 运行页（调用方=serve_console
        # 运行页区块挂载）——纯静态资产，在 </body> 前单点插入（Vue 的 #app
        # 之外，区块自足不依赖 Vue 实例）；显式 static_pages 直通不注入。
        # R58 快速通道：三路实时图区紧随其后注入（经 stream_realtime_console
        # 装配助手 build_realtime_charts→叶子 render_triple_stream_charts——
        # KPI 曲线/频谱瀑布/事件时间线，消费 /ws 三路帧；同样仅缺省装配路径）。
        static_pages["index.html"] = index_html.replace(
            "</body>",
            edit_scenario_ui(_index_cards(scenario_dir))
            + "\n"
            + build_realtime_charts()
            + "\n</body>",
            1,
        )
        # R60 快速通道：报告查看区注入 reports 页（报告阅读视图挂载点——JS 从
        # URL 参数 ?run=<运行目录名> 取运行号→fetch /api/runs/{id}/report 服务端
        # 渲染 HTML 上屏+plots 图列表+files 下载链接+溯源结论徽标；端点经
        # mount_console_extensions 注册，report_root 即本 deps['report_root']）。
        # R61 运行列表区与 R62 跨轮对比区同式注入 reports 页（共页协作：run-list
        # 元数据表格行勾选→comparison 对比表+薄弱环节结论；数据源 GET
        # /api/runs/summaries 与 POST /api/runs/compare——端点同样经
        # mount_console_extensions 注册）。run-list 区块置于 report-view 区块
        # 之前（其 fetch 先发，共页 #run-list 写入归属由区块内 MutationObserver
        # 守护）。同 R57/R58 口径：仅缺省装配路径注入，显式 static_pages 直通
        # 不注入。
        static_pages["reports.html"] = static_pages["reports.html"].replace(
            "</body>",
            build_run_list_area()
            + "\n"
            + build_comparison_area()
            + "\n"
            + build_report_view_area()
            + "\n</body>",
            1,
        )
        # R63 快速通道：录音库页区注入 data 页（dataset-library 区块——载入即
        # fetch /api/dataset 出 SigMF 真值对卡片：样式/功率/时长/批次/运行来源
        # 字段+样式/日期筛选（#filters 挂载点）+索引未建提示与「重建索引」按钮
        # （POST /api/dataset/rebuild）；卡片「回放此条」按钮→POST /api/run/replay
        # （R64 一键回放——经操控台 runner 发起，轮询 /api/runs/{id} 终态上屏）。
        # 同 R57/R58/R60 口径：仅缺省装配路径注入，显式 static_pages 直通不注入。
        static_pages["data.html"] = static_pages["data.html"].replace(
            "</body>",
            build_dataset_area() + "\n</body>",
            1,
        )
        # R65/R66/R67 快速通道：AI 页区注入 ai 页（train-panel/eval-panel/
        # infer-panel 三挂载点——R65 训练面板（POST /api/ai/train 发起+任务
        # 轮询+GET /api/ai/models 模型列表）、R66 评估面板（POST /api/ai/
        # evaluate 出混淆矩阵/Macro-F1/泄漏警告）、R67 推理面板（POST
        # /api/ai/infer 出样式+置信度+真值对照）——端点均经
        # mount_console_extensions 注册，模型落点为全局 fn_work/models/ 双域
        # 文件（R107 shared resolve_models_dir 仓库根锚；B84·域三十五 R152：
        # 三端点缺省模型路径经 shared resolve_domain_model 按域解析——
        # sim→style_classifier_sim.json、真机/无语境→style_classifier.json；
        # 识别结果行带 domain 则透传前端「域：sim/真机/未定」展示）。同 R57/
        # R58/R60 口径：仅缺省装配路径注入，显式
        # static_pages 直通不注入。
        static_pages["ai.html"] = static_pages["ai.html"].replace(
            "</body>",
            build_train_area()
            + "\n"
            + build_eval_area()
            + "\n"
            + build_infer_area()
            + "\n</body>",
            1,
        )
        # R68/R69 快速通道：仪表页区注入 instruments 页（emc-flows 表单区+
        # instrument-panels 面板区两个区块——R68 EMC 表单（三流程选择+参数
        # JSON→POST /api/emc/{flow} 202→轮询 /api/runs/{id}→图谱段 canvas+口径
        # 声明+裁剪 warnings 上屏）与 R69 五台 sim 仪表面板（open/read-demo/
        # close→POST /api/instruments/{instrument}/{action}+GET /api/instruments
        # 面板/VISA 槽位状态）——端点均经 mount_console_extensions R68/R69 块
        # 注册。同 R57/R58/R60 口径：仅缺省装配路径注入，显式 static_pages
        # 直通不注入。
        static_pages["instruments.html"] = static_pages["instruments.html"].replace(
            "</body>",
            build_calibration_walkthrough_area()
            + "\n"
            + build_emc_area()
            + "\n"
            + build_instrument_panels_area()
            + "\n</body>",
            1,
        )
        # R70 快速通道：标定页区注入 instruments 页（instrument 挂载点附近——
        # calibration-status 区块：标定四件（增益标定/自漏标定/全链路补偿/相对增益）只读
        # 看板，载入即 GET /api/calibration 刷当前状态（load_calibration_table
        # 口径——在位/【待实测】占位如实/损坏原文上屏）+「合成演示」一键走
        # GET /api/calibration?demo=1（build_gain_calibration 合成建表→非单调
        # 拒用等分支结果上屏，只读不改真实标定表）——端点经
        # mount_console_extensions R70 块注册。同 R68/R69 口径：仅缺省装配路径
        # 注入，显式 static_pages 直通不注入。
        static_pages["instruments.html"] = static_pages["instruments.html"].replace(
            "</body>",
            build_calibration_status_area() + "\n</body>",
            1,
        )
        # R71 快速通道：台账页区注入 ledger 页（ledger-audit 区块——audit-report/
        # ledger-detail 挂载点：GET /api/ledger/audit 出 done/total 明细+锚点失效
        # 清单+注释率表格化上屏；缺省路径仓库根锚定（对齐 update_ledger/
        # locate_ledger_row）；只读——无任何写清单入口，网页运行 ledger=False
        # 现状不变（演示现场防误写）——端点经 mount_console_extensions R71 块
        # 注册。同 R68/R69 口径：仅缺省装配路径注入，显式 static_pages 直通
        # 不注入。
        static_pages["ledger.html"] = static_pages["ledger.html"].replace(
            "</body>",
            build_ledger_audit_area() + "\n</body>",
            1,
        )
        # R72/R73/R74 快速通道：二期演示三页区注入 instruments 页（sitl-bridge
        # 映射预览区+rl-policy 冒烟区+rff-pipeline 管道区三个区块——R72 SITL 桥
        # 演示（run_id 输入→POST /api/demo/sitl 出台阶→丢包/时延映射预览表，
        # SITL 不在位跳过标注如实上屏）、R73 RL 策略演示（轮数输入→POST
        # /api/demo/rl 出末轮动作序列+逐轮回报曲线，不收敛回退固定策略如实
        # 标注）、R74 RFF 管道演示（POST /api/demo/rff 出 fetch/features/
        # grouped_cv/deploy 四阶段进度+产物清单，数据不足拒跑提示上屏）——
        # 端点均经 mount_console_extensions R72-R74 块注册。同 R68-R71 口径：
        # 仅缺省装配路径注入，显式 static_pages 直通不注入。
        static_pages["instruments.html"] = static_pages["instruments.html"].replace(
            "</body>",
            build_sitl_bridge_area()
            + "\n"
            + build_rl_policy_area()
            + "\n"
            + build_rff_pipeline_area()
            + "\n</body>",
            1,
        )
        # R104 快速通道：总览页四块真实数据注入 overview 页（run-overview 区块
        # ——后端链路 GET /api/status/backend、时钟状态 GET /api/status/clock、
        # 清单完成度 GET /api/ledger、近期运行 GET /api/runs/summaries 四块，
        # 零外链原生 fetch；unavailable/无记录如实上屏，不假绿；时钟块标明
        # 最近运行/实时口径）。端点经 mount_console_extensions R104 块注册。
        # 同 R57/R60 口径：仅缺省装配路径注入，显式 static_pages 直通不注入。
        static_pages["overview.html"] = static_pages["overview.html"].replace(
            "</body>",
            build_overview_area() + "\n</body>",
            1,
        )
        # R159 快速通道（演进轮⑫）：仪表页区注入 instruments 页
        # （link-quality 区块——run_id 输入→GET /api/link_quality 出实测 PER
        # 时间线（真串口源样本散点/折线）+按 power_step 档位窗对齐聚合的
        # 档位-PER 表；无实测数据如实空态文案「该运行无实测链路数据」上屏，
        # 不冒充不报错）——端点经 mount_console_extensions R159 块注册。
        # 同 R57/R60/R68-R74 口径：仅缺省装配路径注入，显式 static_pages
        # 直通不注入。
        static_pages["instruments.html"] = static_pages["instruments.html"].replace(
            "</body>",
            build_link_quality_area() + "\n</body>",
            1,
        )

    stop_flag = config.get("stop_flag")
    if not isinstance(stop_flag, dict):
        stop_flag = {"flag": False}
    # R58 快速通道：serve_console 先建共享 /ws hub 容器——缺省 runner 的实时
    # 流桥此刻就要持有 hub 引用（create_console_app 稍后才创建 app：deps 携
    # 'hub' 则原对象优先——create_console_app 极小改造，已申报）。
    hub: dict = {}
    # B24 C1：急停运行上下文（deps['run_ctx']→app.state.run_ctx）——含 backend
    # 通道：缺省 runner 的共享停容器在 run_scenario 后端打开后写回 'backend'
    # 键，create_console_app 停止路由同步进本 ctx，trigger_emergency_stop 即
    # 直停真后端（此前 console 侧恒拿不到句柄→no_backend 空转）；急停结果落
    # run_ctx['emergency_stop']。显式 runner 不写回句柄，维持缺省 None 口径。
    run_ctx: dict = {}
    deps = {
        "runner": (
            config["runner"]
            if "runner" in config
            else _make_default_runner(
                scenario_dir, config["report_root"], hub, stop_flag
            )
        ),
        "stop_flag": stop_flag,
        "scenario_dir": scenario_dir,
        "report_root": config["report_root"],
        "static_pages": static_pages,
        "hub": hub,
        "run_ctx": run_ctx,
    }
    app = create_console_app(deps)

    if dry_run:  # 测试路径：不起服务不检端口，app 交由 TestClient 直接驱动
        return {"app": app, "launched": False, "port": port, "host": host}

    occupied, port_state = _port_in_use(host, port)
    if port_state == _PORT_TIME_WAIT:
        # R114：刚退出（Ctrl+C）的进程留下 TIME_WAIT 残留——不是「仍被占用」，
        # 给明确等待/换端口提示，不再误报占用。
        raise ConsoleError(
            f"端口 {host}:{port} 处于 TIME_WAIT（进程刚退出，端口尚未完全释放）："
            f"等待数秒后重试，或换 config['port']"
        )
    if occupied:
        raise ConsoleError(
            f"端口已被占用: {host}:{port}（换 config['port'] 或先释放占用进程）"
        )

    try:  # 延迟 import：无 uvicorn 环境给 ConsoleError+pip 提示（不炸模块装载）
        import uvicorn
    except ImportError as exc:
        raise ConsoleError(f"uvicorn 运行库缺失——{UVICORN_PIP_HINT}") from exc

    clear_calibration_sandbox()
    uvicorn.run(app, host=host, port=port)
    return {"launched": True, "port": port, "host": host}
