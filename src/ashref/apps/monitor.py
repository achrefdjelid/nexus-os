"""System Monitor: live processor, memory, network and disk activity, running processes, file systems."""
from __future__ import annotations

import os
import signal
import sys
import time
from collections import deque

import psutil

from ..core import fileops, system, theme
from ..core.ui import Adw, Gdk, Gio, GLib, GObject, Gtk, AshrefApp, Pango, box, button, label

HISTORY = 90  # samples kept per graph (one every second)


class Graph(Gtk.DrawingArea):
    """A filled line chart of the last samples. `ceiling` None means the scale follows the largest sample."""

    def __init__(self, app, ceiling: float | None = 100.0, series: int = 1):
        super().__init__(hexpand=True, height_request=92)
        self.app, self.ceiling = app, ceiling
        self.data = [deque([0.0] * HISTORY, maxlen=HISTORY) for _ in range(series)]
        self.set_draw_func(self.draw)

    def push(self, *values: float):
        for d, v in zip(self.data, values):
            d.append(v)
        self.queue_draw()

    def draw(self, _area, cr, w, h):
        t = theme.of(self.app.settings)
        def rgb(value, alpha=1.0):
            c = Gdk.RGBA(); c.parse(value); cr.set_source_rgba(c.red, c.green, c.blue, alpha)
        top = self.ceiling or max(1.0, max(max(d) for d in self.data) * 1.15)
        rgb(t["fg"], 0.08)
        cr.set_line_width(1)
        for i in range(1, 4):
            y = round(h * i / 4) + 0.5
            cr.move_to(0, y); cr.line_to(w, y)
        cr.stroke()
        for n, d in enumerate(self.data):
            color = t["accent"] if n == 0 else t["dim"]
            step = w / (HISTORY - 1)
            cr.move_to(0, h - min(d[0] / top, 1) * (h - 3))
            for i, v in enumerate(d):
                cr.line_to(i * step, h - min(v / top, 1) * (h - 3))
            rgb(color); cr.set_line_width(2); cr.stroke_preserve()
            cr.line_to(w, h); cr.line_to(0, h); cr.close_path()
            rgb(color, 0.16 if n == 0 else 0.06); cr.fill()


class Proc(GObject.Object):
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, pid, name, user, command):
        super().__init__()
        self.pid, self.name, self.user, self.command, self.cpu, self.mem = pid, name, user, command, 0.0, 0


def rate(n: float) -> str:
    return fileops.human_size(n) + "/s"


