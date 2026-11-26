"""零发射·只听：开串口瞬间到达的字节是什么——按“上一次怎么关、关了多久”分情形记录 open 后前 1.2 秒的原始到达块。
用法: burst_exp.py <port> <情形>   情形: after_close_1s / after_close_30s / first"""
import sys
import threading
import time
import serial

port, mode = sys.argv[1], sys.argv[2]


def open_nonintrusive():
    ser = serial.Serial(baudrate=115200, bytesize=8, parity="N", stopbits=1, timeout=0.05)
    ser.port = port
    ser.rts = False
    ser.dtr = False
    ser.open()
    return ser


def capture(seconds, keep_reading=False):
    """open 后记录前 seconds 秒的到达块；keep_reading=True 时读完继续读到 3 秒再关（模拟平台流）。"""
    ser = open_nonintrusive()
    t0 = time.monotonic()
    chunks = []
    total = 0
    last_read = 0.0
    while True:
        now = time.monotonic() - t0
        if now >= seconds and not keep_reading:
            break
        if now >= 3.0:
            break
        data = ser.read(4096)
        if data:
            total += len(data)
            if len(chunks) < 14:
                chunks.append((round(now, 3), len(data), data[:60].decode("utf-8", "replace").replace("\r", "").replace("\n", "⏎")))
    ser.close()
    return total, chunks


def session(read_s):
    """平台式一段：开→持续读 read_s 秒→关。"""
    ser = open_nonintrusive()
    t0 = time.monotonic()
    n = 0
    while time.monotonic() - t0 < read_s:
        n += len(ser.read(4096))
    ser.close()
    return n


print("date", time.strftime("%T"), "port", port, "mode", mode)
if mode == "after_close_1s":
    print("前段读到的字节数:", session(4.0))
    time.sleep(1.0)
elif mode == "after_close_30s":
    print("前段读到的字节数:", session(4.0))
    time.sleep(30.0)
total, chunks = capture(1.2)
print(f"open 后前 1.2 秒共 {total} 字节；前 {len(chunks)} 块：")
for t, n, text in chunks:
    print(f"  {t:6.3f}s {n:4d}B  {text}")
