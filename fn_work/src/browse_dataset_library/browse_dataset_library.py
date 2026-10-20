"""录音库与数据集浏览：index_dataset list/query 上页（SigMF 卡片+样式/日期过滤）+索引重建入口——重写规约与签名意图详见 fn_docs/responsibility.md（R63 功能块；R111 改造承载）。

职责口径（R63 L0；R111 改造点以「R111」标注）：
- 经 index_dataset 的 list/query 出 SigMF 真值对卡片（样式/功率/时长/批次/运行
  来源），按样式/日期过滤；
- R111：卡片只从**可回放**条目生成——recordings 下同名 `.sigmf-meta` +
  `.sigmf-data` 成对存在且 data 非空；不可回放条目计入 hidden_count，响应携
  页脚文案「另有 N 条无录音记录未列出」（前端数据页页脚消费）；
- R111：R88 前 noise-only 录音（旧口径无发射段）在卡片 `note` 字段标注
  「旧口径（无发射段）」——保留回放但提示；判据保守（日期上界+元数据显式标记
  +数据能量），无法百分百判定时返回 None 不误标（详见 _mark_legacy_recording）；
- 卡片真值双源：索引条目（register 登记口径）+ 来源运行目录的场景副本
  scenario.yaml（manage_run 落盘的规范化场景——真跑运行的 result.json 常缺
  style/freq_mhz 等卡片字段，副本是这些字段的真值来源，与 R64
  build_replay_scenario 的来源场景同源）；副本缺失/损坏→该卡降级（索引字段
  兜底/未知标注），不虚构不剔除；
- 索引未建（索引文件不存在）→状态提示+重建入口（rebuild_available=True），
  不报错拦页；重建由调用方经 index_dataset('rebuild')（操控台侧 POST
  /api/dataset/rebuild）执行——本函数只浏览不重建；
- 样式过滤按卡片真值判定（副本补全后的 style；索引侧仅承载日期条件——rebuild
  重建的条目常缺 style，索引侧过滤会漏真值命中的卡，此口径保证过滤语义跟卡片
  真值一致）；日期过滤经索引 date_range（闭区间，字典序比较）——date_from/
  date_to 形状（8 位数字 'YYYYMMDD'）在 _normalize_query 校验，非法→
  DateQueryError（走查 M4：防 '2026-10-19' 静默错滤返回全量/0）。
"""
import json
import math
import os
import re
import struct

from src.index_dataset.index_dataset import (
    DEFAULT_INDEX_PATH,
    DEFAULT_RUNS_ROOT,
    QueryError,
    index_dataset,
)

__all__ = [
    "DATASET_INDEX_FILENAME",
    "HIDDEN_RECORDS_FOOTER",
    "LEGACY_RECORDING_NOTE",
    "UNKNOWN_LABEL",
    "DateQueryError",
    "browse_dataset_library",
    "dataset_index_path",
]


class DateQueryError(QueryError):
    """日期条件形状非法：date_from/date_to 须 8 位数字 'YYYYMMDD'。

    QueryError 子类（库层错误口径不变，ValueError 族）；field 属性携指错字段名
    （'date_from'/'date_to'）——端点层据此转 400 AppError（走查 M4：此前非
    YYYYMMDD 值如 '2026-10-19' 经字典序比较静默过滤，返回全量/0 不报错）。
    """

    def __init__(self, field: str, value: str) -> None:
        super().__init__(
            f"{field} 必须为 8 位数字日期（YYYYMMDD，如 20261019），得到 {value!r}"
        )
        self.field = field

#: 操控台侧数据集索引落点名（置于 report_root 下——console 的运行目录根即
#: index_dataset 的 runs_root 口径，索引随之按服务域自包含；GET /api/runs 与
#: list_run_summaries 均按目录过滤，该文件不入运行列表）。
DATASET_INDEX_FILENAME = "dataset-index.json"

