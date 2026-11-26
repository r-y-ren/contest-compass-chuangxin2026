"""运行事实→SigMF v1.2 元数据标注段——重写规约与签名意图详见 fn_docs/responsibility.md。

把一次运行的真值事实（样式/参数/功率档序列/时间窗/后端/时钟口径/运行号）编成
SigMF v1.2 结构 dict：global 恒六键（core:datatype/core:sample_rate/core:version
三标准键 + jam:backend/jam:clock_ref/jam:run_id 三自定义命名空间键，jam 命名空间
=本项目）、captures 单捕获段（0 起样本+中心频点+窗口起始 ts）、annotations 每功率
档一条（档起样本由档 ts 相对窗口起点按采样率换算，窗样本数为计数）。真值标注是
训练/核对的 ground truth：facts 非 dict 或缺必填键（style/backend/freq_hz/
sample_rate/run_id，含键在而值为 None）一律显式 ValueError 附缺键清单，绝不静默
造"未知"标注；sample_rate 域校验（≤0 / NaN / ±Inf / 非数值 → ValueError 附值）
与 freq_hz 域校验（负值 → ValueError：载波频率非负——负频偏是频谱域参数不是
载波；非数值/NaN 同拒）在缺键检查后实施；可选事实（clock_ref/params/power_steps/
window）缺省时按空/无窗口径降级（标注 0 起+0 计数），不抛错。params 含不可
json 化对象（set/numpy 标量/自定义类等）逐值 str() 化并在标注上补
'jam:params_note': 'stringified'。
"""
from __future__ import annotations

import math
from numbers import Real

from .annotation_span_from_tx import annotation_span_from_tx

__all__ = ["annotate_truth_labels"]

#: SigMF 核心命名空间与本项目自定义命名空间前缀。
_CORE_NS = "core"
_JAM_NS = "jam"

#: 固定产出的 SigMF 版本与 IQ 数据类型（cf32_le=复 float32、小端）。
_SIGMF_VERSION = "1.2.0"
_DATATYPE = "cf32_le"

#: facts 必填键：缺失（键不存在或值为 None）→ValueError 附缺键清单。
_REQUIRED_KEYS = ("style", "backend", "freq_hz", "sample_rate", "run_id")

#: params 深序列化发生 str() 化时标注在 'jam:params_note' 上的记号。
_STRINGIFIED_NOTE = "stringified"


def _is_number(value) -> bool:
    """ts/时间戳换算入参的可算性：int/float（bool 是 int 子类但语义非时间数值，拒）。"""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _stringify_params(params):
    """递归把 params 重建为可直接 json.dumps 的结构，不改动入参。

    None/bool/int/float/str 标量原样保留（bool 为 int 子类天然覆盖）；dict/list/tuple
    逐层拷贝（tuple→数组口径）；其余复杂对象（set、numpy 标量、自定义类等不可直接
    json 化的值，以及 tuple 等非法 JSON 键）一律 str() 化。返回 (新结构, 是否发生过
    str() 化)；发生过→调用方在该标注上补 'jam:params_note': 'stringified'，提醒
    消费者 params 是字符串化降级而非原生结构。
    """
    stringified = False

    def convert(value):
        nonlocal stringified
        if isinstance(value, dict):
            out = {}
            for key, sub in value.items():
                if not isinstance(key, (str, int, float, bool)) and key is not None:
                    key = str(key)  # tuple 等非法 JSON 键 str 化（json 本身也强制字符串化键）
                    stringified = True
                out[key] = convert(sub)
            return out
        if isinstance(value, (list, tuple)):
            return [convert(item) for item in value]
        if value is None or isinstance(value, (str, int, float)):
            return value
        stringified = True
        return str(value)

    return convert(params), stringified


def _ms_to_samples(delta_ms, sample_rate) -> int:
    """毫秒时长→样本数：四舍五入取整、负值截 0（SigMF 起点与计数均为非负整数）。"""
    if not _is_number(delta_ms):
        return 0
    return max(0, int(round(delta_ms * sample_rate / 1000.0)))


