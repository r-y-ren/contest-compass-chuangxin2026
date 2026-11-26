"""零发射·只听：按平台同款（start_serial_line_reader＋serial_queue_lines 读线程）持续读 N 秒后干净关闭（join）。"""
import os
import sys
import time

fn_work = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../..", "fn_work"))
os.chdir(fn_work)
sys.path.insert(0, fn_work)
from src.shared.start_serial_line_reader import serial_queue_lines, start_serial_line_reader

port, seconds = sys.argv[1], float(sys.argv[2])
handle = start_serial_line_reader({"port": port, "baud": 115200})
stream = serial_queue_lines(handle, timeout_s=0.05)
t0 = time.monotonic()
n = 0
while time.monotonic() - t0 < seconds:
    try:
        next(stream)
        n += 1
    except StopIteration:
        pass
handle["join"]()
print(f"读到 {n} 行 / {seconds:.0f} 秒；已 join 关闭 | {time.strftime('%T')}", flush=True)