#: 卡片缺数据字段的占位标签（明示「不可考」，不虚构值）。
UNKNOWN_LABEL = "未知"

#: 来源运行目录内场景副本文件名（与 manage_run.create_run_workspace 约定一致）。
SCENARIO_FILENAME = "scenario.yaml"

#: 浏览查询支持的条件键（未知键→QueryError 附此清单）。
_SUPPORTED_QUERY_KEYS = ("style", "date_from", "date_to")

#: 日期开区间兜底边界（'YYYYMMDD' 字典序口径——单边界过滤时代替另一端）。
_DATE_LOW_BOUND = "00000000"
_DATE_HIGH_BOUND = "99999999"

#: R88（录制窗覆盖发射窗，样式承载闭合）交付日（2026-10-15，B44 实现收编）：
#: 旧口径判定的日期上界——此日（含）之前的录音才可能属于「旧口径无发射段」；
#: 之后的录音即使能量低也不标（新口径的静默录制/测试录音不冒充旧口径）。
_R88_CUTOVER_DATE = "20261015"
#: R88 实现落地时刻（2026-10-15 15:53 起）——同日 15:53 前的录音才算旧口径。
_R88_CUTOVER_TIME = "155300"

#: 旧口径能量判定最大全文件扫描量：超过则无法确认无发射段→不标注（宁缺勿滥）。
_LEGACY_MAX_SCAN_BYTES = 16 * 1024 * 1024

#: 旧口径能量判据：cf32_le 抽样峰值幅度低于此值 → 判定无发射段。依据——
#: sim 底噪块 sigma≈3.4e-6（峰值≈2e-5），发射环回块幅度 0.1–1.0，两者相差
#: 四个数量级；1e-4 远高于底噪、远低于任何发射段，命中即「确定无发射段」。
#: 判据只用于**降低误标**：高于阈值一律不标（宁缺勿滥）。
_LEGACY_SIGNAL_PEAK = 1.0e-4

#: 旧口径数据能量抽样：每次读 1 MiB、跨文件首/中/尾三段（大文件不必全读）。
_ENERGY_SAMPLE_CHUNK_BYTES = 1024 * 1024

#: 旧口径标注文本（R111 验收短语，前端直接展示）。
LEGACY_RECORDING_NOTE = "旧口径（无发射段）"

#: 无录音记录的页脚文案模板（R111：页脚如实显示未列出的条数）。
HIDDEN_RECORDS_FOOTER = "另有 {hidden} 条无录音记录未列出"


def dataset_index_path(report_root: str) -> str:
    """report_root → 数据集索引落点路径（操控台侧唯一派生口径，R63/R64 端点共用）。"""
    return os.path.join(report_root, DATASET_INDEX_FILENAME)


def _is_number(value) -> bool:
    """数值口径：int/float 且非 bool（与 query_dataset 的频段判定一致）。"""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _lenient_number(value):
    """宽容数值化（B17 中#4 同口径）：int/float（拒 bool）或可解析有限数字 str
    （PyYAML 1.1 把 '2.4e9' 这类无点科学计数解析为 str）→ float；其余 None。

    场景副本直读（yaml.safe_load）不走 load_scenario 的 normalize_scenario
    数值化——卡片补缺字段在此就地宽容，保持与装载路径同结果。
    """
    if _is_number(value):
        return float(value)
    if isinstance(value, str):
        try:
            parsed = float(value.strip())
        except ValueError:
            return None
        return parsed if math.isfinite(parsed) else None
    return None


