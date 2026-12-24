#!/usr/bin/python3
"""A mouse that moves as fast as a real one (125 reports a second), which the test connection is too slow for. Runs as root in the machine:
mouse.py WIDTH HEIGHT SECONDS press|free "X(t)" "Y(t)"     or     mouse.py WIDTH HEIGHT SECONDS wheel X Y"""
import fcntl, math, os, struct, sys, time
W, H, sec, way = int(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3]), sys.argv[4]
f = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
io = lambda nr, v: fcntl.ioctl(f, 0x40045500 | nr, v)
for t in (1, 2, 3): io(100, t)
for k in (0x110, 0x111, 0x112): io(101, k)
for r in (8, 11): io(102, r)
for code, top in ((0, W), (1, H)):
    io(103, code)
    fcntl.ioctl(f, 0x401c5504, struct.pack("H2x6i", code, 0, 0, top - 1, 0, 0, 0))
fcntl.ioctl(f, 0x405c5503, struct.pack("4H80sI", 3, 0x1234, 0x5679, 1, b"Test mouse", 0))
fcntl.ioctl(f, 0x5501)
time.sleep(1)
def send(*events):
    for t, c, v in (*events, (0, 0, 0)): os.write(f, struct.pack("llHHi", 0, 0, t, c, v))
fx, fy = (compile(a, "path", "eval") for a in sys.argv[5:7])
at = lambda t: ((3, 0, int(eval(fx, vars(math), {"t": t}))), (3, 1, int(eval(fy, vars(math), {"t": t}))))
send((3, 0, W // 2), (3, 1, H // 2)); send(*at(0)); time.sleep(0.3)
if way == "press": send((1, 0x110, 1)); time.sleep(0.05)
t0, n = time.monotonic(), 0
while (t := time.monotonic() - t0) < sec:
    if way == "wheel":
        if n % 7 == 0:
            d = -1 if t % 1.4 < 0.7 else 1
            send((2, 8, d), (2, 11, 120 * d))
    else: send(*at(t))
    n += 1; time.sleep(max(0, t0 + n * 0.008 - time.monotonic()))
if way == "press": send((1, 0x110, 0))
time.sleep(0.2)
