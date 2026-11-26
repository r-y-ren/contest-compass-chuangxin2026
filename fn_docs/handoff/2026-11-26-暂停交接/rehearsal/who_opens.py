"""谁在开串口：给每次 open 记调用栈（函数名:行号），并记每次 open 之后前 2.5 秒的原始到达（字节块）。零发射（sim 后端）。"""
import contextlib
import io
import os
import re
import sys
import threading
import time
import traceback

fn_work = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../..", "fn_work"))
os.chdir(fn_work)
sys.path.insert(0, fn_work)
import serial

log = []
T0 = time.monotonic()
_Orig = serial.Serial


class TracedSerial(_Orig):
    def open(self):
        stack = [f"{os.path.basename(fr.filename)}:{fr.lineno}:{fr.name}" for fr in traceback.extract_stack()[-9:-1]]
        log.append((round(time.monotonic() - T0, 3), "OPEN", self.port, " ← ".join(stack[-5:])))
        rc = super().open()
        log.append((round(time.monotonic() - T0, 3), "OPENED", self.port, f"rts={self.rts} dtr={self.dtr}"))
        return rc

    def close(self):
        was_open = self.is_open
        rc = super().close()
        log.append((round(time.monotonic() - T0, 3), "CLOSE", self.port, f"was_open={was_open} now_open={self.is_open}"))
        return rc

    def read(self, size=1):
        data = super().read(size)
        if data:
            now = round(time.monotonic() - T0, 3)
            recent = [e for e in log if e[1] == "BYTES"]
            if len(recent) < 6:
                preview = data[:70].decode("utf-8", "replace").replace("\r", "").replace("\n", "⏎")
                log.append((now, "BYTES", self.port, f"{len(data)}B @{now}: {preview}"))
        return data


serial.Serial = TracedSerial
from src.run_demo.run_demo import run_demo

buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    rc = run_demo([sys.argv[1], "--backend", "sim", "--no-ledger"])
print("rc", rc, "|", [ln for ln in buf.getvalue().splitlines() if "run_dir=" in ln][:1])
for t, kind, port, detail in log:
    if kind == "BYTES":
        continue
    print(f"{t:7.3f} {kind:6} {port} {detail[:330]}")
print("--- 原始到达（每次 open 后前 5 块）")
for t, kind, port, detail in log:
    if kind == "BYTES":
        print(f"{t:7.3f} {detail[:150]}")