def _normalize_query(query: object) -> dict:
    """浏览查询规范化：{'style','date_from','date_to'} 可选键 → 内部条件 dict。

    - 非 dict / 未知键 → QueryError（附支持清单）；
    - style: 非空 str（空白剥离）；
    - date_from/date_to: 非空 str 且形状须为 8 位数字 'YYYYMMDD'（走查 M4：
      非法→DateQueryError 指错字段——防 '2026-10-19' 经字典序比较静默错滤；
      值域/反序校验仍归索引侧 date_range 比较）；单边界→另一端以开区间兜底
      边界补全。
    """
    if query is None:
        query = {}
    if not isinstance(query, dict):
        raise QueryError(
            f"query 必须为 dict（浏览条件），得到 {type(query).__name__}: {query!r}"
        )
    unknown = [key for key in query if key not in _SUPPORTED_QUERY_KEYS]
    if unknown:
        raise QueryError(
            f"未知浏览条件字段 {unknown!r}；支持字段清单: {list(_SUPPORTED_QUERY_KEYS)}"
        )
    conditions: dict = {"style": None, "date_from": None, "date_to": None}
    for key in ("style", "date_from", "date_to"):
        value = query.get(key)
        if value is None:
            continue
        if not isinstance(value, str) or not value.strip():
            raise QueryError(
                f"query[{key!r}] 必须为非空 str，得到 {value!r}"
            )
        conditions[key] = value.strip()
    for key in ("date_from", "date_to"):
        value = conditions[key]
        if value is not None and not re.fullmatch(r"\d{8}", value):
            raise DateQueryError(key, value)
    return conditions


def _date_range(conditions: dict):
    """日期条件 → 索引 date_range 二元组（无任何边界→None 不过滤）。"""
    if conditions["date_from"] is None and conditions["date_to"] is None:
        return None
    low = conditions["date_from"] or _DATE_LOW_BOUND
    high = conditions["date_to"] or _DATE_HIGH_BOUND
    return [low, high]


def _read_scenario_copy(run_dir: object) -> dict:
    """读来源运行目录的场景副本 scenario.yaml → dict（补缺真值来源）。

    缺失/损坏/非 dict/路径不可考→{}（降级口径——副本只是卡片补缺来源，
    绝不反杀浏览；红线消费归 R64 build_replay_scenario 的显式拒绝）。
    """
    if not isinstance(run_dir, str) or not run_dir.strip():
        return {}
    path = os.path.join(run_dir, SCENARIO_FILENAME)
    if not os.path.isfile(path):
        return {}
    try:
        import yaml

        with open(path, encoding="utf-8") as handle:
            payload = yaml.safe_load(handle)
    except Exception:  # noqa: BLE001 - 副本损坏→补缺来源失效，卡片降级不反杀
        return {}
    return payload if isinstance(payload, dict) else {}


def _first_sigmf_meta(recordings_dir: object) -> "str | None":
    """recordings 目录 → 字典序最早 .sigmf-meta 路径（无→None）。

    与 run_rff_pipeline/train_classifier 的「目录→最早 .sigmf-meta 配对 data」
    口径一致；目录不可读/非 str → None。
    """
    if not isinstance(recordings_dir, str) or not recordings_dir.strip():
        return None
    try:
        names = os.listdir(recordings_dir)
    except OSError:
        return None
    metas = sorted(name for name in names if name.endswith(".sigmf-meta"))
    if not metas:
        return None
    return os.path.join(recordings_dir, metas[0])


def _sigmf_paths(entry: object) -> "tuple[str | None, str | None]":
    """条目 → (meta 路径, 同名 data 路径) 候选；无可解析候选→(None, None)。

    R111：路径解析与可回放判定分离——本函数不触碰文件系统。meta 取显式
    'sigmf_path'（须以 .sigmf-meta 结尾）否则 recordings 目录下字典序最早
    .sigmf-meta；data 为同 stem 的 .sigmf-data。显式路径后缀不符/条目非 dict
    → 不可回放（不按残段猜 data 名）。
    """
    if not isinstance(entry, dict):
        return None, None
    explicit = entry.get("sigmf_path")
    if explicit is not None and not (
        isinstance(explicit, str) and explicit.strip().endswith(".sigmf-meta")
    ):
        return None, None  # 显式路径后缀不符→不可回放（不按目录另选一对，门禁 F3）
    if isinstance(explicit, str):
        meta_path = explicit
    else:
        meta_path = _first_sigmf_meta(entry.get("path"))
    if not isinstance(meta_path, str) or not meta_path.endswith(".sigmf-meta"):
        return None, None
    return meta_path, meta_path[: -len(".sigmf-meta")] + ".sigmf-data"


