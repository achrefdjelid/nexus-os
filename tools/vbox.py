#!/usr/bin/env python3
"""The test machine as a VirtualBox guest beside the build machine, for computers on which QEMU cannot run inside another machine.

With ASHREF_VBOX=1 tools/vm.py and the suites in tests/vm use the class below. It speaks to tests/vm/agent.py in the guest, which calls here:
guest -> 10.0.2.2:9001 (the host's loopback) -> port 9001 of the build machine. The machine itself is switched on and off on the host.

    tools/vbox.py medium ISO OUT     a copy of the medium with the agent and the plugins of this source tree on it
    tools/vbox.py serve              pairs the guest's calls with ours, and shows its screen on http://127.0.0.1:8765
"""
import http.server, json, os, queue, shutil, socket, subprocess, sys, tempfile, threading, time
from pathlib import Path

from vm import ROOT, WORK, VM, VMError

SOCK = Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp") / "ashref-vbox.sock"
QUIET = Path("/tmp/ashref-quiet")            # while this exists no pictures are taken: they would spoil what is being measured


def ask(within: float = 30, **q) -> dict:
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(within)
        try:
            s.connect(str(SOCK))
            f = s.makefile("rw")
            f.write(json.dumps(q) + "\n")
            f.flush()
            a = json.loads(f.readline() or "null")
        except (OSError, ValueError) as e:
            raise VMError(f"the guest did not answer ({type(e).__name__})") from None
    if a is None or "error" in a:
        raise VMError(f"the guest: {(a or {}).get('error', 'no answer')}")
    return a


class VBox(VM):
    def running(self) -> bool:
        return True

    def start(self, *_a, **_k) -> None:
        raise VMError("this machine is switched on from the host")

    def stop(self, force: bool = False) -> None:
        self.sh("systemctl poweroff")

    def wait(self, timeout: float = 240) -> float:
        start = time.time()
        while time.time() - start < timeout:
            try:
                self.sh("true", timeout=3)
                return time.time() - start
            except VMError:
                time.sleep(1)
        raise VMError(f"no answer from the guest after {timeout:.0f} s")

    def qmp(self, execute: str, **a):
        if execute == "input-send-event":
            return ask(do="events", events=a["events"])
        if execute == "send-key":
            return ask(do="keys", keys=[k["data"] for k in a["keys"]], hold=a.get("hold-time", 80))
        raise VMError(f"{execute} is not to be had on this machine")

    def sh(self, command: str, timeout: float = 120, check: bool = False, stdin: str | None = None) -> tuple[int, str]:
        a = ask(timeout + 10, do="sh", command=command, stdin=stdin, timeout=timeout)
        if a.get("late"):
            raise VMError(f"`{command}` did not finish in {timeout:.0f} s")
        if check and a["code"]:
            raise VMError(f"`{command}` failed ({a['code']}): {a['out'].strip()[-600:]}")
        return a["code"], a["out"]

    def screenshot(self, path, head: int = 0) -> Path:
        path = Path(path).resolve()
        path.write_bytes(self.picture())
        return path

    def picture(self) -> bytes:
        import base64
        code = ("p=$(pgrep -nx 'wayfire|cage') || exit 1; u=$(stat -c %U /proc/$p); r=/run/user/$(id -u $u); w=$(ls $r | grep -m1 -E '^wayland-[0-9]+$') || exit 1; f=$(mktemp -u); "
                "runuser -u $u -- env XDG_RUNTIME_DIR=$r WAYLAND_DISPLAY=$w grim -l 1 $f 2>/dev/null && base64 -w0 $f; rm -f $f")      # whoever has the display: a person's desktop or the sign-in screen
        return base64.b64decode(self.sh(code, check=True, timeout=10)[1])

    def sync(self) -> None:
        """The source tree goes over as an archive, as there is no folder to share."""
        import base64
        parts = ["src/ashref", "data", "packaging", "VERSION", *(["build"] if (ROOT / "build").is_dir() else [])]
        tar = subprocess.run(["tar", "-C", str(ROOT), "--exclude=__pycache__", "-czf", "-", *parts], capture_output=True, check=True).stdout
        self.sh("rm -rf /run/new && mkdir -p /run/new /mnt/src && base64 -d | tar -xz -C /run/new && rsync -a --delete --exclude=.work /run/new/ /mnt/src/ && rm -rf /run/new; "
                "mkdir -p /mnt/src/.work; [ -e /mnt/src/.work/llama ] || cp -r /usr/lib/ashref/llama /mnt/src/.work/llama", stdin=base64.b64encode(tar).decode(), check=True, timeout=90)
        self.sh("mountpoint -q /mnt/src || mount --bind /mnt/src /mnt/src", check=True)
        super().sync()


