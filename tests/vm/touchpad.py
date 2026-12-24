#!/usr/bin/python3
"""A touchpad that is not there (uinput), for trying gestures: touchpad.py FINGERS DX DY  (part of the way across the pad, -1 to 1), or left|right|up|down FINGERS. Runs as root in the machine."""
import fcntl, os, struct, sys, time
WAYS = {"left": (-0.5, 0), "right": (0.5, 0), "up": (0, -0.6), "down": (0, 0.6)}
n, (dx, dy) = (int(sys.argv[2]), WAYS[sys.argv[1]]) if sys.argv[1] in WAYS else (int(sys.argv[1]), (float(sys.argv[2]), float(sys.argv[3])))
EV_KEY, EV_ABS, W, H, RES = 1, 3, 4000, 2600, 40
f = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
io = lambda nr, v: fcntl.ioctl(f, 0x40045500 | nr, v)                                    # UI_SET_*
for t in (EV_KEY, EV_ABS): io(100, t)
KEYS = {0: 0x14a, 1: 0x145, 2: 0x14d, 3: 0x14e, 4: 0x14f}                                  # touch, finger, two, three, four
for k in (0x110, *KEYS.values()): io(101, k)
for prop in (0, 2): io(110, prop)                                                         # it points, and is a button itself
for code, top, res in ((0, W, RES), (1, H, RES), (0x2f, 4, 0), (0x35, W, RES), (0x36, H, RES), (0x39, 65535, 0)):
    io(103, code)
    fcntl.ioctl(f, 0x401c5504, struct.pack("H2x6i", code, 0, 0, top, 0, 0, res))          # UI_ABS_SETUP
fcntl.ioctl(f, 0x405c5503, struct.pack("4H80sI", 3, 0x1234, 0x5678, 1, b"Test touchpad", 0))
fcntl.ioctl(f, 0x5501)
time.sleep(1.5)
def send(*events):
    for t, c, v in (*events, (0, 0, 0)): os.write(f, struct.pack("llHHi", 0, 0, t, c, v))
at = lambda i, k: (int(W * (0.3 + 0.12 * i) + dx * W * k), int(H * 0.5 - dy * H * 0.5 + dy * H * k))
send(*[e for i in range(n) for e in ((3, 0x2f, i), (3, 0x39, i + 1), (3, 0x35, at(i, 0)[0]), (3, 0x36, at(i, 0)[1]))], (3, 0, at(0, 0)[0]), (3, 1, at(0, 0)[1]), (1, KEYS[0], 1), (1, KEYS[n], 1))
for s in range(1, 41):
    time.sleep(0.012)
    send(*[e for i in range(n) for e in ((3, 0x2f, i), (3, 0x35, at(i, s / 40)[0]), (3, 0x36, at(i, s / 40)[1]))], (3, 0, at(0, s / 40)[0]), (3, 1, at(0, s / 40)[1]))
send(*[e for i in range(n) for e in ((3, 0x2f, i), (3, 0x39, -1))], (1, KEYS[0], 0), (1, KEYS[n], 0))
time.sleep(0.5)