def _is_replayable_entry(entry: object) -> bool:
    """条目可回放判定（R111）：meta+data 成对存在且 data 文件非空。

    文件系统读失败（无权限/路径消失等）一律按不可回放处理，不抛。
    """
    meta_path, data_path = _sigmf_paths(entry)
    if meta_path is None or data_path is None:
        return False
    try:
        if not os.path.isfile(meta_path) or not os.path.isfile(data_path):
            return False
        if os.path.getsize(data_path) < 8:  # 至少一个 complex64 样本
            return False
        # R111 门禁 M5：真正读一次（权限 000/损坏目录不得算可回放）。
        with open(meta_path, "rb") as handle:
            handle.read(1)
        with open(data_path, "rb") as handle:
            handle.read(8)
        return _read_sigmf_meta(meta_path) is not None
    except OSError:
        return False


def _filter_replayable_cards(entries):
    """判定 SigMF 对存在且 data 非空；返回 (可回放条目列表, 隐藏计数)。

    输入: 条目列表 / 输出: (replayable, hidden_count) / 错误: 文件系统读失败按
    不可回放；入参非可迭代→([], 0)，本函数不抛。

    判定口径（R111，与 _is_replayable_entry 同源）：recordings 下同名
    `.sigmf-meta`+`.sigmf-data` 成对存在且 data 大小>0；缺 meta/缺 data/空
    data/目录不可读均计隐藏。
    """
    try:
        items = list(entries)
    except TypeError:
        return [], 0
    replayable = [entry for entry in items if _is_replayable_entry(entry)]
    return replayable, len(items) - len(replayable)


def _recording_date(entry: dict) -> "str | None":
    """条目 → 'YYYYMMDD' 日期：'date' 合法 8 位数字优先，否则 run_id 前缀日期。

    不可考→None（旧口径判定据此拒绝标注）。
    """
    date = entry.get("date")
    if isinstance(date, str) and re.fullmatch(r"\d{8}", date):
        return date
    run_id = entry.get("run_id")
    if isinstance(run_id, str):
        matched = re.match(r"^(\d{8})", run_id)
        if matched:
            return matched.group(1)
    return None


def _recording_timestamp(entry: dict) -> "str | None":
    """条目 → 'YYYYMMDDHHMMSS' 时间戳；同日无时刻/不可考→None（旧口径不标）。"""
    run_id = entry.get("run_id")
    if isinstance(run_id, str):
        matched = re.match(r"^(\d{8})-(\d{6})", run_id)
        if matched:
            return matched.group(1) + matched.group(2)
    date = entry.get("date")
    if isinstance(date, str) and re.fullmatch(r"\d{8}", date):
        if date < _R88_CUTOVER_DATE:
            return date + "000000"
    return None