def _validate_domain(facts: dict) -> tuple[float, float]:
    """freq_hz / sample_rate 域校验（B12 中#3），返回 (freq_hz, sample_rate)。

    - sample_rate：须为有限正数值——≤0 / NaN / ±Inf / 非数值（bool 不算）→
      ValueError 附值（采样率≤0 使 ts→样本换算无意义/除零，NaN 会污染每条
      标注的起点与计数）；
    - freq_hz：须为有限非负数值——负值 ValueError 附值（载波频率非负：负频偏
      是频谱域参数不是载波中心频点），NaN/±Inf/非数值同拒。
    """
    sample_rate = facts["sample_rate"]
    if not _is_number(sample_rate) or not math.isfinite(sample_rate):
        raise ValueError(
            f"facts['sample_rate'] 非法（须为有限正数值：≤0/NaN/±Inf/非数值均拒），"
            f"实际为 {sample_rate!r}"
        )
    if sample_rate <= 0:
        raise ValueError(
            f"facts['sample_rate'] 非法（须为有限正数值：≤0/NaN/±Inf/非数值均拒），"
            f"实际为 {sample_rate!r}"
        )
    freq_hz = facts["freq_hz"]
    if not _is_number(freq_hz) or not math.isfinite(freq_hz) or freq_hz < 0:
        raise ValueError(
            f"facts['freq_hz'] 非法（须为有限非负数值：负值=负频偏是频谱域参数"
            f"不是载波；NaN/±Inf/非数值均拒），实际为 {freq_hz!r}"
        )
    return freq_hz, sample_rate


def annotate_truth_labels(facts: dict) -> dict:
    """运行事实→SigMF 元数据标注段。

    输入 facts: {'style': str, 'params': dict, 'power_steps': [{'step','target_db',
    'ts', ...}], 'backend': str, 'clock_ref': str, 'freq_hz': float, 'sample_rate':
    float, 'run_id': str, 'window': {'start_ts', 'end_ts'}|None}（ts 毫秒口径）。
    输出: SigMF v1.2 结构 dict（global 六键/captures 单段/annotations 每功率档一条）。
    错误: facts 非 dict、必填键缺失、sample_rate 域非法（≤0/NaN/±Inf/非数值）、
    freq_hz 负值（NaN/±Inf/非数值同拒）、power_steps 形状非法→ValueError（附
    缺键/值/原因，不抛其他类型）；可选事实缺省按空/无窗口径降级，不抛错。
    """
    if not isinstance(facts, dict):
        raise ValueError(f"facts 必须为 dict，实际为 {type(facts).__name__}")

    missing = [key for key in _REQUIRED_KEYS if facts.get(key) is None]
    if missing:
        raise ValueError(f"facts 缺少必填键: {missing}")

    style = facts["style"]
    backend = facts["backend"]
    # 域校验（B12 中#3）：sample_rate 有限正数值 / freq_hz 有限非负——非法即
    # ValueError 附值，先于任何标注构建。
    freq_hz, sample_rate = _validate_domain(facts)
    run_id = facts["run_id"]
    clock_ref = facts.get("clock_ref")  # 可选事实：缺省 None（JSON null 口径）

    window = facts.get("window")
    if not (
        isinstance(window, dict)
        and _is_number(window.get("start_ts"))
        and _is_number(window.get("end_ts"))
    ):
        window = None  # 窗是可选事实：缺/字段不全/非数值→按无窗口径（全 0 起+0 计数）

    power_steps = facts.get("power_steps")
    if power_steps is None:
        power_steps = []
    if not isinstance(power_steps, (list, tuple)):
        raise ValueError(
            f"power_steps 必须为 list，实际为 {type(power_steps).__name__}"
        )

    serialized_params, stringified = _stringify_params(facts.get("params") or {})
    window_samples = (
        _ms_to_samples(window["end_ts"] - window["start_ts"], sample_rate)
        if window is not None
        else 0
    )

    annotations = []
    for step in power_steps:
        if not isinstance(step, dict):
            raise ValueError(
                f"power_steps 条目必须为 dict，实际为 {type(step).__name__}"
            )
        sample_start = (
            _ms_to_samples(step.get("ts") - window["start_ts"], sample_rate)
            if window is not None and _is_number(step.get("ts"))
            else 0  # 无窗或档缺 ts→该档从 0 号样本起标注
        )
        annotation = {
            "core:sample_start": sample_start,
            "core:sample_count": window_samples,
            "jam:style": style,
            "jam:power_db": step.get("target_db"),
            "jam:params": serialized_params,
        }
        if stringified:
            annotation["jam:params_note"] = _STRINGIFIED_NOTE
        annotations.append(annotation)

    return {
        "global": {
            "core:datatype": _DATATYPE,
            "core:sample_rate": sample_rate,
            "core:version": _SIGMF_VERSION,
            "jam:backend": backend,
            "jam:clock_ref": clock_ref,
            "jam:run_id": run_id,
        },
        "captures": [
            {
                "core:sample_start": 0,
                "core:frequency": freq_hz,
                "jam:window_start_ts": window["start_ts"] if window is not None else None,
            }
        ],
        "annotations": annotations,
    }

