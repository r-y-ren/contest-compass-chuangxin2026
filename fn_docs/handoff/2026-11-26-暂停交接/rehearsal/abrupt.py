"""零发射·只听：模拟“进程带着打开的串口直接退出”。用法: abrupt.py <port> read|noread"""
import os
import sys
import time
import serial

port, mode = sys.argv[1], sys.argv[2]
ser = serial.Serial(baudrate=115200, bytesize=8, parity="N", stopbits=1, timeout=0.05)
ser.port = port
ser.rts = False
ser.dtr = False
ser.open()
n = 0
t0 = time.monotonic()
while time.monotonic() - t0 < 3.0:
    if mode == "read":
        n += len(ser.read(4096))
    else:
        time.sleep(0.05)
print("进程退出前读到字节:", n, "|", time.strftime("%T"), flush=True)
os._exit(0)  # 不关串口直接退出