def _read_sigmf_meta(meta_path: str) -> "dict | None":
    """读 .sigmf-meta JSON → dict；缺失/不可读/非 JSON 对象→None（不抛）。"""
    try:
        with open(meta_path, encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def _meta_declares_no_transmit(meta: dict) -> "bool | None":
    """SigMF meta 显式发射段声明 → True=无发射段 / False=有发射段 / None=未声明。

    识别（保守、只认显式标记）：
    - global['jam:has_tx'] 为 True → False（有发射段）；为 False → True；
    - global['jam:recording_kind'] ∈ noise_only|noise_floor|legacy_noise → True；
    - annotations 非空且每条均带 'synthetic': 'noise_floor' → True。
    其余（无标记/未知取值/形状不符）→ None，交数据能量判据兜底。
    """
    if not isinstance(meta, dict):
        return None
    global_meta = meta.get("global")
    if isinstance(global_meta, dict):
        has_tx = global_meta.get("jam:has_tx")
        if has_tx is True:
            return False
        if has_tx is False:
            return True
        kind = global_meta.get("jam:recording_kind")
        if isinstance(kind, str) and kind.strip().lower() in (
            "noise_only",
            "noise_floor",
            "legacy_noise",
        ):
            return True
    # 稀疏/局部 noise 注解不能证明「全文件无发射段」——不据此判 True（B60 门禁
    # I1：前 10 样本标 noise_floor、其后满幅信号的旧录音曾被误标）。
    return None


def _data_peak_amplitude(data_path: str, datatype: "str | None" = None) -> "float | None":
    """cf32_le 数据全文件扫描 → 峰值幅度；读失败/空/非 cf32/超大/非有限→None。

    R111 门禁 I2/I3：非 cf32_le（ci16/cf32_be 等）不按 float32 误读；文件 >
    16 MiB 无法全扫→不判定（宁缺勿滥）；任何样本 NaN/±inf→None（不可判定）。
    全文件扫描消除首/中/尾抽样盲区。
    """
    if not isinstance(datatype, str) or datatype.strip().lower() != "cf32_le":
        return None
    try:
        size = os.path.getsize(data_path)
    except OSError:
        return None
    if size <= 0 or size > _LEGACY_MAX_SCAN_BYTES:
        return None
    frame = 8  # complex64：两 float32
    usable = size - (size % frame)
    peak = 0.0
    try:
        with open(data_path, "rb") as handle:
            remaining = usable
            while remaining > 0:
                raw = handle.read(min(_ENERGY_SAMPLE_CHUNK_BYTES, remaining))
                if not raw:
                    return None
                raw = raw[: len(raw) - (len(raw) % 4)]
                if not raw:
                    return None
                values = struct.unpack(f"<{len(raw) // 4}f", raw)
                for value in values:
                    if not math.isfinite(value):
                        return None
                    magnitude = abs(value)
                    if magnitude > peak:
                        peak = magnitude
                remaining -= len(raw)
    except (OSError, struct.error):
        return None
    return peak if usable > 0 else None


def _mark_legacy_recording(entry):
    """按日期/后端/数据能量判定 R88 前 noise-only 并返回标注文本；否则 None（不抛）。

    输入: 条目 / 输出: '旧口径（无发射段）'|None / 错误: 不抛。

    判据（保守、宁缺勿滥）：三条件同时成立才标注——
    ①日期可考且不晚于 R88 交付日 2026-10-15（entry['date'] 或 run_id 前缀）；
    ②SigMF meta 可读，且未显式声明有发射段（'jam:has_tx' 非 True）；
    ③无发射段证据：meta 显式无发射标记（has_tx=False / recording_kind=
      noise_only|noise_floor|legacy_noise / annotations 全带 synthetic=noise_floor）
      直接命中；否则数据能量判据——cf32_le 抽样峰值 < 1e-4（sim 底噪块
      sigma≈3.4e-6，发射环回块幅度 0.1–1.0，四个数量级间隔；阈值远高于底噪、
      远低于任何发射段）。
    任一条件不满足（日期不可考/晚于交付日、meta 缺失、显式 has_tx=True、data
    缺失/空、峰值≥阈值、读失败）→ None——不标注不误标；新口径的低功率录音
    同样不标。
    """
    if not isinstance(entry, dict):
        return None
    timestamp = _recording_timestamp(entry)
    if timestamp is None or timestamp >= _R88_CUTOVER_DATE + _R88_CUTOVER_TIME:
        return None
    meta_path, data_path = _sigmf_paths(entry)
    if meta_path is None:
        return None
    meta = _read_sigmf_meta(meta_path)
    if meta is None:
        return None
    declared = _meta_declares_no_transmit(meta)
    if declared is True:
        return LEGACY_RECORDING_NOTE
    if declared is False:
        return None
    if data_path is None:
        return None
    global_meta = meta.get("global") if isinstance(meta.get("global"), dict) else {}
    datatype = global_meta.get("core:datatype")
    peak = _data_peak_amplitude(data_path, datatype)
    if peak is None or peak >= _LEGACY_SIGNAL_PEAK:
        return None
    return LEGACY_RECORDING_NOTE



def _run_dir_of(entry: dict) -> "str | None":
    """条目 → 来源运行目录（recordings 父目录）：'run_dir' 显式 > dirname('path')。"""
    explicit = entry.get("run_dir")
    if isinstance(explicit, str) and explicit.strip():
        return explicit
    path = entry.get("path")
    if isinstance(path, str) and path.strip():
        return os.path.dirname(path.rstrip(os.sep))
    return None


def _card(entry: dict) -> dict:
    """索引条目+场景副本 → 卡片（样式/功率/时长/批次/运行来源真值双源合并）。

    卡片契约（键序即页区展示序；缺数据的键为 None/'未知'——降级不虚构）：
    - run_id/source_run: 运行标识（运行来源——回放端点按 run_id 定位）；
    - path: recordings 目录（索引条目原值）；sigmf_path: 最早 .sigmf-meta
      （显式 'sigmf_path' 键优先）；replayable: SigMF 对成对且 data 非空
      （R111「回放此条」可点性真值）；
    - note: 旧口径标注（R111：'旧口径（无发射段）'|None——保留回放但提示）；
    - style: 场景副本 style → 索引 style → '未知'（副本为真跑运行的真值来源）；
    - freq_mhz/power_dbm/duration_s: 副本数值（freq_hz 换算 MHz），缺→索引
      freq_mhz（freq）/None；
    - batch_key/backend/date/failed: 索引条目原值（failed 缺省 False 口径）。
    """
    scenario = _read_scenario_copy(_run_dir_of(entry))
    sigmf_path, _data_path = _sigmf_paths(entry)
    replayable = _is_replayable_entry(entry)

    style = scenario.get("style")
    if not (isinstance(style, str) and style.strip()):
        style = entry.get("style")
    style_text = (
        style.strip()
        if isinstance(style, str) and style.strip()
        else UNKNOWN_LABEL
    )
    freq_hz = _lenient_number(scenario.get("freq_hz"))
    freq_mhz = (
        freq_hz / 1.0e6
        if freq_hz is not None
        else (entry.get("freq_mhz") if _is_number(entry.get("freq_mhz")) else None)
    )
    power_dbm = _lenient_number(scenario.get("power_dbm"))
    duration_s = _lenient_number(scenario.get("duration_s"))
    backend = scenario.get("backend")
    if not (isinstance(backend, str) and backend.strip()):
        backend = entry.get("backend")
    backend_text = (
        backend.strip()
        if isinstance(backend, str) and backend.strip()
        else UNKNOWN_LABEL
    )
    batch_key = entry.get("batch_key")
    run_id = entry.get("run_id")
    return {
        "run_id": run_id if isinstance(run_id, str) else None,
        "source_run": run_id if isinstance(run_id, str) else UNKNOWN_LABEL,
        "path": entry.get("path") if isinstance(entry.get("path"), str) else None,
        "sigmf_path": sigmf_path,
        "replayable": replayable,
        "note": _mark_legacy_recording(entry),
        "style": style_text,
        "freq_mhz": freq_mhz,
        "power_dbm": power_dbm,
        "duration_s": duration_s,
        "batch_key": batch_key if isinstance(batch_key, str) else None,
        "backend": backend_text,
        "date": entry.get("date") if isinstance(entry.get("date"), str) else None,
        "failed": bool(entry.get("failed", False)),
    }


def browse_dataset_library(
    query: "dict | None" = None,
    index_path: "str | None" = None,
    runs_root: "str | None" = None,
) -> dict:
    """录音库与数据集浏览：index_dataset query 出 SigMF 真值对卡片+过滤+索引状态。

    输入:
        query: 浏览条件 dict（均可选）——'style'（非空 str，按卡片真值判定）、
            'date_from'/'date_to'（8 位数字 'YYYYMMDD'，经索引 date_range 闭
            区间过滤；单边界时另一端开放；形状非法→DateQueryError，走查 M4）；
            None=不过滤全量。未知键→QueryError。
        index_path: 索引 JSON 落点（None=DEFAULT_INDEX_PATH）。
        runs_root: 运行目录根（None=DEFAULT_RUNS_ROOT——索引损坏读路径自愈与
            场景副本定位的数据源口径）。

    输出:
        {'index_status': 'ready'|'missing', 'cards': [卡片…], 'count': 可回放匹配
        卡数, 'matched': 索引侧条件命中数, 'total': 索引条目总数, 'hidden_count':
        无录音记录（不可回放）而未列出的条数, 'footer': 页脚文案（hidden_count=0
        时为空串）, 'filters': 规范化后的条件回显, 'hint': str|None（missing
        态的重建提示）, 'rebuild_available': bool（missing 态 True——重建入口
        可用性标志）}；卡片契约见 _card。R111：cards 只含可回放条目（SigMF
        成对且 data 非空），hidden_count 为经索引条件命中但被过滤的条数。

    错误:
        索引缺失→**不报错**（状态提示+重建入口的 missing 返回）；QueryError:
            query 形状错（未知键/值非 str）或索引侧 date_range 反序等条件非法
            （index_dataset 透传）；DateQueryError（QueryError 子类，携 field
            ='date_from'/'date_to'）: 日期形状非 8 位数字 YYYYMMDD（走查 M4）；
            IndexFormatError/IndexWriteError: 索引损坏且无法自愈/读 IO 失败
            （index_dataset 透传）。
    """
    conditions = _normalize_query(query)
    if index_path is None:
        index_path = DEFAULT_INDEX_PATH
    if runs_root is None:
        runs_root = DEFAULT_RUNS_ROOT

    if not os.path.exists(index_path):
        return {
            "index_status": "missing",
            "cards": [],
            "count": 0,
            "matched": 0,
            "total": 0,
            "hidden_count": 0,
            "footer": "",
            "filters": conditions,
            "hint": (
                "数据集索引未建——先触发重建（POST /api/dataset/rebuild，或"
                " index_dataset(action='rebuild', runs_root=运行目录根)），"
                "再回到本页浏览 SigMF 真值对卡片"
            ),
            "rebuild_available": True,
        }

    index_query: dict = {}
    date_range = _date_range(conditions)
    if date_range is not None:
        index_query["date_range"] = date_range
    outcome = index_dataset(
        "query",
        query=index_query or None,
        index_path=index_path,
        runs_root=runs_root,
    )
    # R111：先按可回放性过滤（SigMF 成对且 data 非空），再生成卡片/样式过滤；
    # 不可回放条目只计数（页脚如实显示未列出条数），不生成卡片。
    replayable_entries, hidden_count = _filter_replayable_cards(outcome["entries"])
    cards = [_card(entry) for entry in replayable_entries]
    wanted_style = conditions["style"]
    if wanted_style is not None:
        cards = [card for card in cards if card["style"] == wanted_style]
    return {
        "index_status": "ready",
        "cards": cards,
        "count": len(cards),
        "matched": outcome["matched"],
        "total": outcome["total"],
        "hidden_count": hidden_count,
        "footer": (
            HIDDEN_RECORDS_FOOTER.format(hidden=hidden_count)
            if hidden_count
            else ""
        ),
        "filters": conditions,
        "hint": None,
        "rebuild_available": False,
    }