def _is_finite_real(value) -> bool:
    """有限实数判定（num_samples/ts/窗口端点的可算性；bool 不算数值）。"""
    return (
        isinstance(value, Real)
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _power_db(step: dict):
    """档位功率口径：调用方预置 power_db 优先，否则用 target_db（build facts 口径）。"""
    if "power_db" in step:
        return step.get("power_db")
    return step.get("target_db")


def _span_annotation(step: dict, sample_start: int, sample_count: int) -> dict:
    """单档标注：起止样本 + 样式/功率/参数（params 缺省空 dict，不伪造）。"""
    params = step.get("params")
    return {
        "core:sample_start": sample_start,
        "core:sample_count": sample_count,
        "jam:style": step.get("style"),
        "jam:power_db": _power_db(step),
        "jam:params": {} if params is None else params,
    }


def _normalize_tx_blocks(tx_blocks):
    """发射窗块到达序素材归一：[(拉取ts, 样本数), ...] → [(float ts, int n), ...]。

    N3（走查环2）：R88 录制布局是「发射窗前置块在文件头 + 窗后噪声块在尾」
    （record_run_streams 先消费 ctx['tx_window_blocks'] 再采窗后底噪），样本轴
    不是窗时间的均匀轴——窗口首末 ts 线性映射会把标注推到窗后噪声区（实证：
    fresh record:true sim 录音标注窗内中位 -141dB=噪声、真信号在文件头无覆盖）。
    块到达序是样本轴真值：本参数即窗内块清单（到达序），标注按块定位。

    条目须为 (ts, 样本数) 二元组：ts 有限数值、样本数非负整数（bool 拒）。
    非 list/tuple、条目形状坏、ts 非有限、样本数非法 → ValueError（不静默造映射）。
    """
    if not isinstance(tx_blocks, (list, tuple)):
        raise ValueError(
            f"tx_blocks 必须为 list，实际为 {type(tx_blocks).__name__}"
        )
    normalized = []
    for item in tx_blocks:
        if not (isinstance(item, (list, tuple)) and len(item) == 2):
            raise ValueError(
                f"tx_blocks 条目必须为 (ts, 样本数) 二元组，实际为 {item!r}"
            )
        ts, n_samples = item
        if not _is_finite_real(ts):
            raise ValueError(f"tx_blocks 条目 ts 必须为有限数值，实际为 {ts!r}")
        if (
            isinstance(n_samples, bool)
            or not _is_finite_real(n_samples)
            or n_samples < 0
            or int(n_samples) != n_samples
        ):
            raise ValueError(
                f"tx_blocks 条目样本数必须为非负整数，实际为 {n_samples!r}"
            )
        normalized.append((float(ts), int(n_samples)))
    return normalized


def _backfill_annotation_spans(
    power_steps,
    num_samples,
    window=None,
    tx_blocks=None,
    *,
    emission_spans=None,
    sample_rate=None,
    energy_ratio_fn=None,
):
    """按实际总样本数与各档 ts 计算/夹取 annotation sample_start/sample_count。

    输入: 功率档+实际样本数+窗口+可选发射窗块到达序素材+可选各档发射区间（仅关键字：
    emission_spans、sample_rate、energy_ratio_fn，R188） / 输出: annotations 列表 /
    错误: 非有限/负值→ValueError。

    映射口径（R106+N3+F1）：
    - **块到达序映射**（tx_blocks 在场，N3 走查修复——生产路 record_run_streams
      传发射窗块清单）：样本轴真值=块到达序（发射窗块在文件头，窗后噪声块在尾，
      样本轴不是窗时间的均匀轴）。各档 ts 定位到**首个拉取 ts ≥ 档 ts 的窗块**
      （无则窗区末端），起点=该块之前的累计样本数；档跨度取下一档定位起点（末档
      取窗区样本总数 W），count=end−start；档事件先于首块拉取属常态（事件盖戳在
      档下发时刻、首块拉取在其后）→ 贴首块起点（0）。窗区末端=W，**窗后噪声块
      不参与**（标注不被推到文件尾噪声区）。窗外语义：档 ts 晚于末窗块拉取时刻
      → count=0+no_overlap（该档信号未入录音）；早于窗口起点不再判窗外（贴首块）。
      **首档回贴窗首（F1 走查环 3 修复）**：首档（最早档）未越窗时其定位起点
      强制回贴 0——窗首前置块（首个档事件前拉取：distance R127 装配期 tick 的
      发射信号块、B210 采集线程装配期块）此前定位到其后第一块，窗首信号区无
      任何标注覆盖（F1 实证：distance 录音信号在 [0,4096)、三档标注全落窗区
      末端底噪区）。前置窗块归属首档（无更早档可归属，首档是最近真值）；首档
      越窗（no_overlap）不回贴——窗内容先于全部档事件、无可归属档，保持
      W 起点+count=0 如实标注。
    - **线性映射**（tx_blocks 缺省/空，直接 API 调用行为不变）：窗口首末 ts 线性
      映射到 [0, num_samples]——sample_start = round((ts - start_ts) /
      (end_ts - start_ts) * num_samples)；每档跨度取下一档 ts（末档取窗口 end）
      映射后的样本号为末端；ts 落窗口外（早于 start_ts 或晚于 end_ts）时该档
      count=0、起点照夹取，并附 'jam:annotation_status': 'no_overlap'。

    两种口径共同：起止均夹进 [0, num_samples]，被夹取的标注附
    'jam:annotation_clamped'（保留条目，消费者可辨识）；count=0 且窗外的档保留
    条目附 no_overlap（消费者可辨识无重叠档）。

    无窗口（缺/字段不全/非数值/end≤start）、无功率档或 num_samples≤0 → []；
    功率档非序列/条目非 dict、ts 非有限数值、tx_blocks 形状坏 → ValueError
    （不静默造标注）。

    发射区间覆盖（R188，B109；三个仅关键字入参缺省即不走，行为与返回逐字不变）：
    emission_spans＝{档序号: {"tx_start_ts", "tx_stop_ts"}}（主机单调毫秒，取自带档序号
    的 judge_window 事件；tx_stop_ts 为 None＝发射未确认停止）。给了就先把上面的旧法
    照旧算一遍，再**按档序号**逐档覆盖：第 level_index 条标注对 emission_spans[level_index]。
    前提——对齐只认列表下标＝档序号：回填结果是按档时间升序的列表，阶梯按档序号依次
    执行，所以下标即档序号；不走时间戳匹配。每档先用 energy_ratio=1.0 调
    annotation_span_from_tx 得到跨度，再由 energy_ratio_fn(sample_start, sample_count)
    量该跨度的窗内信号占比，量到了再调一次 annotation_span_from_tx 得最终四键并入
    标注：core:sample_start／core:sample_count 覆盖旧值，jam:annotation_quality／
    jam:energy_ratio 新增；换算原点＝window["start_ts"]。量不到占比（没有占比函数、
    函数返回 None、或读数时抛 OSError／ValueError）→ jam:energy_ratio=null、
    jam:annotation_quality="low"（量不到就不声称窗内有信号），不加状态键。
    终点的取法：tx_stop_ts 已登记就用它——但发射起点已到窗口终点（含恰在终点）时
    录音里没有这一档的信号，以起点为终点，零跨度；tx_stop_ts 为 None（发射未确认
    停止）时终点取 window["end_ts"]、质量强制 "low"、另标 jam:annotation_status=
    "tx_stop_unconfirmed"。覆盖时先清掉旧法留下的 jam:annotation_clamped／
    jam:annotation_status，再按新结果判状态键：算出的 sample_count 为 0 →
    jam:annotation_status="no_overlap"（沿旧法词汇，消费方认得）；零跨度与"发射未
    确认停止"同时成立（起点已到窗口终点）时记 no_overlap——它的优先级在前，质量仍是
    low。跳过不改的档：档序号为负或超出标注条数、tx_start_ts 为 None（沿旧法）。
    emission_spans 为 None 或空 dict → 旧法结果原样返回（直接 API 调用与 sim／replay 录音
    逐字不变）；其余非 dict（list、str、数值、False 等，不论真假）→ ValueError，与"键不是
    int、条目不是 dict、发射起止或 sample_rate 不合格"同列（都不静默造标注）。这项判定
    只在有功率档、有样本、窗口有效时才做——上面几支提前返回 [] 的情形读不到它。本层不
    夹取到录音长度——越出实录样本域仍归 write_sigmf_recording 的既有夹取逻辑。
    """
    if power_steps is None:
        return []
    if not isinstance(power_steps, (list, tuple)):
        raise ValueError(
            f"power_steps 必须为 list，实际为 {type(power_steps).__name__}"
        )
    if not power_steps:
        return []
    if isinstance(num_samples, bool) or not _is_finite_real(num_samples):
        raise ValueError(
            f"num_samples 必须为有限数值，实际为 {num_samples!r}"
        )
    total_samples = int(num_samples)
    if total_samples <= 0:
        return []

    if not isinstance(window, dict):
        return []
    start_ts = window.get("start_ts")
    end_ts = window.get("end_ts")
    if not (_is_finite_real(start_ts) and _is_finite_real(end_ts)):
        return []
    if not end_ts > start_ts:
        return []

    # N3：tx_blocks 在场（非空）→ 块到达序映射；缺省/空 → 既有线性口径不变。
    tx_blocks_norm = _normalize_tx_blocks(tx_blocks) if tx_blocks else None

    entries: list[tuple[float, dict]] = []
    for step in power_steps:
        if not isinstance(step, dict):
            raise ValueError(
                f"power_steps 条目必须为 dict，实际为 {type(step).__name__}"
            )
        ts = step.get("ts")
        if not _is_finite_real(ts):
            raise ValueError(
                f"power_steps 条目的 ts 必须为有限数值，实际为 {ts!r}"
            )
        entries.append((float(ts), step))
    entries.sort(key=lambda entry: entry[0])

    if tx_blocks_norm:
        offsets = [0]
        for _, n_samples in tx_blocks_norm:
            offsets.append(offsets[-1] + n_samples)
        window_samples = offsets[-1]  # 窗区样本总数 W（窗后噪声块不参与）
        last_block_ts = tx_blocks_norm[-1][0]

        def _locate(ts: float) -> int:
            # 首个拉取 ts ≥ 档 ts 的窗块序号（块到达序=样本轴真值）；无 → W。
            for index, (block_ts, _) in enumerate(tx_blocks_norm):
                if block_ts >= ts:
                    return offsets[index]
            return window_samples

        raw_starts = [_locate(ts) for ts, _ in entries]
        default_end = window_samples
        is_outside = lambda ts: ts > last_block_ts  # noqa: E731 - 局部口径谓词
        # F1（走查环 3）首档回贴窗首：首档未越窗时起点强制 0——首个档事件前拉取
        # 的窗首前置块（distance 装配期 tick 的发射信号块等）此前定位不到任何档，
        # 窗首信号区无标注覆盖（F1 实证）。首档越窗（no_overlap）不回贴（见 docstring）。
        # 缺陷本为时序依赖（事件 ts=int(ms) 截断 vs 块 ts=float ms：装配 tick 与首
        # 事件盖戳同整数毫秒时首档自然贴 0 侥幸正确）——回贴使其确定性成立。
        if raw_starts and not is_outside(entries[0][0]):
            raw_starts[0] = 0
    else:
        span = float(end_ts) - float(start_ts)
        raw_starts = []
        for ts, _ in entries:
            raw = (ts - float(start_ts)) / span * total_samples
            if not math.isfinite(raw):
                raw = float(total_samples) if raw > 0 else float(-total_samples)
            raw_starts.append(int(round(raw)))
        default_end = total_samples
        is_outside = lambda ts: ts < float(start_ts) or ts > float(end_ts)  # noqa: E731

    annotations = []
    for index, ((ts, step), raw_start) in enumerate(zip(entries, raw_starts)):
        raw_end = raw_starts[index + 1] if index + 1 < len(raw_starts) else default_end
        sample_start = min(max(raw_start, 0), total_samples)
        sample_end = min(max(raw_end, 0), total_samples)
        outside = is_outside(ts)
        sample_count = 0 if outside else max(0, sample_end - sample_start)
        annotation = _span_annotation(step, sample_start, sample_count)
        if outside:
            annotation["jam:annotation_status"] = "no_overlap"
        elif sample_start != raw_start or sample_end != raw_end:
            # R106：原始跨度越出录制域被夹取时如实标注（上层 _clamp_annotations
            # 只看得见已夹值，无法再判越界——标记必须在本层产生）。
            annotation["jam:annotation_clamped"] = True
        annotations.append(annotation)

    # R188（B109）：facts 带各档发射区间（emission_spans 非空）→ 按**档序号**逐档覆盖上面
    # 旧法算出的跨度；None 或空 dict → 旧法结果原样返回（直接 API 调用、sim／replay 录音逐字
    # 不变）。其余非 dict 不论真假一律拒：docstring 写的是"非 dict → ValueError（不静默）"，
    # 只判真假会让 []、0、''、False 这类调用方形状错静默走旧法、造出一副看似正常的标注。
    if emission_spans is None:
        return annotations
    if not isinstance(emission_spans, dict):
        raise ValueError(
            f"emission_spans 必须为 dict（档序号→发射区间），实际为 {type(emission_spans).__name__}"
        )
    if not emission_spans:
        return annotations

    for level_index, span in emission_spans.items():
        if isinstance(level_index, bool) or not isinstance(level_index, int):
            raise ValueError(
                f"emission_spans 的键必须为档序号（非负 int），实际为 {level_index!r}"
            )
        if not isinstance(span, dict):
            raise ValueError(
                f"emission_spans[{level_index}] 必须为 dict（{{tx_start_ts, tx_stop_ts}}），"
                f"实际为 {type(span).__name__}"
            )
        if not 0 <= level_index < len(annotations):
            continue  # 档序号超出标注条数：没有可覆盖的标注
        tx_start_ts = span.get("tx_start_ts")
        if tx_start_ts is None:
            continue  # 该档没有发射起点：沿旧法
        tx_stop_ts = span.get("tx_stop_ts")
        tx_stop_unconfirmed = tx_stop_ts is None
        # 发射起点已到窗口终点（含恰在终点）→ 录音里没有这一档的信号：以起点为终点，零跨度。
        # 只在终点说得通时才这样替换（终点不早于起点）——终点早于起点是坏数据，留给下面的
        # 换算按参数名拒。发射未确认停止时终点取窗口终点；起点已到窗口终点的话同样落进前一支。
        # 起点本身不合格时不在这里比较，同样交给下面的换算按参数名拒。
        start_is_sane = _is_finite_real(tx_start_ts)
        starts_at_window_end = start_is_sane and tx_start_ts >= end_ts
        stop_is_sane = tx_stop_unconfirmed or (
            start_is_sane and _is_finite_real(tx_stop_ts) and tx_stop_ts >= tx_start_ts
        )
        if starts_at_window_end and stop_is_sane:
            tx_stop_ts = tx_start_ts
        elif tx_stop_unconfirmed:
            tx_stop_ts = end_ts
        try:
            # 先按占比 1.0 取跨度（起点／计数与占比无关），供 energy_ratio_fn 量占比。
            first = annotation_span_from_tx(tx_start_ts, tx_stop_ts, start_ts, sample_rate, 1.0)
        except ValueError as exc:
            raise ValueError(
                f"emission_spans[{level_index}] 的发射区间换算失败：{exc}"
            ) from exc
        # 占比：量到了是 0–1 的数；量不到（没有占比函数、函数返回 None、或读数时抛
        # OSError／ValueError）就是 None——量不到就不声称窗内有信号，下面记 null＋low。
        energy_ratio = None  # 量不到就是 None
        if energy_ratio_fn is not None:
            try:
                energy_ratio = energy_ratio_fn(
                    first["core:sample_start"], first["core:sample_count"]
                )
            except (OSError, ValueError):
                energy_ratio = None
        if energy_ratio is None:
            final = {
                "core:sample_start": first["core:sample_start"],
                "core:sample_count": first["core:sample_count"],
                "jam:annotation_quality": "low",
                "jam:energy_ratio": None,
            }
        else:
            final = annotation_span_from_tx(
                tx_start_ts, tx_stop_ts, start_ts, sample_rate, energy_ratio
            )
        annotation = annotations[level_index]
        annotation["core:sample_start"] = final["core:sample_start"]
        annotation["core:sample_count"] = final["core:sample_count"]
        # 旧法留下的状态键先清掉，再按新结果判——不留过期的 clamped／no_overlap。
        annotation.pop("jam:annotation_clamped", None)
        annotation.pop("jam:annotation_status", None)
        annotation["jam:annotation_quality"] = final["jam:annotation_quality"]
        annotation["jam:energy_ratio"] = final["jam:energy_ratio"]
        if final["core:sample_count"] == 0:
            annotation["jam:annotation_status"] = "no_overlap"
        elif tx_stop_unconfirmed:
            annotation["jam:annotation_status"] = "tx_stop_unconfirmed"
        if tx_stop_unconfirmed:
            # 终点是推定的（窗口终点），不是登记的发射终点：质量一律 low，不静默。
            annotation["jam:annotation_quality"] = "low"
    return annotations
