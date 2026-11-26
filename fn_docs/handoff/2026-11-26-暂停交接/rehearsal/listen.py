"""只听不发：按给定波特率开串口，记录每行相对到达时刻（看复位静默时长与帧节拍）。用法: listen.py <port> <baud> <seconds>"""
import sys
import time
import serial

port, baud, seconds = sys.argv[1], int(sys.argv[2]), float(sys.argv[3])
ser = serial.Serial(baudrate=baud, bytesize=8, parity="N", stopbits=1, timeout=0.2)
ser.port = port
ser.rts = False
ser.dtr = False
ser.open()
t0 = time.monotonic()
buf = b""
lines = []
while time.monotonic() - t0 < seconds:
    chunk = ser.read(4096)
    if chunk:
        buf += chunk
        while b"\n" in buf:
            raw, buf = buf.split(b"\n", 1)
            text = raw.decode("utf-8", "replace").strip()
            if text:
                lines.append((round(time.monotonic() - t0, 3), text))
ser.close()
if len(sys.argv) > 4:
    print('  残留字节 hex 头 96:', buf[:96].hex())
raw_total = sum(len(t) for _, t in lines)
print(f"{port} @ {baud}: {len(lines)} 行 / {seconds:.0f} 秒；首行 {lines[0][0] if lines else None} 秒；残留未成行 {len(buf)} 字节")
for t, text in lines[:6]:
    print(f"  {t:7.3f}  {text[:110]}")
if len(lines) > 10 and "all" not in sys.argv:
    print("  …")
    for t, text in lines[-5:]:
        print(f"  {t:7.3f}  {text[:110]}")
elif "all" in sys.argv:
    for t, text in lines[10:]:
        print(f"  {t:7.3f}  {text[:110]}")
if lines:
    pairs = list(zip(lines[1:], lines[1:]))
    gaps = [round(b[0] - a[0], 3) for a, b in pairs[-8:]]
    print("  末 8 个行间隔 s:", gaps)
