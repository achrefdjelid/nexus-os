"""Quick Share's encrypted page, used the way a phone uses it, in WebKit (the engine of Safari). Run in a graphical session of a test machine:

share_page.py serve FOLDER &     share_page.py use FOLDER          prints what happened; "ok" at the end when all of it went right
"""
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, "/usr/lib/ashref")
folder = Path(sys.argv[2])
told, switch, out = folder / "told.json", folder / "switch", folder / "out.bin"


def mix(data) -> int:
    h = 0
    for x in data:
        h = (h * 31 + x) % 1000003
    return h


def serve() -> None:
    from ashref.core import share
    folder.mkdir(parents=True, exist_ok=True)
    address = share.addresses()[0]
    s = share.Share(folder / "in", came=lambda w: open(folder / "came", "a").write(json.dumps({k: str(v) for k, v in w.items()}) + "\n"))
    data = os.urandom(1_300_000)
    out.write_bytes(data)
    s.offer(out)
    s.offer_text("hello from the computer")
    s.start(address, 47999)
    told.write_text(json.dumps({"code": s.code, "page": s.address + "/", "sum": mix(data)}))
    for _ in range(600):
        time.sleep(0.1)
        if switch.exists():                      # encryption switched off and on
            switch.unlink()
            s.stop()
            s.fresh()
            s.start(address, 47999)


def use() -> None:
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("WebKit", "6.0")
    from gi.repository import GLib, Gtk, WebKit
    q = json.loads(told.read_text())
    Gtk.init()
    loop = GLib.MainContext.default()
    view = WebKit.WebView(network_session=WebKit.NetworkSession.new_ephemeral())
    window = Gtk.Window(default_width=390, default_height=800, child=view)
    window.present()
    good = []

    def wait(seconds, until=lambda: False):
        end = time.time() + seconds
        while time.time() < end and not until():
            loop.iteration(False)
            time.sleep(0.004)

    def js(code):
        r = []

        def done(v, result):
            try:
                r.append(v.call_async_javascript_function_finish(result).to_string())
            except GLib.Error as e:
                r.append("error: " + e.message)
        view.call_async_javascript_function(code, -1, None, None, None, None, done)
        wait(20, lambda: r)
        return (r[0] if r else "no answer").replace("\n", "|")

    def see(what, code, *words):
        text = js(code)
        good.append(all(w in text for w in words))
        print("yes" if good[-1] else "NO ", what, "" if good[-1] else text[:300], flush=True)
    body = "return document.body.innerText"
    view.load_uri(q["page"])
    wait(0.5)
    wait(10, lambda: not view.is_loading())
    see("the page asks for the digits", body, "six digits")
    js(f"$('code').value='{q['code']}';$('go').click()")
    wait(2.5)
    see("the digits open it", body, "out.bin", "hello from the computer")
    js("$('t').value='salam';$('s').click()")
    js("""const D=new Uint8Array(1200000).map((_,i)=>i*7%251),dt=new DataTransfer();dt.items.add(new File([D],'pic.jpg'));dt.items.add(new File([],'empty.txt'));
          $('f').files=dt.files;$('f').onchange()""")
    wait(2.5)
    see("files are sent", "return $('up').innerText", "pic.jpg|Sent", "empty.txt|Sent")
    came = (folder / "came").read_text()
    good.append((folder / "in/pic.jpg").read_bytes() == bytes(i * 7 % 251 for i in range(1_200_000)) and '"salam"' in came and (folder / "in/empty.txt").exists())
    print("yes" if good[-1] else "NO ", "they and the text arrive unchanged")
    see("a file comes back unchanged", """const b=[...document.querySelectorAll('#l button')].find(x=>x.textContent=='Get'),make=URL.createObjectURL;let B;URL.createObjectURL=x=>{B=x;return make(x)};
        b.click();for(let i=0;i<60&&!B;i++)await new Promise(r=>setTimeout(r,100));let s=0;for(const x of new Uint8Array(await B.arrayBuffer()))s=(s*31+x)%1000003;return 'sum '+s+'.'""", f"sum {q['sum']}.")
    switch.touch()
    wait(3.5)
    see("the page ends when the secrets change", body, "doesn't work any more")
    view.reload()
    wait(0.3)
    wait(8, lambda: not view.is_loading())
    wait(1.5)
    see("and opening it again doesn't help", body, "doesn't work any more")
    print("ok" if all(good) else "failed")


{"serve": serve, "use": use}[sys.argv[1]]()
