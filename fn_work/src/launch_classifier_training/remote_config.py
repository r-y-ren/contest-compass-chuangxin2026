"""AI 远程训练配置读写与连通性探测（供操控台 /pages/ai remote 配置与教程引导使用）。"""
from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess

__all__ = [
    "DEFAULT_REMOTE_CONFIG",
    "REMOTE_CONFIG_FILENAME",
    "apply_remote_defaults",
    "load_remote_config",
    "probe_remote_config",
    "save_remote_config",
    "validate_remote_config",
]

REMOTE_CONFIG_FILENAME = ".remote_train_config.json"

DEFAULT_REMOTE_CONFIG = {
    "mode": "remote-compute",  # "remote-compute" | "ssh"
    "cli_path": "remote-compute",
    "ssh_host": "",
    "ssh_port": 22,
    "ssh_user": "",
    "workdir": "",
    "python_bin": "python3",
    "entrypoint": "seven_cls.train",
    "nfft": 256,
    "min_samples": 20,
}

_MODES = ("remote-compute", "ssh")


def _int_in_range(name: str, value: object, lo: int, hi: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        try:
            if isinstance(value, bool) or isinstance(value, float):
                raise ValueError
            value = int(str(value).strip())
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{name} 必须为整数，实际: {value!r}") from exc
    if not (lo <= value <= hi):
        raise ValueError(f"{name} 超出合法范围 [{lo}, {hi}]: {value}")
    return value


def validate_remote_config(raw: object) -> dict:
    """校验并规范化远程训练配置（缺省补全；非法值抛 ValueError）。"""
    if not isinstance(raw, dict):
        raise ValueError(f"远程配置必须为 dict，实际: {type(raw).__name__}")
    merged = dict(DEFAULT_REMOTE_CONFIG)
    for key in DEFAULT_REMOTE_CONFIG:
        if key in raw and raw[key] is not None:
            merged[key] = raw[key]

    mode = str(merged["mode"]).strip()
    if mode not in _MODES:
        raise ValueError(f"mode 必须为 {_MODES} 之一，实际: {mode!r}")
    merged["mode"] = mode

    for str_key in ("cli_path", "ssh_host", "ssh_user", "workdir", "python_bin", "entrypoint"):
        val = merged[str_key]
        if not isinstance(val, str):
            raise ValueError(f"{str_key} 必须为 str，实际: {type(val).__name__}")
        merged[str_key] = val.strip()

    if not merged["cli_path"]:
        merged["cli_path"] = "remote-compute"
    if not merged["python_bin"]:
        merged["python_bin"] = "python3"
    if not merged["entrypoint"]:
        merged["entrypoint"] = "seven_cls.train"

    merged["ssh_port"] = _int_in_range("ssh_port", merged["ssh_port"], 1, 65535)
    merged["nfft"] = _int_in_range("nfft", merged["nfft"], 8, 65536)
    merged["min_samples"] = _int_in_range("min_samples", merged["min_samples"], 2, 100000)
    return merged


def _config_path(runs_root: str) -> str:
    return os.path.join(runs_root, REMOTE_CONFIG_FILENAME)


def load_remote_config(runs_root: str) -> dict:
    """读取已保存的远程配置；未保存或损坏则回退缺省值。"""
    path = _config_path(runs_root)
    if not os.path.isfile(path):
        return dict(DEFAULT_REMOTE_CONFIG)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return validate_remote_config(data)
    except (OSError, ValueError):
        return dict(DEFAULT_REMOTE_CONFIG)


def save_remote_config(runs_root: str, raw: dict) -> dict:
    """校验并保存远程配置到 runs_root/.remote_train_config.json。"""
    cfg = validate_remote_config(raw)
    os.makedirs(runs_root, exist_ok=True)
    with open(_config_path(runs_root), "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, ensure_ascii=False, indent=2)
    return cfg


def apply_remote_defaults(hp: dict, cfg: dict) -> dict:
    """将已保存的远程超参与连接信息补全进 hyperparams（调用方显式键值优先）。"""
    out = dict(hp)
    out.setdefault("entrypoint", cfg["entrypoint"])
    out.setdefault("nfft", cfg["nfft"])
    out.setdefault("min_samples", cfg["min_samples"])
    out.setdefault("remote_mode", cfg["mode"])
    out.setdefault("remote_cli_path", cfg["cli_path"])
    if cfg["ssh_host"]:
        out.setdefault("remote_host", cfg["ssh_host"])
        out.setdefault("remote_port", cfg["ssh_port"])
    if cfg["ssh_user"]:
        out.setdefault("remote_user", cfg["ssh_user"])
    if cfg["workdir"]:
        out.setdefault("remote_workdir", cfg["workdir"])
    if cfg["python_bin"]:
        out.setdefault("remote_python", cfg["python_bin"])
    return out


def probe_remote_config(cfg: dict) -> dict:
    """只读探测 remote-compute CLI 与（若填写）SSH 远程算力机连通性。"""
    norm = validate_remote_config(cfg)
    cli = norm["cli_path"]
    cli_exe = shutil.which(cli)
    cli_ok = False
    cli_msg = "未在 PATH 找到命令 " + cli
    if cli_exe or os.path.isfile(cli):
        target = cli_exe or cli
        try:
            proc = subprocess.run(
                [target, "--version"],
                capture_output=True,
                text=True,
                timeout=5.0,
            )
            if proc.returncode == 0:
                cli_ok = True
                ver = (proc.stdout or proc.stderr or "ok").strip().splitlines()[0]
                cli_msg = f"可用 ({target}: {ver})"
            else:
                cli_msg = f"存在但 --version 返回码 {proc.returncode}"
        except (OSError, subprocess.SubprocessError) as exc:
            cli_msg = f"执行失败: {exc}"

    ssh_ok = False
    ssh_msg = "未填写 SSH 主机"
    if norm["ssh_host"]:
        ssh_bin = shutil.which("ssh")
        if not ssh_bin:
            ssh_msg = "本机缺少 ssh 客户端"
        else:
            dest = f"{norm['ssh_user']}@{norm['ssh_host']}" if norm["ssh_user"] else norm["ssh_host"]
            remote_cmd = f"{shlex.quote(norm['python_bin'])} --version"
            if norm["workdir"]:
                remote_cmd = f"test -d {shlex.quote(norm['workdir'])} && {remote_cmd}"
            try:
                proc = subprocess.run(
                    [
                        ssh_bin,
                        "-p",
                        str(norm["ssh_port"]),
                        "-o",
                        "BatchMode=yes",
                        "-o",
                        "ConnectTimeout=4",
                        dest,
                        remote_cmd,
                    ],
                    capture_output=True,
                    text=True,
                    timeout=6.0,
                )
                if proc.returncode == 0:
                    ssh_ok = True
                    out_line = (proc.stdout or "").strip().splitlines()
                    ssh_msg = f"免密连通 ({dest}: {out_line[0] if out_line else 'ok'})"
                else:
                    err = (proc.stderr or "").strip().splitlines()
                    ssh_msg = f"连通失败 (rc={proc.returncode}: {err[-1] if err else '请检查免密密钥或目录'})"
            except (OSError, subprocess.SubprocessError) as exc:
                ssh_msg = f"探测异常: {exc}"

    ok = cli_ok if norm["mode"] == "remote-compute" else ssh_ok
    return {
        "ok": ok,
        "mode": norm["mode"],
        "cli": {"available": cli_ok, "detail": cli_msg},
        "ssh": {"available": ssh_ok, "detail": ssh_msg},
        "note": (
            "remote 派发就绪"
            if cli_ok
            else (
                "SSH 已连通；注意当前真派发协议仍要求本机可执行 remote-compute 命令（可改用 local 本机秒级训练，或按下方教程安装/桥接 remote-compute）"
                if ssh_ok
                else "未检测到 remote-compute——若仅本机测试建议执行地选 local（免配置、数秒完成）"
            )
        ),
    }
