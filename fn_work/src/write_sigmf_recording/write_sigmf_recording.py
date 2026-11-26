"""SigMF v1.2 IQ 归档（磁盘预检→分块 cf32_le 写→自动标注 meta→完整性校验）——重写规约与签名意图详见 fn_docs/responsibility.md。

落地口径（R27，调用方 record_run_streams 录制路，录原始 IQ 非统计谱）：

- 磁盘预检：任何字节落盘前 shutil.disk_usage 查目标盘剩余空间；样本总数
  事先未知（无法按 n_samples×8 预估需求），以固定阈值 200MB 代——剩余
  < 200MB → StorageError 附路径与剩余/阈值两数。本函数不负责停发射：
  抛出即调用方责任（R27 停发射语义在 record_run_streams）；
- 磁盘复查：每写满 64 块复查一次 disk_usage，剩余 < 50MB → StorageError
  提前抛（比写到 ENOSPC 中途爆掉友好；复查阈低于预检阈——录制途中已付出的
  空间沉没，只需保证下一批块有处可写）；
- 孤儿清理：数据写/完整性校验/meta 写任一环节失败（ValueError/StorageError
  异常路径）→ 尽力 os.remove 半截 .sigmf-data 与 .sigmf-meta（remove 失败
  仅吞不掩盖原异常）——异常返回统一不留孤儿录制对（正常返回的成对文件是
  产物非孤儿）；数据落盘之后的两个收尾环节同样在保护内——标注回填遇到
  发射区间形状坏（ValueError）、逐档 KPI 并入遇到 judge_windows 形状坏
  （TypeError）都先清理再原样上抛；
- 数据写：run_dir 下 recordings/ 目录落 <run_id 消毒串>.sigmf-data，
  cf32_le 编码（每样本 8 字节 = float32 实部/虚部交错小端；numpy
  ascontiguousarray→view('<f4')→tobytes 转字节），块迭代逐块 flush；
- 块形状：块非 dict、或缺 'samples' 键 → ValueError（附块索引，选拒）；
  samples 非 ndarray/list 等不可迭代 → 同 ValueError；
- 非法样本：samples 元素非 complex（float/int/str/None/bool；Python
  complex 与 numpy 复数标量均算合法）→ 写 0+0j 占位并计数，不拒录——
  总数标注进 meta global 'jam:invalid_samples'（选计数标注）；
- 空块/空流合法：空录制 0 样本（data 0 字节 + meta core:num_samples=0）；
- meta：facts 先经 annotate_truth_labels 干跑（非法 facts → ValueError
  先于任何数据落盘——含 sample_rate ≤0/NaN、freq_hz 负值的域校验），数据写
  完后在其 global 更新 core:num_samples 并校验 core:datatype == 'cf32_le'
  （不符 → StorageError），JSON 写同名 .sigmf-meta（与 .sigmf-data 同目录
  同 stem 成对）；
- 标注截取：annotations 的 sample_start+count 超出实录 num_samples →
  截取到录制域内（start 夹 min(start, num)，count 夹 num-start），被截
  的标注附 'jam:annotation_clamped': true（档窗口长于实际录制是编排层
  常态——录制 tick 数由采集进度决定，非标注窗决定）；
- 标注跨度按发射起止（R188，B109）：真机录音（facts.backend 为 b210）且 facts
  带各档发射区间（emission_spans）时，各档跨度改由发射区间经采集钟换算
  （_backfill_annotation_spans → annotation_span_from_tx），并标
  jam:annotation_quality／jam:energy_ratio（占比取自刚落盘的 IQ，shared
  annotation_energy_ratio；读不回来量不到 → jam:energy_ratio=null、质量 low）；
  sim／replay 录音与没有发射区间的情形沿旧法；
- 逐档 KPI 入标注（R189，B109）：夹取之后把各档 judge_window 的逐格数字按档序号
  并入第 k 条标注（attach_kpi_to_annotations；来源取 facts.kpi_source）——第 k 条
  标注只接档序号为 k 的格，没有同号格的标注不写 KPI 键；
- 完整性：数据写毕核对「write 返回的实际写入字节计数」与「盘上文件
  大小」均等于 num_samples×8，任一不符 → StorageError（截断/超长双向，
  附路径与两数）；
- 写失败：open/mkdir/写/取大小任一 OSError → StorageError 附路径与原因；
- 返回 {'data_path','meta_path','num_samples','bytes_written'}；
  ctx 缺 run_dir/facts（键缺、值为 None、run_dir 空串）→ ValueError。
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
from numbers import Real

import numpy as np

from .annotate_truth_labels import _backfill_annotation_spans, annotate_truth_labels
from .attach_kpi_to_annotations import attach_kpi_to_annotations
from src.shared.annotation_energy_ratio import annotation_energy_ratio

__all__ = ["StorageError", "write_sigmf_recording"]

#: 磁盘预检固定阈值（样本总数未知，以 200MB 固定阈值代预估需求）。
_MIN_FREE_BYTES = 200 * 1024 * 1024

#: 磁盘复查：每写满此块数复查一次剩余空间（长录制中途蒸发检测）。
_RECHECK_INTERVAL_BLOCKS = 64

#: 复查阈：剩余 < 50MB → StorageError 提前抛（低于预检阈——已写空间沉没）。
_MIN_FREE_BYTES_RECHECK = 50 * 1024 * 1024

#: cf32_le：每样本 8 字节（float32 实部+虚部交错、小端）。
_BYTES_PER_SAMPLE = 8
_CF32 = np.dtype("<c8")
_F32 = np.dtype("<f4")
_DATATYPE = "cf32_le"


class StorageError(Exception):
    """SigMF 录制落盘失败：磁盘不足/写失败/完整性不符（附路径与原因）。

    本异常不含停发射动作——捕获方（record_run_streams）负责先停发射再善后。
    """


def _existing_ancestor(path: str) -> str:
    """目标路径最深的已存在祖先目录（disk_usage 只接受存在的路径）。"""
    probe = os.path.abspath(path)
    while not os.path.isdir(probe):
        parent = os.path.dirname(probe)
        if parent == probe:  # 到根仍未命中（被文件挡住的路径）
            return probe
        probe = parent
    return probe


def _ensure_disk_free(recordings_dir: str, min_free_bytes: int, label: str) -> None:
    """剩余空间守门：disk_usage 查剩余 < min_free_bytes → StorageError（附探测点、剩余与阈值）。"""
    probe = _existing_ancestor(recordings_dir)
    try:
        free = shutil.disk_usage(probe).free
    except OSError as exc:
        raise StorageError(f"磁盘预检失败 {probe}: {exc}") from exc
    if free < min_free_bytes:
        raise StorageError(
            f"磁盘剩余空间不足：{probe} 剩 {free} 字节 < 阈值 {min_free_bytes}"
            f" 字节（{label}），拒录 {recordings_dir}"
        )


def _check_disk(recordings_dir: str) -> None:
    """磁盘预检（落盘前）：剩余 < 200MB → StorageError。"""
    _ensure_disk_free(recordings_dir, _MIN_FREE_BYTES, "200MB")


def _cleanup_partial(data_path: str, meta_path: str, recordings_dir: str) -> None:
    """异常路径孤儿清理：尽力删半截 .sigmf-data/.sigmf-meta（B12 低#4）。

    os.remove/rmdir 均尽力而为——失败（目录已被外部删除/权限等）仅吞，绝不
    在清理路径再抛新异常掩盖原异常；recordings/ 删空后一并移除（无残留目录）。
    """
    for path in (data_path, meta_path):
        try:
            os.remove(path)
        except OSError:
            pass
    try:
        os.rmdir(recordings_dir)  # 仅当已空才成功——正常成对文件在场时天然无效
    except OSError:
        pass


def _clamp_annotations(meta: dict, num_samples: int) -> None:
    """标注域截取（B12 低#6）：annotations 起/计数超出实录样本数→夹进 [0, num_samples]。

    start 夹 min(start, num)，count 夹 num-start；被截的标注附
    'jam:annotation_clamped': true（未动的标注不加键——消费者可据此辨识降级）。
    """
    for annotation in meta.get("annotations") or []:
        if not isinstance(annotation, dict):
            continue
        start = annotation.get("core:sample_start", 0)
        count = annotation.get("core:sample_count", 0)
        clamped_start = min(start, num_samples)
        clamped_count = min(count, num_samples - clamped_start)
        if clamped_start != start or clamped_count != count:
            annotation["core:sample_start"] = clamped_start
            annotation["core:sample_count"] = clamped_count
            annotation["jam:annotation_clamped"] = True


def _is_complex_sample(value) -> bool:
    """样本元素合法性：Python complex 或 numpy 复数标量（np.complex64/128…）。"""
    return isinstance(value, complex) or isinstance(value, np.complexfloating)


def _finite_ts(value) -> bool:
    """块 ts/窗口端点合法性：有限实数（bool 不算数值）。"""
    return (
        isinstance(value, Real)
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _recording_window(first_ts, last_ts, facts: dict):
    """有效录制窗口：实际首末块 ts（end>start）优先，实际缺时才回退 facts['window']。

    实际窗口把样本域锚到真实录制时间轴（首块到末块），各档 ts 相对它换算才有
    物理含义；facts 窗口是计划窗，仅在块无 ts（直接 API 调用）时作兜底。
    """
    if _finite_ts(first_ts) and _finite_ts(last_ts) and last_ts > first_ts:
        return {"start_ts": first_ts, "end_ts": last_ts}
    window = facts.get("window") if isinstance(facts, dict) else None
    if isinstance(window, dict):
        start_ts = window.get("start_ts")
        end_ts = window.get("end_ts")
        if _finite_ts(start_ts) and _finite_ts(end_ts) and end_ts > start_ts:
            return {"start_ts": start_ts, "end_ts": end_ts}
    return None


def _energy_ratio_fn_from_file(data_path: str, sample_rate):
    """R188：从刚落盘的数据文件读回 IQ 的占比函数 energy_ratio_fn(sample_start, sample_count)。

    按本模块写数据的同一口径读回（cf32_le＝'<c8' 小端；np.memmap 只读——按需分页，
    不整段进内存），交给 shared 的 annotation_energy_ratio：生产路径与能量门复核脚本
    共用这一个定义。读不回来（文件缺失、空文件、映射失败等 OSError／ValueError）→
    None：调用方按"量不到"记——jam:energy_ratio=null、质量 low，不因为量不了占比
    丢掉已落盘的录音，也不声称窗内有信号。
    """
    try:
        recorded = np.memmap(data_path, dtype=_CF32, mode="r")
    except (OSError, ValueError):
        return None

    def energy_ratio_fn(sample_start, sample_count):
        return annotation_energy_ratio(recorded, sample_start, sample_count, sample_rate)

    return energy_ratio_fn


def _enrich_power_steps(power_steps, facts: dict, original_annotations: list) -> list:
    """功率档补标注素材：style/power_db 取 facts；params 直接复制 annotate 原标注
    的 jam:params（同序一一对应，沿用其 stringified 序列化口径）。"""
    style = facts.get("style") if isinstance(facts, dict) else None
    enriched = []
    for index, step in enumerate(power_steps):
        item = dict(step) if isinstance(step, dict) else step
        if isinstance(item, dict):
            item["style"] = style
            item["power_db"] = item.get("target_db")
            original = (
                original_annotations[index]
                if index < len(original_annotations)
                and isinstance(original_annotations[index], dict)
                else {}
            )
            item["params"] = original.get("jam:params", {})
        enriched.append(item)
    return enriched


def _zero_span_annotations(enriched_steps: list) -> list:
    """无有效窗口时的每档标注：0 起 + 0 计数（保留档位真值，计数如实为零）。"""
    return [
        {
            "core:sample_start": 0,
            "core:sample_count": 0,
            "jam:style": step.get("style"),
            "jam:power_db": step.get("power_db"),
            "jam:params": step.get("params") or {},
        }
        for step in enriched_steps
        if isinstance(step, dict)
    ]


def _encode_samples(samples, block_index: int) -> tuple[bytes, int, int]:
    """单块 samples → (cf32_le 小端 payload, 样本数, 非法样本数)。

    合法元素直取复数值；非 complex 元素写 0+0j 占位并计数（选计数标注）。
    复数 dtype 的 ndarray 走零拷贝快路（ascontiguousarray+view）；其余
    （list/tuple/object 数组/float 数组等）逐元素甄别。samples 不可迭代 →
    ValueError（附块索引）。
    """
    if isinstance(samples, np.ndarray) and np.issubdtype(
        samples.dtype, np.complexfloating
    ):
        contiguous = np.ascontiguousarray(samples, dtype=_CF32)
        return contiguous.view(_F32).tobytes(), int(contiguous.size), 0

    if isinstance(samples, np.ndarray):
        items = samples.tolist()  # 非复数 dtype 数组：逐元素口径甄别
    else:
        try:
            items = list(samples)
        except TypeError:
            raise ValueError(
                f"iq_stream[{block_index}] samples 不可迭代"
                f"（须 list[complex]|ndarray），实际为 {type(samples).__name__}"
            ) from None

    values = np.zeros(len(items), dtype=_CF32)
    invalid = 0
    for i, item in enumerate(items):
        if _is_complex_sample(item):
            values[i] = item
        else:
            invalid += 1  # 非 complex → 0+0j 占位，计数标注进 meta
    return values.view(_F32).tobytes(), len(items), invalid


def _write_block(fileobj, samples, block_index: int) -> tuple[int, int, int]:
    """单块写入：编码→write（按实际返回计数）→flush，返回 (样本数, 非法数, 实写字节)。"""
    payload, n_samples, n_invalid = _encode_samples(samples, block_index)
    written = fileobj.write(payload)
    fileobj.flush()
    return n_samples, n_invalid, written


def _recording_stem(facts: dict) -> str:
    """facts.run_id → 文件名安全 stem（路径危险字符折叠为 '_'，空则 'recording'）。"""
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", str(facts.get("run_id") or ""))
    return safe.strip("._") or "recording"


def write_sigmf_recording(iq_stream, ctx: dict) -> dict:
    """SigMF v1.2 归档（磁盘预检/分块写/完整性校验）。

    输入: iq_stream 为块 dict 的可迭代序列（每块 {'samples': list[complex]|
    ndarray, 'ts'…}，ts 等余键忽略——录原始 IQ）；ctx 须含 'run_dir'
    （其下 recordings/ 落盘）与 'facts'（annotate_truth_labels 标注素材；可带
    R188／R189 的 emission_spans——{档序号: {tx_start_ts, tx_stop_ts}}，仅 backend
    为 b210 时生效、judge_windows——带档序号的 judge_window 事件列表、kpi_source
    ——nrf24／esp32／sim）。
    输出: {'data_path','meta_path','num_samples','bytes_written'}（路径为
    str，data/meta 同目录同 stem 成对）。
    错误: ctx 缺 run_dir/facts、块非 dict/缺 samples 键/samples 不可迭代、
    facts 形状非法 → ValueError；磁盘剩余 < 200MB（预检）或录制途中每 64 块
    复查 < 50MB、写失败（OSError）、datatype/完整性（num_samples×8 与实写及
    盘上大小任一不符，截断/超长双向）→ StorageError（附路径与原因；停发射是
    调用方责任）。异常返回统一清理半截 data/meta（不留孤儿录制对）；annotations
    超实录域自动夹取并附 jam:annotation_clamped。facts['emission_spans'] 形状坏
    同样 ValueError（数据已落盘，回填处清理半截 data）；facts['judge_windows'] 为非
    list 的真值 → TypeError 原样上抛（并入处同样清理半截录制对）。
    """
    if not isinstance(ctx, dict):
        raise ValueError(f"ctx 必须为 dict，实际为 {type(ctx).__name__}")
    run_dir_raw = ctx.get("run_dir")
    if run_dir_raw is None or not isinstance(run_dir_raw, (str, os.PathLike)):
        raise ValueError(
            f"ctx['run_dir'] 缺失或非路径（str|PathLike），实际为 {run_dir_raw!r}"
        )
    if not str(run_dir_raw).strip():
        raise ValueError("ctx['run_dir'] 为空路径，无法定位 recordings/ 落盘目录")
    if ctx.get("facts") is None:
        raise ValueError("ctx['facts'] 缺失（须为 annotate_truth_labels 标注素材 dict）")
    try:
        blocks = iter(iq_stream)
    except TypeError:
        raise ValueError(
            f"iq_stream 必须为块 dict 的可迭代序列，实际为 {type(iq_stream).__name__}"
        ) from None

    run_dir = str(run_dir_raw)
    recordings_dir = os.path.join(run_dir, "recordings")

    # ① 磁盘预检：先于任何写（含目录创建）。
    _check_disk(recordings_dir)

    # ③ 前置干跑：facts 非法 → ValueError 先于任何数据落盘；meta 结构留待收尾补数。
    meta = annotate_truth_labels(ctx["facts"])
    global_meta = meta.setdefault("global", {})
    if global_meta.get("core:datatype") != _DATATYPE:
        raise StorageError(
            "SigMF 元数据 datatype 校验不符：期望 "
            f"{_DATATYPE}，实际 {global_meta.get('core:datatype')!r}"
        )
    # R106 标注回填素材前置：档位 ts 域校验同样先于落盘（非有限 ts 是 facts
    # 错误，不能等数据写完才炸）；params 按 annotate 原标注同序复制（沿用其
    # stringified 序列化口径）。
    power_steps = ctx["facts"].get("power_steps") or []
    original_annotations = meta.get("annotations") or []
    enriched_steps = _enrich_power_steps(power_steps, ctx["facts"], original_annotations)
    for step in enriched_steps:
        if not isinstance(step, dict) or not _finite_ts(step.get("ts")):
            raise ValueError(
                "facts['power_steps'] 条目的 ts 必须为有限数值，实际为 "
                f"{step.get('ts') if isinstance(step, dict) else step!r}"
            )

    stem = _recording_stem(ctx["facts"])
    data_path = os.path.join(recordings_dir, stem + ".sigmf-data")
    meta_path = os.path.join(recordings_dir, stem + ".sigmf-meta")

    # N3（走查环2）发射窗块到达序素材：ctx['tx_window_ts']=窗内块拉取时刻清单
    # （record_run_streams._tx_window_ts 提取，到达序=文件头块序）。写入循环对
    # 前 len(tx_window_ts) 块记 (ts, 实写样本数) 对，交 _backfill_annotation_spans
    # 按块到达序回填标注（样本轴真值；缺省/空清单=回退线性口径，直接 API 调用
    # 行为不变）。非 list 形状→ValueError（ctx 形状错不静默降级）。
    tx_window_ts = ctx.get("tx_window_ts")
    if tx_window_ts is None:
        tx_window_ts = []
    elif not isinstance(tx_window_ts, (list, tuple)):
        raise ValueError(
            f"ctx['tx_window_ts'] 必须为 list，实际为 {type(tx_window_ts).__name__}"
        )
    for ts in tx_window_ts:
        if not _finite_ts(ts):
            raise ValueError(
                f"ctx['tx_window_ts'] 条目必须为有限数值 ts，实际为 {ts!r}"
            )
    tx_window_ts = [float(ts) for ts in tx_window_ts]

    # ② 流式写 .sigmf-data（cf32_le，逐块 flush）；异常路径（④孤儿清理）统一
    # 先 _cleanup_partial 删半截文件再重抛——正常返回的成对文件是产物非孤儿。
    num_samples = 0
    invalid_samples = 0
    bytes_written = 0
    first_block_ts = None
    last_block_ts = None
    # N3：窗内块 (ts, 样本数) 对——只收实际写入的前 len(tx_window_ts) 块
    # （发射窗前置块在流头，与 _tee_backend_stream 前置消费序一致）。
    tx_blocks: list = []
    try:
        os.makedirs(recordings_dir, exist_ok=True)
        with open(data_path, "wb") as data_file:
            blocks_since_recheck = 0
            for index, block in enumerate(blocks):
                if not isinstance(block, dict):
                    raise ValueError(
                        f"iq_stream[{index}] 必须为 dict（含 'samples' 键），"
                        f"实际为 {type(block).__name__}"
                    )
                if "samples" not in block:
                    raise ValueError(
                        f"iq_stream[{index}] 缺 'samples' 键（实际键为 "
                        f"{sorted(map(str, block))}），无法归档该 IQ 块"
                    )
                block_ts = block.get("ts")
                if _finite_ts(block_ts):  # R106：实际录制窗口锚点（首/末块 ts）
                    if first_block_ts is None:
                        first_block_ts = block_ts
                    last_block_ts = block_ts
                n_samples, n_invalid, written = _write_block(
                    data_file, block["samples"], index
                )
                if index < len(tx_window_ts):
                    # N3：前 K 块=发射窗前置块（清单序=到达序）——记录 (ts, 样本数)
                    # 对供标注块到达序回填；ts 取清单值（块自身 ts 已由提取层校验）。
                    tx_blocks.append((tx_window_ts[index], n_samples))
                num_samples += n_samples
                invalid_samples += n_invalid
                bytes_written += written
                # ⑤ 磁盘复查：每写满 64 块查一次剩余空间（长录制中途蒸发检测）。
                blocks_since_recheck += 1
                if blocks_since_recheck >= _RECHECK_INTERVAL_BLOCKS:
                    _ensure_disk_free(
                        recordings_dir, _MIN_FREE_BYTES_RECHECK, "50MB"
                    )
                    blocks_since_recheck = 0
    except (ValueError, StorageError):
        _cleanup_partial(data_path, meta_path, recordings_dir)
        raise
    except OSError as exc:
        _cleanup_partial(data_path, meta_path, recordings_dir)
        raise StorageError(f"SigMF 数据写失败 {data_path}: {exc}") from exc

    # ④ 完整性校验：实写字节与盘上大小均须等于 num_samples×8（截断/超长双向）；
    # 任一不符先清理半截 data 再抛（失败返回不留孤儿录制对）。
    expected_bytes = num_samples * _BYTES_PER_SAMPLE
    try:
        if bytes_written != expected_bytes:
            raise StorageError(
                f"SigMF 录制完整性不符 {data_path}：{num_samples} 样本应 "
                f"{expected_bytes} 字节，实际写入 {bytes_written} 字节（截断/短写）"
            )
        on_disk_bytes = os.path.getsize(data_path)
        if on_disk_bytes != expected_bytes:
            direction = "截断" if on_disk_bytes < expected_bytes else "超长"
            raise StorageError(
                f"SigMF 录制完整性不符（{direction}）{data_path}：应 "
                f"{expected_bytes} 字节，盘上 {on_disk_bytes} 字节"
            )
    except StorageError:
        _cleanup_partial(data_path, meta_path, recordings_dir)
        raise
    except OSError as exc:
        _cleanup_partial(data_path, meta_path, recordings_dir)
        raise StorageError(
            f"SigMF 录制完整性核对失败（读取数据文件大小）{data_path}: {exc}"
        ) from exc

    # ③ 收尾：更新 core:num_samples、标注非法样本计数、⑥标注域夹取（超窗
    # annotations 夹进实录样本域并附 jam:annotation_clamped），写 .sigmf-meta JSON。
    global_meta["core:num_samples"] = num_samples
    global_meta["jam:invalid_samples"] = invalid_samples
    # ⑦ R106 录制后标注回填：以实际首末块 ts 为窗口，把各档 ts 映射到实录样本域
    # 重算 sample_start/sample_count（末档至窗口末），替换计划窗标注后再统一夹取。
    # N3（走查环2）：发射窗块在场（tx_blocks 非空）时样本轴按**块到达序**回填
    # （窗内块在文件头，窗后噪声块不参与——旧线性口径在此布局下把标注推到噪声区）；
    # 缺省回退线性口径（直接 API 调用行为不变）。
    # 无档位事件 → 空标注 + no_steps；有档但无有效窗口 → 每档 0 起 0 计数 +
    # no_window（状态写在 global，消费者可明确区分降级的空标注）。
    if not enriched_steps:
        meta["annotations"] = []
        global_meta["jam:annotation_status"] = "no_steps"
    else:
        window = _recording_window(first_block_ts, last_block_ts, ctx["facts"])
        if window is None:
            meta["annotations"] = _zero_span_annotations(enriched_steps)
            global_meta["jam:annotation_status"] = "no_window"
        else:
            # R188（B109 接线波）：真机录音（facts.backend 为 b210）且 facts 带各档发射区间
            # 时走新法——_backfill_annotation_spans 仍先按上面的口径算一遍旧法，再按档序号
            # 用发射区间覆盖；换算原点取有效录制窗口的起点（首块到达时刻优先），占比由
            # 刚落盘的 IQ 量出（读不回来量不到：占比 null、质量 low）。其余后端与没有
            # 发射区间的情形一个键都不传——sim／replay 录音的标注沿旧法，逐字不变。
            facts = ctx["facts"]
            emission_spans = (
                facts.get("emission_spans") if facts.get("backend") == "b210" else None
            )
            emission_kwargs = {}
            # 门按“不是 None”放行（B109 批间门处置·主会话复核时改：原写 if emission_spans——
            # 假值非 dict 在这里会被静默当成“没有发射区间”走旧法）：空 dict 传进去仍走旧法，
            # 其余非 dict 由 _backfill_annotation_spans 拒收（ValueError），不留静默分支。
            if emission_spans is not None:
                emission_kwargs = {
                    "emission_spans": emission_spans,
                    "sample_rate": facts["sample_rate"],
                    "energy_ratio_fn": _energy_ratio_fn_from_file(
                        data_path, facts["sample_rate"]
                    ),
                }
            try:
                meta["annotations"] = _backfill_annotation_spans(
                    enriched_steps,
                    num_samples,
                    window,
                    tx_blocks=tx_blocks or None,
                    **emission_kwargs,
                )
            except ValueError:
                # 发射区间形状坏（facts 错误，不静默造标注）：数据已落盘，同样不留孤儿录制对。
                _cleanup_partial(data_path, meta_path, recordings_dir)
                raise
    _clamp_annotations(meta, num_samples)
    # R189（B109 接线波）：逐档 KPI 并入标注——按档序号把各档 judge_window 的逐格数字挂到
    # 第 k 条标注（夹取之后、写 meta 之前）；来源取 facts.kpi_source：nrf24／esp32 写数值，
    # sim 只写 jam:kpi_source=sim，None 或不认识的取值不写。只动 annotations，不加 global 键。
    try:
        meta["annotations"], _ = attach_kpi_to_annotations(
            meta["annotations"],
            ctx["facts"].get("judge_windows") or [],
            kpi_source=ctx["facts"].get("kpi_source"),
        )
    except TypeError:
        # 并入抛错（调用方自带 facts、judge_windows 是非 list 的真值）：数据已落盘，与上面
        # 回填处同样清理半截录制对——不留只有 .sigmf-data 的孤儿。
        _cleanup_partial(data_path, meta_path, recordings_dir)
        raise
    try:
        with open(meta_path, "w", encoding="utf-8") as meta_file:
            json.dump(meta, meta_file, ensure_ascii=False, indent=2)
            meta_file.write("\n")
    except OSError as exc:
        _cleanup_partial(data_path, meta_path, recordings_dir)
        raise StorageError(f"SigMF 元数据写失败 {meta_path}: {exc}") from exc

    return {
        "data_path": data_path,
        "meta_path": meta_path,
        "num_samples": num_samples,
        "bytes_written": bytes_written,
    }