def medium(iso: str, out: str) -> None:
    """The released medium with one more layer over its file system. Nothing that is on it already is changed but the start menu."""
    with tempfile.TemporaryDirectory(dir=WORK) as t:
        layer = Path(t) / "layer"
        (layer / "opt/ashref-test").mkdir(parents=True)
        # VirtualBox's graphics driver gives out buffers that cannot be handed back one by one; Wayfire takes that for a client's mistake
        # and throws the client out. On this machine alone, that answer is passed over.
        fix = Path(t) / "fix.c"
        fix.write_text("#include <errno.h>\n#include <stdint.h>\n#include <sys/ioctl.h>\n#include <linux/types.h>\n"
                       "struct one { uint32_t handle, pad; };\nint drmCloseBufferHandle(int fd, uint32_t h) { struct one o = {h, 0}; ioctl(fd, _IOW('d', 9, struct one), &o); return 0; }\n")
        subprocess.run(["gcc", "-shared", "-fPIC", "-O2", "-o", str(layer / "opt/ashref-test/fix.so"), str(fix)], check=True)
        (layer / "etc").mkdir()
        (layer / "etc/ld.so.preload").write_text("/opt/ashref-test/fix.so\n")
        wants = layer / "etc/systemd/system/sysinit.target.wants"
        wants.mkdir(parents=True)
        shutil.copy(ROOT / "tests/vm/agent.py", layer / "opt/ashref-test/agent.py")
        for so in (WORK / "steady").glob("*.so"):
            shutil.copy(so, layer / "opt/ashref-test/")
        (layer / "etc/systemd/system/ashref-test-agent.service").write_text(
            "[Unit]\nDescription=Test agent\nDefaultDependencies=no\nAfter=local-fs.target systemd-modules-load.service\nBefore=greetd.service\nConditionPathExists=/opt/ashref-test\n"
            "[Service]\nExecStartPre=-/bin/sh -c 'd=$(dirname $(find /usr/lib -name libashref-glass.so | head -1)) && install -m644 /opt/ashref-test/libashref-*.so $d/'\n"
            "ExecStart=/usr/bin/python3 /opt/ashref-test/agent.py\nRestart=always\nKillMode=process\n")
        (wants / "ashref-test-agent.service").symlink_to("../ashref-test-agent.service")
        grub = Path(t) / "grub.cfg"
        grub.write_text('search --no-floppy --file --set=root /.disk/ashref\nset timeout=0\n'
                        'menuentry "test" { linux /live/vmlinuz boot=live noeject ashref.test video=Virtual-1:1280x800 console=ttyS0; initrd /live/initrd.img }\n')
        subprocess.run(["mksquashfs", str(layer), f"{t}/zz-test.squashfs", "-all-root", "-noappend", "-quiet", "-no-progress"], check=True)
        Path(out).unlink(missing_ok=True)
        subprocess.run(["xorriso", "-indev", iso, "-outdev", out, "-boot_image", "any", "replay", "-map", f"{t}/zz-test.squashfs", "/live/zz-test.squashfs",
                        "-map", str(grub), "/boot/grub/grub.cfg", "-commit"], check=True, stderr=subprocess.DEVNULL)


