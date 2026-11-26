"""零发射预演·第一步：串口听窗判属（只听不发、不开 B210）。"""
import json
import os
import sys
import time

fn_work = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../..", "fn_work"))
os.chdir(fn_work)
sys.path.insert(0, fn_work)
import serial

opens = []
_Orig = serial.Serial


class CountingSerial(_Orig):
    def __init__(self, *args, **kwargs):
        opens.append({"t": round(time.monotonic(), 3), "port": args[0] if args else kwargs.get("port"),
                      "rts": kwargs.get("rts"), "dtr": kwargs.get("dtr")})
        super().__init__(*args, **kwargs)


serial.Serial = CountingSerial
from src.probe_serial_ports.probe_serial_ports import probe_serial_ports

t0 = time.monotonic()
print("date", time.strftime("%F %T"))
table = probe_serial_ports(read_timeout_s=15.0, max_lines=60)
print("耗时 s:", round(time.monotonic() - t0, 1), "｜串口打开次数:", len(opens), opens)
for row in table:
    shown = {k: row.get(k) for k in ("port", "link", "source", "status", "reason", "n_lines", "note") if k in row}
    print(json.dumps(shown, ensure_ascii=False))
    for key in ("lines", "sample_lines", "first_lines"):
        if isinstance(row.get(key), list) and row[key]:
            print("  样例行:", [str(x)[:90] for x in row[key][:4]])
    extra = {k: v for k, v in row.items() if k not in shown and k not in ("lines", "sample_lines", "first_lines")}
    if extra:
        print("  其余键:", json.dumps(extra, ensure_ascii=False)[:600])