class Monitor(AshrefApp):
    name = "Monitor"
    size = (980, 680)

    def title(self):
        return "System Monitor"

    def build(self):
        self.cores = psutil.cpu_count() or 1
        self.procs: dict[int, Proc] = {}
        self.last_net, self.last_disk, self.last_time = psutil.net_io_counters(), psutil.disk_io_counters(), time.monotonic()
        psutil.cpu_percent()
        stack = Adw.ViewStack()
        stack.add_titled_with_icon(self.overview(), "overview", "Overview", "ashref-pulse-symbolic")
        stack.add_titled_with_icon(self.processes(), "processes", "Processes", "view-list-symbolic")
        stack.add_titled_with_icon(self.storage(), "storage", "File systems", "drive-harddisk-symbolic")
        self.stack = stack
        header = Adw.HeaderBar(title_widget=Adw.ViewSwitcher(stack=stack, policy=Adw.ViewSwitcherPolicy.WIDE))
        self.search_button = Gtk.ToggleButton(icon_name="system-search-symbolic", tooltip_text="Search processes (Ctrl+F)")
        header.pack_end(self.search_button)
        self.search_button.bind_property("active", self.search_bar, "search-mode-enabled", 1)
        self.search_button.connect("toggled", lambda b: b.get_active() and stack.set_visible_child_name("processes"))
        w = self.window(stack, header)
        self.action("find", lambda: self.search_button.set_active(True), "<Control>f")
        self.tick()
        timer = GLib.timeout_add(1000, self.tick)
        w.connect("close-request", lambda *_: GLib.source_remove(timer) and False)
        return w

    # -- overview ----------------------------------------------------------------------------------------------
    def card(self, title: str, graph: Graph):
        value, detail = label("", "meter-value"), label("", ("dim", "small"), wrap=True)
        c = box(box(label(title, "section", hexpand=True), detail, spacing=8), value, graph, vertical=True, spacing=6, css=("card", "pad-card"), hexpand=True)
        return c, value, detail

    def overview(self):
        self.g_cpu, self.g_mem, self.g_net, self.g_disk = Graph(self), Graph(self), Graph(self, None, 2), Graph(self, None, 2)
        grid = Gtk.Grid(row_spacing=14, column_spacing=14, column_homogeneous=True, margin_top=16, margin_bottom=16, margin_start=16, margin_end=16)
        self.values = {}
        for n, (key, title, graph) in enumerate((("cpu", "Processor", self.g_cpu), ("mem", "Memory", self.g_mem), ("net", "Network", self.g_net), ("disk", "Disk activity", self.g_disk))):
            c, value, detail = self.card(title, graph)
            self.values[key] = (value, detail)
            grid.attach(c, n % 2, n // 2, 1, 1)
        info = system.summary()
        about = Adw.PreferencesGroup(title="This computer")
        for title, value in (("Device", info.get("model") or "Unknown"), ("Processor", f"{info.get('cpu', 'Unknown')} · {self.cores} threads"),
                             ("Graphics", ", ".join(system.gpu_names()) or "Unknown"), ("Kernel", os.uname().release)):
            about.add(Adw.ActionRow(title=title, subtitle=str(value), css_classes=["property"]))
        return Gtk.ScrolledWindow(child=box(grid, box(about, margin_start=16, margin_end=16, margin_bottom=20, vertical=True), vertical=True), hscrollbar_policy=Gtk.PolicyType.NEVER)

    # -- processes ---------------------------------------------------------------------------------------------
    def processes(self):
        self.store = Gio.ListStore.new(Proc)
        self.query = ""
        self.filter = Gtk.CustomFilter.new(lambda p: not self.query or self.query in p.name.casefold() or self.query in p.command.casefold() or self.query == str(p.pid))
        self.view = Gtk.ColumnView(show_row_separators=False, vexpand=True)
        self.sorted = Gtk.SortListModel(model=Gtk.FilterListModel(model=self.store, filter=self.filter), sorter=self.view.get_sorter())
        self.selection = Gtk.SingleSelection(model=self.sorted, autoselect=False, can_unselect=True)
        self.view.set_model(self.selection)
        self.selection.connect("notify::selected-item", lambda *_: self.update_buttons())
        columns = (("Process", lambda p: p.name, lambda p: p.name.casefold(), True, 0), ("User", lambda p: p.user, lambda p: p.user, False, 0),
                   ("PID", lambda p: str(p.pid), lambda p: p.pid, False, 1), ("Processor", lambda p: f"{p.cpu:.1f} %", lambda p: p.cpu, False, 1),
                   ("Memory", lambda p: fileops.human_size(p.mem), lambda p: p.mem, False, 1))
        for title, text, key, expand, align in columns:
            f = Gtk.SignalListItemFactory()
            def setup(_f, item, align=align):
                item.set_child(label("", xalign=align, ellipsize=Pango.EllipsizeMode.END, css=("mono",) if align else ()))
            def bind(_f, item, text=text):
                p, cell = item.get_item(), item.get_child()
                cell.set_label(text(p))
                cell.set_tooltip_text(p.command if text(p) == p.name else None)
                item.handler = p.connect("changed", lambda p: cell.set_label(text(p)))
            def unbind(_f, item):
                item.get_item().disconnect(item.handler)
            f.connect("setup", setup); f.connect("bind", bind); f.connect("unbind", unbind)
            col = Gtk.ColumnViewColumn(title=title, factory=f, expand=expand, resizable=True)
            col.set_sorter(Gtk.CustomSorter.new(lambda a, b, _d, key=key: (key(a) > key(b)) - (key(a) < key(b))))
            self.view.append_column(col)
            if title == "Processor":
                self.view.sort_by_column(col, Gtk.SortType.DESCENDING)
        entry = Gtk.SearchEntry(placeholder_text="Search by name, command or PID", hexpand=True)
        entry.connect("search-changed", lambda e: (setattr(self, "query", e.get_text().strip().casefold()), self.filter.changed(Gtk.FilterChange.DIFFERENT)))
        self.search_bar = Gtk.SearchBar(child=entry)
        self.search_bar.connect_entry(entry)
        self.count = label("", hexpand=True)
        self.b_end = button(label="End process", click=lambda: self.end(signal.SIGTERM))
        self.b_kill = button(label="Force stop", click=lambda: self.end(signal.SIGKILL), css=("destructive-action",))
        return box(self.search_bar, Gtk.ScrolledWindow(child=self.view, vexpand=True), box(self.count, self.b_end, self.b_kill, spacing=8, css=("statusbar",)), vertical=True)

    def update_buttons(self):
        chosen = self.selection.get_selected_item() is not None
        self.b_end.set_sensitive(chosen); self.b_kill.set_sensitive(chosen)

    def end(self, sig):
        p = self.selection.get_selected_item()
        if p is None:
            return
        def run():
            try:
                os.kill(p.pid, sig)
                self.toast(f"{p.name} was asked to stop" if sig == signal.SIGTERM else f"{p.name} was stopped")
            except ProcessLookupError:
                self.toast("The process has already ended")
            except PermissionError:
                self.as_admin(p, sig)
        if sig == signal.SIGKILL:
            self.confirm(f"Force {p.name} to stop?", "Unsaved work in this program will be lost.", "Force stop", run)
        else:
            run()

    def as_admin(self, p: Proc, sig):
        def run():
            try:
                Gio.Subprocess.new(["pkexec", "kill", f"-{int(sig)}", str(p.pid)], Gio.SubprocessFlags.NONE)
            except GLib.Error as e:
                self.error("Couldn't stop the process", e)
        self.confirm(f"{p.name} belongs to {p.user}", "Stopping it needs administrator rights and may break the system.", "Continue", run)

    # -- file systems ------------------------------------------------------------------------------------------
    def storage(self):
        self.disks = Adw.PreferencesGroup(title="Mounted file systems")
        return Gtk.ScrolledWindow(child=Adw.Clamp(child=box(self.disks, vertical=True, margin_top=18, margin_bottom=18, margin_start=16, margin_end=16), maximum_size=760),
                                  hscrollbar_policy=Gtk.PolicyType.NEVER)

    def load_disks(self):
        rows = getattr(self, "disk_rows", [])
        for r in rows:
            self.disks.remove(r)
        self.disk_rows = []
        seen = set()
        for part in psutil.disk_partitions(all=False):
            if part.device in seen or part.fstype in ("squashfs",) or part.mountpoint.startswith(("/snap", "/run/live", "/usr/lib/live")):
                continue
            seen.add(part.device)
            try:
                u = psutil.disk_usage(part.mountpoint)
            except OSError:
                continue
            row = Adw.ActionRow(title=part.mountpoint, subtitle=f"{part.device} · {part.fstype} · {fileops.human_size(u.used)} of {fileops.human_size(u.total)} used")
            bar = Gtk.LevelBar(min_value=0, max_value=1, value=u.percent / 100, valign=Gtk.Align.CENTER, width_request=180)
            row.add_suffix(bar); row.add_suffix(label(f"{u.percent:.0f} %", "mono"))
            self.disks.add(row)
            self.disk_rows.append(row)

    # -- sampling ----------------------------------------------------------------------------------------------
    def tick(self):
        now = time.monotonic()
        dt_ = max(now - self.last_time, 0.001)
        cpu = psutil.cpu_percent()
        mem, swap = psutil.virtual_memory(), psutil.swap_memory()
        net, disk = psutil.net_io_counters(), psutil.disk_io_counters()
        down, up = (net.bytes_recv - self.last_net.bytes_recv) / dt_, (net.bytes_sent - self.last_net.bytes_sent) / dt_
        rd, wr = ((disk.read_bytes - self.last_disk.read_bytes) / dt_, (disk.write_bytes - self.last_disk.write_bytes) / dt_) if disk and self.last_disk else (0, 0)
        self.last_net, self.last_disk, self.last_time = net, disk, now
        self.g_cpu.push(cpu); self.g_mem.push(mem.percent); self.g_net.push(down, up); self.g_disk.push(rd, wr)
        load = os.getloadavg()
        for key, value, detail in (("cpu", f"{cpu:.0f} %", f"Load {load[0]:.2f} · {self.cores} threads"),
                                   ("mem", f"{fileops.human_size(mem.total - mem.available)} of {fileops.human_size(mem.total)}",
                                    f"Swap {fileops.human_size(swap.used)} of {fileops.human_size(swap.total)}" if swap.total else "No swap"),
                                   ("net", f"↓ {rate(down)}", f"↑ {rate(up)}"), ("disk", f"Read {rate(rd)}", f"Write {rate(wr)}")):
            self.values[key][0].set_label(value); self.values[key][1].set_label(detail)
        page = self.stack.get_visible_child_name()
        if page == "processes" or not self.procs:
            self.sample_processes()
        if page == "storage" and int(now) % 5 == 0 or not hasattr(self, "disk_rows"):
            self.load_disks()
        return True

    def sample_processes(self):
        alive = set()
        for p in psutil.process_iter(["pid", "name", "username", "cmdline", "memory_info", "cpu_percent"]):
            i = p.info
            if i["memory_info"] is None:
                continue  # kernel threads and processes that just ended
            alive.add(i["pid"])
            item = self.procs.get(i["pid"])
            if item is None:
                cmd = " ".join(i["cmdline"] or []) or i["name"] or ""
                name = i["name"] or "?"
                if name.startswith("python") and len(i["cmdline"] or []) > 2 and i["cmdline"][1] == "-m":
                    name = i["cmdline"][2]  # Ashref OS apps: show the module instead of "python3"
                elif name == "llama-server":
                    name = "Assistant (model on this computer)"        # it holds the most by far: say what it is
                item = self.procs[i["pid"]] = Proc(i["pid"], name, i["username"] or "?", cmd)
                self.store.append(item)
            cpu, mem = (i["cpu_percent"] or 0.0) / self.cores, i["memory_info"].rss
            if abs(cpu - item.cpu) >= 0.05 or mem != item.mem:
                item.cpu, item.mem = cpu, mem
                item.emit("changed")
        for pid in set(self.procs) - alive:
            found, pos = self.store.find(self.procs.pop(pid))
            if found:
                self.store.remove(pos)
        self.view.get_sorter().changed(Gtk.SorterChange.DIFFERENT)
        self.count.set_label(f"{len(self.procs)} processes")
        self.update_buttons()


def main() -> int:
    return Monitor().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