PAGE = """<!doctype html><meta charset=utf-8><title>Ashref OS, live</title><style>*{box-sizing:border-box}body{margin:0;background:#0c1016;color:#d5deea;font:15px system-ui}
#i{width:100%;display:block;aspect-ratio:16/10;object-fit:contain;background:#000}#p{margin:0;padding:6px 14px;color:#9fb0c4}
#s{padding:4px 14px 24px;max-width:900px;margin:auto}.r{display:flex;gap:12px;align-items:center;padding:9px 4px;border-bottom:1px solid #1d2632}
.r b{width:22px;height:22px;border-radius:50%;border:2px solid #40506a;flex:none;display:grid;place-items:center;font-size:13px}
.doing b{border-color:#5fb0ff #24405e #24405e;animation:t .8s linear infinite}.doing span{color:#fff;font-weight:600}@keyframes t{to{transform:rotate(1turn)}}
.done b{background:#2bb673;border-color:#2bb673;color:#fff}.done span{color:#8fa3b8}.r span{flex:1}.r img{height:54px;border-radius:7px;cursor:zoom-in}
#z{position:fixed;inset:0;background:#000d;display:none;place-items:center}#z img{max-width:96%;max-height:96%}</style>
<img id=i alt="The test machine"><p id=p>...</p><div id=s dir=rtl></div><div id=z onclick="this.style.display='none'"><img></div><script>
const $=n=>document.getElementById(n);let last='',had='';async function go(){try{const r=await fetch('/frame');if(r.ok){const b=await r.blob();
const u=URL.createObjectURL(b);$('i').src=u;if(last)URL.revokeObjectURL(last);last=u;$('p').textContent='Ashref OS - the test machine, live '+new Date().toLocaleTimeString()}
else $('p').textContent=await r.text()}catch(e){$('p').textContent='waiting for the machine'}setTimeout(go,250)}
async function steps(){try{const t=await(await fetch('/steps')).text();if(t!==had){had=t;$('s').replaceChildren(...JSON.parse(t).map(x=>{const r=document.createElement('div');r.className='r '+x.state;
const b=document.createElement('b'),n=document.createElement('span');b.textContent=x.state==='done'?'\u2713':'';n.textContent=x.name;r.append(b,n);
if(x.shot){const m=document.createElement('img');m.src='/shot/'+x.shot+'?'+Date.now();m.onclick=()=>{$('z').firstChild.src=m.src;$('z').style.display='grid'};r.append(m)}return r}))}}catch(e){}setTimeout(steps,1500)}
go();steps()</script>""".encode()


def serve() -> None:
    idle: "queue.Queue[socket.socket]" = queue.Queue()
    calls = socket.create_server(("0.0.0.0", 9001), reuse_port=True)

    def guests():
        while True:
            c, _ = calls.accept()
            c.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            idle.put(c)

    def one(client):
        with client:
            q = client.makefile("rb").readline()
            while q:
                try:
                    g = idle.get(timeout=5)
                except queue.Empty:
                    return
                with g:
                    try:
                        g.setblocking(False)
                        try:
                            if g.recv(1, socket.MSG_PEEK) == b"":
                                continue                 # an old line, from before the guest was started again
                        except BlockingIOError:
                            pass
                        g.setblocking(True)
                        g.sendall(q)
                        a = g.makefile("rb").readline()
                    except OSError:
                        continue
                    if a:
                        try:
                            client.sendall(a)
                        except OSError:
                            pass                     # who asked is gone; the command was carried out and must not be sent again
                    return

    def ours():
        SOCK.unlink(missing_ok=True)
        s = socket.socket(socket.AF_UNIX)
        s.bind(str(SOCK))
        s.listen(32)
        while True:
            threading.Thread(target=one, args=(s.accept()[0],), daemon=True).start()

    class Web(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            code, kind, body = 200, "text/html", PAGE
            if self.path.startswith("/frame"):
                try:
                    if QUIET.exists():
                        raise VMError("measuring: no pictures for a moment")
                    kind, body = "image/png", VBox("live").picture()
                except Exception as e:  # nothing on the screen yet, or no answer
                    code, kind, body = 503, "text/plain", str(e)[:200].encode()
            work = Path(__file__).resolve().parent.parent / ".work"
            name = self.path.split("?")[0].rsplit("/", 1)[-1]
            if self.path == "/steps":
                kind, body = "application/json", (work / "steps.json").read_bytes() if (work / "steps.json").exists() else b"[]"
            elif self.path.startswith("/shot/") and name.startswith("step-") and (work / name).is_file():
                kind, body = "image/png", (work / name).read_bytes()
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass
    for f in (guests, ours):
        threading.Thread(target=f, daemon=True).start()
    http.server.ThreadingHTTPServer(("0.0.0.0", 8765), Web).serve_forever()


if __name__ == "__main__":
    medium(*sys.argv[2:]) if sys.argv[1] == "medium" else serve()
