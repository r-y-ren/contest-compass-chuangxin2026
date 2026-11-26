import sys, time, serial
sys.argv = ["x", sys.argv[1], "first"]
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "burst_exp.py")).read().split('print("date"')[0]
exec(src)
total, chunks = capture(1.2)
print(f"重开后前 1.2 秒共 {total} 字节；前 {len(chunks)} 块：")
for t, n, text in chunks[:7]:
    print(f"  {t:6.3f}s {n:4d}B  {text}")
