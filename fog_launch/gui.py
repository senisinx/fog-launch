"""The Fog Launch window."""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import TYPE_CHECKING, Any

from . import __version__, cli, ini
from .core import (
    LOGIN_URL,
    Manager,
    UnknownLegendary,
    better_together_dir,
    import_better_together,
    read_better_together,
    split_arguments,
)
from .i18n import set_language, t
from .runner import Cancelled, Runner
from .store import APP_NAME, SYSTEM32_ONLY, FileLock, FogError
from .windows import Tracker

if TYPE_CHECKING:
    from . import update as update_module

# The colours the Fog tools share (the dark design of Fog Translate).
GROUND = "#11171a"     # the window
SIDE = "#0c1113"       # the sidebar and the log
PANEL = "#182125"      # fields, lists, buttons
SUBTLE = "#1e292e"     # the status pill
HOVER = "#243136"      # the chosen page in the sidebar, a button under the mouse
HAIR = "#222e33"       # hairlines between the parts of the window
LINE = "#34444a"       # the outline of buttons and fields
MIST = "#dfe8e8"       # text
HAZE = "#93a5a8"       # quiet text
EMBER = "#eaa25d"      # the accent
EMBER_INK = "#1a1006"  # text on the accent
SOFT = "#33281d"       # the selected row of a list
OK = "#86c79a"
BAD = "#ef7d70"
CALL = "#261f18"       # the hint for the next step, and its outline
CALL_LINE = "#5a4128"
FAINT = "#161d21"      # a button or field that cannot be used now
EMBER_LIGHT = "#f0b377"
RADIUS = 6             # of buttons and fields
BOX = (96, 32)         # the picture such a surface is stretched from
SIDE_WIDTH = 228
LOG_LINES = 2000        # the log keeps this many lines; older ones are dropped
EVENTS_PER_LOOK = 4000  # what one look at the worker's messages handles before the window gets its turn
CLOSE_WAIT = 20         # seconds a closed window stays to stop its work and encrypt the sign-ins again
ASSETS = Path(__file__).resolve().parent / "assets"

KEYS = (
    ["LeftMouseButton", "RightMouseButton", "MiddleMouseButton", "ThumbMouseButton", "ThumbMouseButton2"]
    + ["MouseScrollUp", "MouseScrollDown", "SpaceBar", "LeftShift", "LeftControl", "LeftAlt", "Tab"]
    + ["CapsLock", "Enter", "Escape", "Up", "Down", "Left", "Right"]
    + [chr(code) for code in range(ord("A"), ord("Z") + 1)]
    + ["Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"]
    + [f"F{number}" for number in range(1, 13)]
)

QUALITY_LABELS = {
    "sg.ViewDistanceQuality": "View distance",
    "sg.AntiAliasingQuality": "Anti-aliasing",
    "sg.ShadowQuality": "Shadows",
    "sg.GlobalIlluminationQuality": "Global illumination",
    "sg.ReflectionQuality": "Reflections",
    "sg.PostProcessQuality": "Post-processing",
    "sg.TextureQuality": "Textures",
    "sg.EffectsQuality": "Effects",
    "sg.FoliageQuality": "Foliage",
    "sg.ShadingQuality": "Shading",
    "sg.LandscapeQuality": "Landscape",
    "sg.AnimationQuality": "Animation",
}


def updates() -> "update_module":
    """The module that goes online. Loaded when first needed, not to open the window."""
    from . import update

    return update


def open_page(url: str) -> None:
    import webbrowser

    webbrowser.open(url)


def confirm(question: str, parent: tk.Misc, warn: bool = False) -> bool:
    """A yes/no question whose default is No: for what cannot be undone."""
    return bool(messagebox.askyesno(APP_NAME, question, parent=parent, default=messagebox.NO,
                                    icon="warning" if warn else "question"))


def say(error: FogError) -> str:
    """An error in the window's language."""
    return t(error.template, **error.values)


def license_text() -> str:
    """Fog Launch's terms and the licenses of the parts of others.

    build_exe.py packs the full texts into FogLaunch.exe as licenses.txt. A copy
    that runs from source holds no parts of others and shows its two own files.
    """
    root = ASSETS.parent.parent
    packed = root / "licenses.txt"
    files = [packed] if packed.is_file() else [root / "LICENSE", root / "THIRD_PARTY.md"]
    try:
        return "\n\n".join(file.read_text(encoding="utf-8") for file in files)
    except OSError as error:
        raise FogError("The license texts could not be read: {error}", error=error) from error


def open_folder(path: Path) -> None:
    if os.name == "nt":
        os.startfile(path)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


def apply_style(root: tk.Misc) -> None:
    style = ttk.Style(root)
    style.theme_use("clam")
    family = "Segoe UI" if os.name == "nt" else "TkDefaultFont"
    font = (family, 10)
    root.option_add("*Font", font)
    root.option_add("*TCombobox*Listbox.background", PANEL)
    root.option_add("*TCombobox*Listbox.foreground", MIST)
    root.option_add("*TCombobox*Listbox.selectBackground", HOVER)
    root.option_add("*TCombobox*Listbox.selectForeground", MIST)
    style.configure(".", background=GROUND, foreground=MIST, bordercolor=LINE, font=font,
                    lightcolor=LINE, darkcolor=LINE, troughcolor=PANEL, focuscolor=EMBER)
    style.configure("TFrame", background=GROUND)
    style.configure("TLabel", background=GROUND, foreground=MIST)
    style.configure("Hint.TLabel", foreground=HAZE)
    style.configure("Good.TLabel", foreground=OK)
    style.configure("Bad.TLabel", foreground=BAD)
    style.configure("Title.TLabel", font=(family, 15, "bold"))
    style.configure("Page.TLabel", font=(family, 11, "bold"))
    for name, colour in (("Idle", HAZE), ("Busy", EMBER), ("Good", OK), ("Bad", BAD)):
        style.configure(f"{name}.Pill.TLabel", foreground=MIST if name == "Idle" else colour)
        style.configure(f"{name}.Dot.TLabel", foreground=colour)
    style.configure("Call.TLabel", background=CALL, foreground=MIST, font=(family, 10, "bold"))

    # Nothing has a hard outline: buttons and fields are rounded surfaces, drawn once as small pictures that ttk
    # stretches (Tk itself only knows square boxes); lists and groups sit on the window without a frame.
    pictures = root.fog_pictures = {}  # type: ignore[attr-defined]  # Tk drops a picture nobody holds

    def box(key: str, fill: str, edge: str = "", back: str = GROUND) -> tk.PhotoImage:
        # ttk fills the middle of a stretched picture with copies of the picture's middle, one by one: with a
        # picture just large enough for its corners that is thousands of tiny copies per window, and Tk on
        # Windows then has no time left for anything else. So the picture is about as large as a button.
        # Only the corners are round, so only they are worked out; the rest is filled in one go.
        (wide, high), small, r = BOX, 2 * RADIUS + 2, RADIUS
        layers: list[tuple[Any, ...]] = [("box", 0, 0, small, small, r, edge or fill)]
        if edge:
            layers.append(("box", 1, 1, small - 1, small - 1, r - 1, fill))
        corner = dots(small, small, back, layers)
        image = pictures[key] = tk.PhotoImage(master=root, width=wide, height=high)
        image.put(edge or fill, to=(0, 0, wide, high))
        if edge:
            image.put(fill, to=(1, 1, wide - 1, high - 1))
        for x, left in ((0, 0), (wide - r, small - r)):
            for y, top in ((0, 0), (high - r, small - r)):
                image.put(" ".join("{" + " ".join(row[left:left + r]) + "}" for row in corner[top:top + r]), to=(x, y))
        return image

    def surface(element: str, normal: tk.PhotoImage, *states: tuple[str, tk.PhotoImage]) -> None:
        if element not in style.element_names():
            small = 2 * RADIUS + 2  # the picture is larger than the smallest button may be
            style.element_create(element, "image", normal, *states, border=RADIUS, sticky="nsew",
                                 width=small, height=small)

    def button(name: str, element: str) -> None:
        style.layout(name, [(element, {"sticky": "nswe", "children": [
            ("Button.padding", {"sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]})]})])

    surface("Fog.button", box("button", SUBTLE),
            ("disabled", box("button off", FAINT)), ("pressed", box("button down", LINE)),
            ("focus", box("button focus", SUBTLE, EMBER)), ("active", box("button over", HOVER)))
    surface("FogAccent.button", box("accent", EMBER),
            ("disabled", box("accent off", FAINT)), ("pressed", box("accent down", EMBER_LIGHT)),
            ("focus", box("accent focus", EMBER, MIST)), ("active", box("accent over", EMBER_LIGHT)))
    surface("FogCall.button", box("call", CALL_LINE, back=CALL),
            ("focus", box("call focus", CALL_LINE, EMBER, CALL)), ("active", box("call over", "#6d5033", back=CALL)))
    surface("Fog.field", box("field", PANEL),
            ("disabled", box("field off", FAINT)), ("focus", box("field focus", PANEL, EMBER)))
    style.configure("TButton", foreground=MIST, padding=(9, 3), anchor="center", width=0)
    style.map("TButton", foreground=[("disabled", LINE)])
    button("TButton", "Fog.button")
    style.configure("Accent.TButton", foreground=EMBER_INK, font=(family, 10, "bold"))
    style.map("Accent.TButton", foreground=[("disabled", LINE)])
    button("Accent.TButton", "FogAccent.button")
    style.configure("Call.TButton", background=CALL)
    button("Call.TButton", "FogCall.button")

    def arrow(key: str, points: tuple[float, ...], height: int, back: str, ink: str) -> tk.PhotoImage:
        pictures[key] = picture(root, 10, height, back, [("line", points, 1.5, ink)])
        return pictures[key]

    for element, points, room in (("FogCombo.downarrow", (1, 1, 5, 5, 9, 1), 22),
                                  ("FogSpin.uparrow", (2, 4, 5, 1, 8, 4), 11),
                                  ("FogSpin.downarrow", (2, 1, 5, 4, 8, 1), 11)):
        height = 6 if room == 22 else 5
        if element not in style.element_names():
            style.element_create(element, "image", arrow(element, points, height, PANEL, HAZE),
                                 ("disabled", arrow(element + " off", points, height, FAINT, LINE)),
                                 sticky="", width=22, height=room)
    for name in ("TEntry", "TCombobox", "TSpinbox"):
        style.configure(name, foreground=MIST, insertcolor=MIST, padding=(7, 2), selectbackground=LINE,
                        selectforeground=MIST)
        style.map(name, foreground=[("disabled", LINE)], selectbackground=[("readonly", PANEL)],
                  selectforeground=[("readonly", MIST)])

    def inside(kind: str) -> tuple[str, dict[str, Any]]:
        return f"{kind}.padding", {"sticky": "nswe", "children": [(f"{kind}.textarea", {"sticky": "nswe"})]}

    style.layout("TEntry", [("Fog.field", {"sticky": "nswe", "children": [inside("Entry")]})])
    style.layout("TCombobox", [("Fog.field", {"sticky": "nswe", "children": [
        ("FogCombo.downarrow", {"side": "right", "sticky": ""}), inside("Combobox")]})])
    style.layout("TSpinbox", [("Fog.field", {"sticky": "nswe", "children": [
        ("null", {"side": "right", "sticky": "", "children": [
            ("FogSpin.uparrow", {"side": "top", "sticky": "e"}),
            ("FogSpin.downarrow", {"side": "bottom", "sticky": "e"})]}), inside("Spinbox")]})])

    # A switch instead of a box with a cross; the round mark of "one of several" is drawn the same way.
    def switch(key: str, track: str, knob: str, at: int) -> tk.PhotoImage:
        pictures[key] = picture(root, 34, 18, GROUND, [("box", 0, 0, 34, 18, 9, track),
                                                        ("box", at, 3, at + 12, 15, 6, knob)])
        return pictures[key]

    def mark(key: str, ring: str, dot: str) -> tk.PhotoImage:
        layers = [("box", 0, 0, 16, 16, 8, ring), ("box", 1.5, 1.5, 14.5, 14.5, 6.5, PANEL)]
        if dot:
            layers.append(("box", 4.5, 4.5, 11.5, 11.5, 3.5, dot))
        pictures[key] = picture(root, 16, 16, GROUND, layers)
        return pictures[key]

    if "Fog.switch" not in style.element_names():
        style.element_create("Fog.switch", "image", switch("off", LINE, HAZE, 3),
                             ("disabled", "selected", switch("on, disabled", SUBTLE, LINE, 19)),
                             ("disabled", switch("off, disabled", FAINT, LINE, 3)),
                             ("selected", switch("on", EMBER, EMBER_INK, 19)), sticky="w", width=44, height=20)
        style.element_create("Fog.mark", "image", mark("no", HAZE, ""), ("selected", mark("yes", EMBER, EMBER)),
                             sticky="w", width=24, height=20)
    for name, element in (("Checkbutton", "Fog.switch"), ("Radiobutton", "Fog.mark")):
        style.configure(f"T{name}", background=GROUND, foreground=MIST, padding=(0, 3))
        style.map(f"T{name}", background=[("active", GROUND)], foreground=[("disabled", LINE)])
        style.layout(f"T{name}", [(f"{name}.padding", {"sticky": "nswe", "children": [
            (element, {"side": "left", "sticky": ""}), (f"{name}.label", {"side": "left", "sticky": "nswe"})]})])

    # Lists: rows on the window itself, the chosen one tinted.
    style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    style.configure("Treeview", background=GROUND, fieldbackground=GROUND, foreground=MIST, rowheight=30,
                    borderwidth=0)
    style.map("Treeview", background=[("selected", SOFT)], foreground=[("selected", MIST)])
    style.configure("Treeview.Heading", background=GROUND, foreground=HAZE, relief="flat", borderwidth=0,
                    bordercolor=GROUND, lightcolor=GROUND, darkcolor=GROUND, padding=(4, 6))
    style.map("Treeview.Heading", background=[("active", GROUND)])
    style.configure("TLabelframe", background=GROUND, borderwidth=0, relief="flat", labelmargins=(0, 0, 0, 8))
    style.configure("TLabelframe.Label", background=GROUND, foreground=MIST, font=(family, 10, "bold"))
    for name, trough in (("Vertical.TScrollbar", GROUND), ("Side.Vertical.TScrollbar", SIDE)):
        style.layout(name, [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
            ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
        style.configure(name, background=LINE, troughcolor=trough, bordercolor=trough, lightcolor=LINE,
                        darkcolor=LINE, gripcount=0, arrowsize=8, borderwidth=0)
        style.map(name, background=[("active", HAZE)], lightcolor=[("active", HAZE)], darkcolor=[("active", HAZE)])


_shapes: dict[tuple[Any, ...], list[list[Any]]] = {}  # what `picture` worked out, without the colours


def picture(root: tk.Misc, width: int, height: int, back: str, layers: list[tuple[Any, ...]]) -> tk.PhotoImage:
    """`dots` as a picture."""
    image = tk.PhotoImage(master=root, width=width, height=height)
    image.put(" ".join("{" + " ".join(row) + "}" for row in dots(width, height, back, layers)))
    return image


def dots(width: int, height: int, back: str, layers: list[tuple[Any, ...]]) -> list[list[str]]:
    """The colours of a small picture with smooth edges, painted layer over layer onto `back`.

    A layer is ("box", left, top, right, bottom, radius, colour) or ("line", points, width, colour). Each dot is
    looked at in 3 × 3 places, so round corners and slanted lines are not jagged. Which layer shows where is
    worked out once per shape; the same shape in other colours only mixes them.
    """
    def covers(layer: tuple[Any, ...], x: float, y: float) -> bool:
        if layer[0] == "box":
            _kind, left, top_, right, bottom, radius = layer
            if not (left <= x <= right and top_ <= y <= bottom):
                return False
            dx = max(left + radius - x, x - (right - radius), 0)
            dy = max(top_ + radius - y, y - (bottom - radius), 0)
            return dx * dx + dy * dy <= radius * radius
        _kind, points, thick = layer
        for n in range(0, len(points) - 2, 2):
            ax, ay, bx, by = points[n:n + 4]
            along = max(0.0, min(1.0, ((x - ax) * (bx - ax) + (y - ay) * (by - ay))
                                 / (((bx - ax) ** 2 + (by - ay) ** 2) or 1)))
            if (x - ax - along * (bx - ax)) ** 2 + (y - ay - along * (by - ay)) ** 2 <= (thick / 2) ** 2:
                return True
        return False

    def top(x: float, y: float) -> int:
        """The uppermost layer at this place; 0 is the ground."""
        for number in range(len(forms), 0, -1):
            if covers(forms[number - 1], x, y):
                return number
        return 0

    forms = tuple(layer[:-1] for layer in layers)
    shape = _shapes.get((width, height, forms))
    if shape is None:
        places = (1 / 6, 1 / 2, 5 / 6)
        # A dot whose four corners show the same layer is all that layer; only the others are looked at closely.
        # A thin line can pass between the corners, so a picture with lines is looked at closely all over.
        lines = any(form[0] == "line" for form in forms)
        corners = [] if lines else [[top(x, y) for x in range(width + 1)] for y in range(height + 1)]
        shape = []
        for y in range(height):
            row: list[Any] = []
            for x in range(width):
                if not lines:
                    first = corners[y][x]
                    if first == corners[y][x + 1] == corners[y + 1][x] == corners[y + 1][x + 1]:
                        row.append(first)
                        continue
                seen = [0] * (len(forms) + 1)
                for oy in places:
                    for ox in places:
                        seen[top(x + ox, y + oy)] += 1
                row.append(seen)
            shape.append(row)
        _shapes[(width, height, forms)] = shape

    names = [back] + [layer[-1] for layer in layers]
    inks = [(int(name[1:3], 16), int(name[3:5], 16), int(name[5:7], 16)) for name in names]
    rows = []
    for line in shape:
        row = []
        for dot in line:
            if isinstance(dot, int):
                row.append(names[dot])
            else:
                red, green, blue = (sum(ink[part] * share for ink, share in zip(inks, dot)) // 9 for part in range(3))
                row.append(f"#{red:02x}{green:02x}{blue:02x}")
        rows.append(row)
    return rows


class Dialog(tk.Toplevel):
    """A modal window with OK and Cancel. `self.result` stays None on cancel."""

    def __init__(self, parent: tk.Misc, title: str, ok_text: str | None = None):
        super().__init__(parent)
        self.title(title)
        self.configure(background=GROUND, padx=16, pady=14)
        self.resizable(False, False)
        self.transient(parent.winfo_toplevel())
        self.result: Any = None
        self.body = ttk.Frame(self)
        self.body.pack(fill="both", expand=True)
        buttons = ttk.Frame(self)
        buttons.pack(fill="x", pady=(14, 0))
        ttk.Button(buttons, text=t("Cancel"), command=self.destroy).pack(side="right")
        self.ok_button = ttk.Button(buttons, text=ok_text or t("OK"), style="Accent.TButton", command=self._ok)
        self.ok_button.pack(side="right", padx=(0, 8))
        self.bind("<Escape>", lambda _event: self.destroy())
        self.bind("<Return>", lambda _event: self._ok())

    def collect(self) -> Any:
        raise NotImplementedError

    def _ok(self) -> None:
        try:
            result = self.collect()
        except FogError as error:
            messagebox.showerror(APP_NAME, say(error), parent=self)
            return
        if result is not None:
            self.result = result
            self.destroy()

    def show(self) -> Any:
        self.update_idletasks()
        parent = self.master.winfo_toplevel()
        x = parent.winfo_rootx() + max(0, (parent.winfo_width() - self.winfo_reqwidth()) // 2)
        y = parent.winfo_rooty() + max(0, (parent.winfo_height() - self.winfo_reqheight()) // 3)
        self.geometry(f"+{x}+{y}")
        self.grab_set()
        self.wait_window()
        return self.result


class LicenseWindow(tk.Toplevel):
    """The license texts, to read and copy."""

    def __init__(self, parent: tk.Misc, content: str):
        super().__init__(parent)
        self.title(t("Licenses"))
        self.configure(background=SIDE)
        self.geometry("820x600")
        self.minsize(480, 300)
        self.transient(parent.winfo_toplevel())
        self.text = tk.Text(self, background=SIDE, foreground=HAZE, insertbackground=MIST, borderwidth=0,
                            highlightthickness=0, padx=16, pady=12, wrap="word", width=1, height=1)
        scroll = ttk.Scrollbar(self, orient="vertical", command=self.text.yview, style="Side.Vertical.TScrollbar")
        self.text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.text.insert("1.0", content)
        self.text.configure(state="disabled")
        self.bind("<Escape>", lambda _event: self.destroy())
        self.text.focus_set()


class AskName(Dialog):
    def __init__(self, parent: tk.Misc, title: str, label: str, initial: str = ""):
        super().__init__(parent, title)
        ttk.Label(self.body, text=label).pack(anchor="w")
        self.value = tk.StringVar(value=initial)
        entry = ttk.Entry(self.body, textvariable=self.value, width=36)
        entry.pack(fill="x", pady=(6, 0))
        entry.focus_set()
        entry.select_range(0, "end")

    def collect(self) -> Any:
        return self.value.get().strip() or None


class SignIn(Dialog):
    """Asks how to sign in. Result: ("window", None) or ("code", text)."""

    def __init__(self, parent: tk.Misc, profile: str):
        super().__init__(parent, t("Sign in: {name}", name=profile), t("Sign in with this code"))
        wrap = 460
        ttk.Label(self.body, text=t("Way 1: Legendary's own sign-in window"), style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            self.body,
            wraplength=wrap,
            justify="left",
            text=t(
                "Legendary opens a window with Epic's sign-in page. "
                "You type your password there, not into Fog Launch."
            ),
        ).pack(anchor="w", pady=(4, 8))
        ttk.Button(self.body, text=t("Open sign-in window"), command=self._window).pack(anchor="w")
        ttk.Label(self.body, text=t("Way 2: your browser and a code"), style="Title.TLabel").pack(
            anchor="w", pady=(18, 0)
        )
        ttk.Label(
            self.body,
            wraplength=wrap,
            justify="left",
            text=t(
                "Sign in to Epic in your browser with the account for this profile. "
                "The page then shows a short text containing \"authorizationCode\". "
                "Paste that text or just the code here. Use a private browser window "
                "if the browser is signed in to a different Epic account."
            ),
        ).pack(anchor="w", pady=(4, 8))
        ttk.Button(self.body, text=t("Open Epic's page in the browser"), command=lambda: open_page(LOGIN_URL)).pack(
            anchor="w"
        )
        self.code = tk.StringVar()
        ttk.Entry(self.body, textvariable=self.code, width=60).pack(fill="x", pady=(8, 0))

    def _window(self) -> None:
        self.result = ("window", None)
        self.destroy()

    def collect(self) -> Any:
        code = self.code.get().strip()
        return ("code", code) if code else None


class SequenceEntry(Dialog):
    def __init__(self, parent: tk.Misc, manager: Manager, tracker: Tracker, entry: dict[str, Any] | None = None):
        super().__init__(parent, t("Profile in the sequence"))
        self.manager = manager
        self.tracker = tracker
        entry = entry or {}
        self.current = t("(current settings)")
        self.profile = tk.StringVar(value=entry.get("profile") or "")
        self.graphics = tk.StringVar(value=entry.get("graphics") or self.current)
        self.input = tk.StringVar(value=entry.get("input") or self.current)
        self.game_dir = tk.StringVar(value=entry.get("game_dir") or "")
        self.on_top = tk.BooleanVar(value=entry.get("on_top") is True)
        rows = (
            (t("Profile"), self.profile, manager.profiles()),
            (t("Graphics preset"), self.graphics, [self.current, *manager.presets("graphics")]),
            (t("Input preset"), self.input, [self.current, *manager.presets("input")]),
        )
        for row, (label, variable, values) in enumerate(rows):
            ttk.Label(self.body, text=label).grid(row=row, column=0, sticky="w", pady=4, padx=(0, 12))
            ttk.Combobox(self.body, textvariable=variable, values=values, state="readonly", width=34).grid(
                row=row, column=1, columnspan=2, sticky="ew", pady=4
            )
        ttk.Label(self.body, text=t("Game folder")).grid(row=3, column=0, sticky="w", pady=4, padx=(0, 12))
        ttk.Entry(self.body, textvariable=self.game_dir, width=30).grid(row=3, column=1, sticky="ew", pady=4)
        ttk.Button(self.body, text=t("Browse…"), command=self._browse).grid(row=3, column=2, padx=(6, 0))
        ttk.Label(self.body, text=t("Empty: the folder from the settings."), style="Hint.TLabel").grid(
            row=4, column=1, columnspan=2, sticky="w"
        )
        ttk.Label(self.body, text=t("Window position")).grid(row=5, column=0, sticky="w", pady=(12, 4), padx=(0, 12))
        place = ttk.Frame(self.body)
        place.grid(row=5, column=1, columnspan=2, sticky="w", pady=(12, 4))
        position = entry.get("position") or ["", "", "", ""]
        self.position = [tk.StringVar(value=str(value)) for value in position]
        for index, (label, variable) in enumerate(zip(("X", "Y", t("Width"), t("Height")), self.position)):
            ttk.Label(place, text=label, style="Hint.TLabel").grid(row=0, column=index * 2, padx=(0 if index == 0 else 10, 4))
            ttk.Entry(place, textvariable=variable, width=6).grid(row=0, column=index * 2 + 1)
        row = ttk.Frame(self.body)
        row.grid(row=6, column=1, columnspan=2, sticky="w")
        ttk.Button(row, text=t("Take from the running window"), command=self._from_window).pack(side="left")
        ttk.Button(row, text=t("Clear"), command=lambda: [v.set("") for v in self.position]).pack(
            side="left", padx=(6, 0))
        ttk.Label(
            self.body, style="Hint.TLabel", wraplength=420, justify="left",
            text=t("Empty: the game decides. Works best with the display mode \"Window\" or "
                   "\"Borderless window\" in the graphics preset."),
        ).grid(row=7, column=1, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Checkbutton(self.body, text=t("Always on top"), variable=self.on_top).grid(
            row=8, column=1, columnspan=2, sticky="w", pady=(12, 0))
        ttk.Label(
            self.body, style="Hint.TLabel", wraplength=420, justify="left",
            text=t("Keeps this game above the other windows, for a small game over a large one. Give it a "
                   "position and the display mode \"Window\"; the large game must not be \"Fullscreen\"."),
        ).grid(row=9, column=1, columnspan=2, sticky="w", pady=(4, 0))

    def _from_window(self) -> None:
        if not self.tracker.available:
            messagebox.showinfo(APP_NAME, t("Game windows can only be found and arranged on Windows."), parent=self)
            return
        box = self.tracker.position_of(self.profile.get())
        if box is None:
            messagebox.showinfo(
                APP_NAME,
                t("No window of '{name}' that Fog Launch launched is open. Launch the profile, move its "
                  "window where you want it, then press this button again.", name=self.profile.get()),
                parent=self,
            )
            return
        for variable, value in zip(self.position, box):
            variable.set(str(value))

    def _browse(self) -> None:
        chosen = filedialog.askdirectory(parent=self, title=t("Game folder"))
        if chosen:
            self.game_dir.set(chosen)

    def collect(self) -> Any:
        if not self.profile.get():
            return None
        game_dir = self.game_dir.get().strip()
        if game_dir:
            game_dir = str(self.manager.check_game_dir(game_dir))
        values = [variable.get().strip() for variable in self.position]
        position = None
        if any(values):
            from .core import check_position

            position = check_position(values)
        return {
            "profile": self.profile.get(),
            "graphics": None if self.graphics.get() == self.current else self.graphics.get(),
            "input": None if self.input.get() == self.current else self.input.get(),
            "game_dir": game_dir or None,
            "position": position,
            "on_top": self.on_top.get(),
        }


class BindingDialog(Dialog):
    def __init__(self, parent: tk.Misc, names: list[str], binding: ini.Binding | None = None):
        super().__init__(parent, t("Key binding"))
        self.binding = binding
        self.kinds = {t("Action"): "action", t("Axis"): "axis"}
        kind_label = next(label for label, kind in self.kinds.items() if kind == (binding.kind if binding else "action"))
        self.kind = tk.StringVar(value=kind_label)
        self.name = tk.StringVar(value=binding.name if binding else "")
        self.key = tk.StringVar(value=binding.key if binding else "")
        self.scale = tk.StringVar(value=binding.scale if binding else "1.000000")
        self.held = {
            name: tk.BooleanVar(value=bool(binding and getattr(binding, name)))
            for name in ("shift", "ctrl", "alt", "cmd")
        }
        rows = (
            (t("Type"), ttk.Combobox(self.body, textvariable=self.kind, values=list(self.kinds), state="readonly")),
            (t("Name in the game"), ttk.Combobox(self.body, textvariable=self.name, values=names, width=34)),
            (t("Key"), ttk.Combobox(self.body, textvariable=self.key, values=KEYS)),
        )
        for row, (label, widget) in enumerate(rows):
            ttk.Label(self.body, text=label).grid(row=row, column=0, sticky="w", pady=4, padx=(0, 12))
            widget.grid(row=row, column=1, sticky="ew", pady=4)
        ttk.Label(self.body, text=t("Held with it (actions)")).grid(row=3, column=0, sticky="w", pady=4, padx=(0, 12))
        held = ttk.Frame(self.body)
        held.grid(row=3, column=1, sticky="w")
        for name, variable in self.held.items():
            ttk.Checkbutton(held, text=name.capitalize(), variable=variable).pack(side="left", padx=(0, 10))
        ttk.Label(self.body, text=t("Scale (axes)")).grid(row=4, column=0, sticky="w", pady=4, padx=(0, 12))
        ttk.Entry(self.body, textvariable=self.scale, width=12).grid(row=4, column=1, sticky="w", pady=4)
        ttk.Label(
            self.body,
            style="Hint.TLabel",
            text=t("Key names are Unreal Engine's, for example E, SpaceBar or LeftMouseButton."),
        ).grid(row=5, column=0, columnspan=2, sticky="w", pady=(6, 0))

    def collect(self) -> Any:
        name, key = self.name.get().strip(), self.key.get().strip()
        if not name or not key:
            return None
        for text in (name, key):
            if any(character in text for character in '",()=\n'):
                raise FogError("Names and keys must not contain quotation marks, commas, brackets or '='.")
        try:
            scale = f"{float(self.scale.get().replace(',', '.')):.6f}"
        except ValueError as error:
            raise FogError("The scale must be a number, for example 1 or -1.") from error
        return ini.Binding(
            self.kinds[self.kind.get()],
            name,
            key,
            *(variable.get() for variable in self.held.values()),
            scale=scale,
            section=self.binding.section if self.binding else None,
        )


class TakeOver(Dialog):
    """Choose how to take over Better Together. Result: (folder, copy_to or None)."""

    def __init__(self, parent: tk.Misc, folder: Path | None):
        super().__init__(parent, t("Take over from Better Together"), t("Take over"))
        self.folder = tk.StringVar(value=str(folder or ""))
        self.mode = tk.StringVar(value="direct")
        self.copy_to = tk.StringVar()
        self.summary = tk.StringVar()
        wrap = 520
        ttk.Label(self.body, text=t("Better Together's settings folder")).grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Entry(self.body, textvariable=self.folder, width=58).grid(row=1, column=0, sticky="ew", pady=4)
        ttk.Button(self.body, text=t("Browse…"), command=self._browse_source).grid(row=1, column=1, padx=(6, 0))
        ttk.Label(self.body, textvariable=self.summary, style="Good.TLabel", wraplength=wrap, justify="left").grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(2, 10)
        )
        ttk.Radiobutton(
            self.body, variable=self.mode, value="direct", text=t("Use Better Together's profile folder as it is (recommended)")
        ).grid(row=3, column=0, columnspan=2, sticky="w")
        ttk.Label(
            self.body,
            style="Hint.TLabel",
            wraplength=wrap,
            justify="left",
            text=t(
                "Nothing is copied or changed. Both programs then share the same sign-ins, "
                "and you can keep using either."
            ),
        ).grid(row=4, column=0, columnspan=2, sticky="w", padx=(22, 0))
        ttk.Radiobutton(self.body, variable=self.mode, value="copy", text=t("Copy the profiles to a new folder")).grid(
            row=5, column=0, columnspan=2, sticky="w", pady=(10, 0)
        )
        ttk.Label(
            self.body,
            style="Hint.TLabel",
            wraplength=wrap,
            justify="left",
            text=t(
                "The originals stay untouched. Epic may sign a copy out as soon as the "
                "other copy is used, so stop using Better Together afterwards."
            ),
        ).grid(row=6, column=0, columnspan=2, sticky="w", padx=(22, 0))
        ttk.Entry(self.body, textvariable=self.copy_to).grid(row=7, column=0, sticky="ew", pady=4, padx=(22, 0))
        ttk.Button(self.body, text=t("Browse…"), command=self._browse_target).grid(row=7, column=1, padx=(6, 0))
        self.folder.trace_add("write", lambda *_: self._describe())
        self._describe()

    def _describe(self) -> None:
        try:
            found = read_better_together(self.folder.get())
        except (FogError, OSError):
            self.summary.set(t("No Better Together settings here."))
            return
        self.summary.set(
            t(
                "Found – profiles: {profiles}, launch presets: {sequences}, profile folder: {library}",
                profiles=len(found["profiles"]),
                sequences=len(found["sequences"]),
                library=found["library"] or "–",
            )
        )

    def _browse_source(self) -> None:
        chosen = filedialog.askdirectory(parent=self, initialdir=str(Path.home()))
        if chosen:
            self.folder.set(chosen)

    def _browse_target(self) -> None:
        chosen = filedialog.askdirectory(parent=self)
        if chosen:
            self.copy_to.set(chosen)
            self.mode.set("copy")

    def collect(self) -> Any:
        read_better_together(self.folder.get())
        if self.mode.get() == "copy":
            if not self.copy_to.get().strip():
                raise FogError("Choose the folder the profiles are copied to.")
            return (self.folder.get(), self.copy_to.get().strip())
        return (self.folder.get(), None)


ICONS: dict[str, tuple[tuple[str, tuple[float, ...]], ...]] = {
    # line drawings on a 16 px grid: ("line" | "oval" | "arc" | "box", coordinates)
    "Profiles": (("oval", (5, 2, 11, 8)), ("arc", (2, 10, 14, 22))),
    "Launch sequences": (("line", (6, 4, 14, 4)), ("line", (6, 8, 14, 8)), ("line", (6, 12, 14, 12)),
                         ("line", (2, 4, 3, 4)), ("line", (2, 8, 3, 8)), ("line", (2, 12, 3, 12))),
    "Graphics": (("box", (2, 3, 14, 11)), ("line", (8, 11, 8, 14)), ("line", (5, 14, 11, 14))),
    "Input": (("oval", (2, 5, 8, 11)), ("line", (8, 8, 14, 8, 14, 11)), ("line", (11, 8, 11, 10))),
    "Settings": (("line", (2, 5, 14, 5)), ("oval", (8, 3, 12, 7)), ("line", (2, 11, 14, 11)), ("oval", (4, 9, 8, 13))),
    "Log": (("box", (3, 2, 13, 14)), ("line", (6, 6, 10, 6)), ("line", (6, 10, 10, 10))),
    "Update Fog Launch…": (("line", (8, 2, 8, 10)), ("line", (5, 7, 8, 10, 11, 7)), ("line", (3, 13, 13, 13))),
}


class Nav(tk.Frame):
    """An entry of the sidebar: a small drawing and a text. Chosen by click, Return or the space bar."""

    def __init__(self, parent: tk.Misc, text: str, icon: str, command: Callable[[], None]):
        super().__init__(parent, background=SIDE, highlightthickness=1, highlightbackground=SIDE,
                         highlightcolor=EMBER, takefocus=True, cursor="hand2")
        self.command = command
        self.icon = icon
        self.chosen = False
        self.enabled = True
        self.inside = False
        self.picture = tk.Canvas(self, width=16, height=16, background=SIDE, highlightthickness=0)
        self.picture.pack(side="left", padx=(8, 8), pady=6)
        self.label = tk.Label(self, text=text, background=SIDE, foreground=HAZE, anchor="w")
        self.label.pack(side="left", fill="x", expand=True, padx=(0, 8))
        for widget in (self, self.picture, self.label):
            widget.bind("<Button-1>", lambda _event: self.press())
            widget.bind("<Enter>", lambda _event: self.hover(True))
            widget.bind("<Leave>", lambda _event: self.hover(False))
        self.bind("<Return>", lambda _event: self.press())
        self.bind("<space>", lambda _event: self.press())
        self.paint()

    def press(self) -> None:
        if self.enabled:
            self.command()

    def hover(self, inside: bool) -> None:
        self.inside = inside
        self.paint()

    def choose(self, chosen: bool) -> None:
        self.chosen = chosen
        self.paint()

    def enable(self, enabled: bool) -> None:
        self.enabled = enabled
        self.configure(cursor="hand2" if enabled else "arrow")
        self.paint()

    def paint(self) -> None:
        lit = self.chosen or (self.inside and self.enabled)
        back = HOVER if lit else SIDE
        ink = MIST if lit else HAZE if self.enabled else LINE
        self.configure(background=back, highlightbackground=back)
        self.label.configure(background=back, foreground=ink)
        self.picture.configure(background=back)
        self.picture.delete("all")
        for shape, at in ICONS.get(self.icon, ()):
            if shape == "line":
                self.picture.create_line(*at, fill=ink, width=1.6, capstyle="round", joinstyle="round")
            elif shape == "oval":
                self.picture.create_oval(*at, outline=ink, width=1.6)
            elif shape == "arc":
                self.picture.create_arc(*at, start=0, extent=180, outline=ink, width=1.6, style="arc")
            else:
                self.picture.create_rectangle(*at, outline=ink, width=1.6)


def table(parent: tk.Misc, columns: list[tuple[str, str, int]], height: int = 8) -> ttk.Treeview:
    """A list with headings. `columns` holds (id, heading, width)."""
    frame = ttk.Frame(parent)
    tree = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings", height=height, selectmode="browse")
    for name, heading, width in columns:
        tree.heading(name, text=heading, anchor="w")
        tree.column(name, width=width, anchor="w", stretch=True)
    bar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)

    def scrolled(first: str, last: str) -> None:
        """The bar is only there while the list is longer than its place."""
        bar.set(first, last)
        needed = float(first) > 0 or float(last) < 1
        if needed and not bar.winfo_manager():
            bar.pack(side="right", fill="y")
        elif not needed and bar.winfo_manager():
            bar.pack_forget()

    tree.configure(yscrollcommand=scrolled)
    tree.pack(side="left", fill="both", expand=True)
    tree.frame = frame  # type: ignore[attr-defined]
    return tree


def selected_index(tree: ttk.Treeview) -> int | None:
    selection = tree.selection()
    return tree.index(selection[0]) if selection else None


class Tab(ttk.Frame):
    title = ""

    def __init__(self, app: "App"):
        super().__init__(app.pages, padding=(28, 20, 20, 14))
        self.app = app
        self.manager = app.manager
        self.actions: list[ttk.Button] = []  # disabled while Legendary is working

    def button(self, parent: tk.Misc, text: str, command: Callable[[], None], accent: bool = False,
               action: bool = False) -> ttk.Button:
        button = ttk.Button(parent, text=text, command=self.app.guard(command),
                            style="Accent.TButton" if accent else "TButton")
        if action:
            self.actions.append(button)
        return button

    def refresh(self) -> None:
        pass


class ProfilesTab(Tab):
    title = "Profiles"

    def __init__(self, app: "App"):
        super().__init__(app)
        self.tree = table(
            self,
            [("profile", t("Profile"), 170), ("account", t("Epic account"), 190), ("state", t("Game"), 90),
             ("game", t("Game folder"), 320)],
            height=9,
        )
        self.tree.frame.pack(fill="both", expand=True)
        self.tree.tag_configure("off", foreground=HAZE)
        self.shown: list[str] = []  # the profiles in the list, in its order
        self.signed_in = 0
        self.tree.bind("<Double-1>", lambda _event: self.app.guard(self.launch)())
        self.tree.bind("<Return>", lambda _event: self.app.guard(self.launch)())
        self.tree.bind("<Delete>", lambda _event: self.app.guard(self.delete)())
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(10, 0))
        self.button(bar, t("New…"), self.new).pack(side="left")
        self.button(bar, t("Rename…"), self.rename, action=True).pack(side="left", padx=(6, 0))
        self.button(bar, t("Delete"), self.delete, action=True).pack(side="left", padx=(6, 0))
        self.button(bar, t("Sign in…"), self.sign_in, action=True).pack(side="left", padx=(24, 0))
        self.button(bar, t("Sign out"), self.sign_out, action=True).pack(side="left", padx=(6, 0))
        self.button(bar, t("Launch"), self.launch, accent=True, action=True).pack(side="right")
        second = ttk.Frame(self)
        second.pack(fill="x", pady=(6, 0))
        self.button(second, t("Desktop shortcut"), self.shortcut).pack(side="left")
        self.button(second, t("Close all games"), self.close_all).pack(side="right")
        self.button(second, t("Close game"), self.close_game).pack(side="right", padx=(0, 6))
        self.hint = ttk.Label(self, style="Hint.TLabel", wraplength=780, justify="left")
        self.hint.pack(anchor="w", pady=(10, 0))
        self.after(2000, self.watch)

    def selected(self) -> str:
        index = selected_index(self.tree)
        if index is None or index >= len(self.shown):
            raise FogError("Select a profile first.")
        return self.shown[index]  # the row that is selected, also if the folders changed since

    def refresh(self) -> None:
        index = selected_index(self.tree)
        keep = self.shown[index] if index is not None and index < len(self.shown) else None
        self.tree.delete(*self.tree.get_children())
        profiles = self.manager.profiles()
        self.shown = profiles
        for profile in profiles:
            try:
                account = self.manager.account_name(profile)
                game = self.manager.game_dir_of(profile) or "–"
            except FogError:
                account, game = "?", "–"
            self.tree.insert("", "end", values=(profile, account or t("not signed in"), "", game),
                             tags=() if account else ("off",))
        children = self.tree.get_children()
        if children:
            active = self.manager.config.get("active")
            wanted = keep if keep in profiles else active if active in profiles else None
            position = profiles.index(wanted) if wanted else min(index or 0, len(children) - 1)
            self.tree.selection_set(children[position])
            self.tree.focus(children[position])
        self.signed_in = sum(1 for item in children if not self.tree.item(item, "tags"))
        self.hint.configure(text=t("Double-click a profile to launch it. Each profile keeps its own Epic sign-in."))
        self.show_running()

    def show_running(self) -> None:
        running = self.app.tracker.running()
        for item, profile in zip(self.tree.get_children(), self.shown):
            self.tree.set(item, "state", t("running") if profile in running else "")

    def watch(self) -> None:
        try:
            self.show_running()
        finally:
            self.after(2000, self.watch)

    def need_windows(self) -> None:
        if not self.app.tracker.available:
            raise FogError("Game windows can only be found and arranged on Windows.")

    def close_game(self) -> None:
        self.need_windows()
        name = self.selected()
        if not self.app.tracker.close(name):
            raise FogError("No window of '{name}' that Fog Launch launched is open.", name=name)
        self.app.say(t("Asked the game of '{name}' to close.", name=name))

    def close_all(self) -> None:
        self.need_windows()
        if not self.app.tracker.backend.game_windows():
            raise FogError("No Dead by Daylight window is open.")
        if confirm(t("Close every open Dead by Daylight window?"), self):
            count = self.app.tracker.close_all()
            self.app.say(t("Asked {count} game windows to close.", count=count))

    def shortcut(self) -> None:
        name = self.selected()
        self.app.make_shortcut("profile", name)

    def new(self) -> None:
        if not self.manager.library:
            raise FogError("Choose a profile folder in the settings first.")
        name = AskName(self, t("New profile"), t("Name of the profile")).show()
        if name:
            self.manager.create_profile(name)
            self.app.refresh()

    def rename(self) -> None:
        old = self.selected()
        name = AskName(self, t("Rename profile"), t("Name of the profile"), old).show()
        if name and name != old:
            self.manager.rename_profile(old, name)
            self.app.refresh()

    def delete(self) -> None:
        name = self.selected()
        question = t("Delete the profile '{name}' and its Epic sign-in? This cannot be undone.", name=name)
        if confirm(question, self, warn=True):
            self.manager.delete_profile(name)
            self.app.refresh()

    def sign_in(self) -> None:
        name = self.selected()
        choice = SignIn(self, name).show()
        if choice:
            self.app.work(t("Signing in {name}", name=name), lambda runner: runner.sign_in(name, choice[1]))

    def sign_out(self) -> None:
        name = self.selected()
        if messagebox.askyesno(APP_NAME, t("Sign the profile '{name}' out of Epic?", name=name), parent=self):
            self.app.work(t("Signing out {name}", name=name), lambda runner: runner.sign_out(name))

    def launch(self) -> None:
        name = self.selected()
        self.manager.set_active(name)
        self.app.work(t("Launching {name}", name=name), lambda runner: runner.launch_one(name))


class SequencesTab(Tab):
    title = "Launch sequences"

    def __init__(self, app: "App"):
        super().__init__(app)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        left = ttk.Frame(self)
        left.grid(row=0, column=0, sticky="ns", padx=(0, 14))
        self.names = tk.Listbox(left, width=22, height=10, exportselection=False, background=GROUND, foreground=MIST,
                                selectbackground=SOFT, selectforeground=MIST, highlightthickness=0,
                                borderwidth=0, activestyle="none")
        self.names.pack(fill="both", expand=True)
        self.names.bind("<<ListboxSelect>>", lambda _event: self.show_entries())
        bar = ttk.Frame(left)
        bar.pack(fill="x", pady=(10, 0))
        self.button(bar, t("New…"), self.new).pack(side="left")
        self.button(bar, t("Rename…"), self.rename).pack(side="left", padx=(6, 0))
        self.button(bar, t("Delete"), self.delete).pack(side="left", padx=(6, 0))
        self.button(left, t("Desktop shortcut"), self.shortcut).pack(anchor="w", pady=(6, 0))

        right = ttk.Frame(self)
        right.grid(row=0, column=1, sticky="nsew")
        self.tree = table(
            right,
            [("number", "#", 28), ("profile", t("Profile"), 120), ("graphics", t("Graphics preset"), 110),
             ("input", t("Input preset"), 110), ("game", t("Game folder"), 100),
             ("window", t("Window position"), 120)],
            height=8,
        )
        self.tree.frame.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda _event: self.app.guard(self.edit)())
        self.tree.bind("<Return>", lambda _event: self.app.guard(self.edit)())
        self.tree.bind("<Delete>", lambda _event: self.app.guard(self.remove)())
        bar = ttk.Frame(right)
        bar.pack(fill="x", pady=(10, 0))
        self.button(bar, t("Add…"), self.add).pack(side="left")
        self.button(bar, t("Edit…"), self.edit).pack(side="left", padx=(6, 0))
        self.button(bar, t("Remove"), self.remove).pack(side="left", padx=(6, 0))
        self.button(bar, "↑", lambda: self.move(-1)).pack(side="left", padx=(10, 0))
        self.button(bar, "↓", lambda: self.move(1)).pack(side="left", padx=(6, 0))
        self.button(bar, t("Launch sequence"), self.launch, accent=True, action=True).pack(side="right")
        delay = ttk.Frame(right)
        delay.pack(fill="x", pady=(10, 0))
        ttk.Label(delay, text=t("Seconds between two launches")).pack(side="left")
        self.delay = tk.StringVar(value="30")
        spin = ttk.Spinbox(delay, from_=0, to=3600, textvariable=self.delay, width=6, command=self.app.guard(self.store))
        spin.pack(side="left", padx=(8, 0))
        spin.bind("<FocusOut>", lambda _event: self.app.guard(self.store)())
        self.button(delay, t("Arrange windows…"), self.arrange).pack(side="right")
        ttk.Label(right, style="Hint.TLabel", wraplength=500, justify="left",
                  text=t("With a preset, Fog Launch waits at least 30 seconds so the game can read it.") + " "
                  + t("–: current settings, the folder from the settings, the game decides.")).pack(
            anchor="w", pady=(6, 0))

    def name(self) -> str | None:
        selection = self.names.curselection()
        return self.names.get(selection[0]) if selection else None

    def need_name(self) -> str:
        name = self.name()
        if not name:
            raise FogError("Select or create a sequence first.")
        return name

    def entries(self) -> list[dict[str, Any]]:
        return self.manager.sequences()[self.need_name()]["entries"]

    def refresh(self) -> None:
        keep = self.name()
        names = sorted(self.manager.sequences(), key=str.casefold)
        self.names.delete(0, "end")
        for name in names:
            self.names.insert("end", name)
        if names:
            self.names.selection_set(names.index(keep) if keep in names else 0)
        self.show_entries()

    def show_entries(self, select: int | None = None) -> None:
        self.tree.delete(*self.tree.get_children())
        name = self.name()
        if not name:
            return
        sequence = self.manager.sequences()[name]
        self.delay.set(str(sequence["delay"]))
        for number, entry in enumerate(sequence["entries"], start=1):
            self.tree.insert("", "end", values=(
                number, entry["profile"], entry.get("graphics") or "–", entry.get("input") or "–",
                Path(entry["game_dir"]).name if entry.get("game_dir") else "–",
                ("{},{}  {}×{}".format(*entry["position"]) if entry.get("position") else "–")
                + (" · " + t("on top") if entry.get("on_top") is True else ""),
            ))
        children = self.tree.get_children()
        if children and select is not None:
            self.tree.selection_set(children[max(0, min(select, len(children) - 1))])

    def store(self, entries: list[dict[str, Any]] | None = None, select: int | None = None) -> None:
        name = self.name()
        if not name:
            return
        if entries is None:
            entries = self.manager.sequences()[name]["entries"]
        delay = self.delay.get().strip() or "0"
        self.manager.save_sequence(name, entries, delay)  # type: ignore[arg-type]
        self.show_entries(select if select is not None else selected_index(self.tree))

    def new(self) -> None:
        name = AskName(self, t("New sequence"), t("Name of the sequence")).show()
        if name:
            if name in self.manager.sequences():
                raise FogError("The sequence '{name}' already exists.", name=name)
            name = self.manager.save_sequence(name, [], 30)
            self.refresh()
            self.names.selection_clear(0, "end")
            self.names.selection_set(sorted(self.manager.sequences(), key=str.casefold).index(name))
            self.show_entries()

    def rename(self) -> None:
        old = self.need_name()
        name = AskName(self, t("Rename sequence"), t("Name of the sequence"), old).show()
        if name and name != old:
            name = self.manager.rename_sequence(old, name)
            self.refresh()
            self.names.selection_clear(0, "end")
            self.names.selection_set(sorted(self.manager.sequences(), key=str.casefold).index(name))
            self.show_entries()

    def delete(self) -> None:
        name = self.need_name()
        if confirm(t("Delete the sequence '{name}'?", name=name), self):
            self.manager.delete_sequence(name)
            self.refresh()

    def add(self) -> None:
        entries = self.entries()
        entry = SequenceEntry(self, self.manager, self.app.tracker).show()
        if entry:
            self.store([*entries, entry], select=len(entries))

    def edit(self) -> None:
        entries = self.entries()
        index = selected_index(self.tree)
        if index is None:
            raise FogError("Select an entry first.")
        entry = SequenceEntry(self, self.manager, self.app.tracker, entries[index]).show()
        if entry:
            self.store([*entries[:index], entry, *entries[index + 1:]], select=index)

    def remove(self) -> None:
        entries = self.entries()
        index = selected_index(self.tree)
        if index is not None:
            self.store([*entries[:index], *entries[index + 1:]], select=index)

    def move(self, step: int) -> None:
        entries = list(self.entries())
        index = selected_index(self.tree)
        if index is None or not 0 <= index + step < len(entries):
            return
        entries[index], entries[index + step] = entries[index + step], entries[index]
        self.store(entries, select=index + step)

    def launch(self) -> None:
        name = self.need_name()
        self.store()
        self.app.work(t("Sequence {name}", name=name), lambda runner: runner.run_sequence(name))

    def shortcut(self) -> None:
        self.app.make_shortcut("sequence", self.need_name())

    def arrange(self) -> None:
        from .gui_arrange import ArrangeDialog

        entries = [dict(entry) for entry in self.entries()]
        if not entries:
            raise FogError("Add profiles to the sequence first.")
        positions = ArrangeDialog(self, self.manager, self.app.tracker, entries).show()
        if positions is None:
            return
        for entry, position in zip(entries, positions):
            entry["position"] = position
        self.store(entries)


class PresetTab(Tab):
    """Shared by the graphics and the input tab: choose, edit and save a preset."""

    kind = ""

    def __init__(self, app: "App"):
        super().__init__(app)
        self.live = t("Current game settings")
        self.text = ""
        self.shown = ""  # what edited() gave right after loading, to notice unsaved changes
        self.encoding = "utf-8"
        bar = ttk.Frame(self)
        bar.pack(fill="x")
        ttk.Label(bar, text=t("Editing")).pack(side="left")
        self.choice = tk.StringVar(value=self.live)
        self.chooser = ttk.Combobox(bar, textvariable=self.choice, state="readonly", width=24)
        self.chooser.pack(side="left", padx=(8, 0))
        self.chooser.bind("<<ComboboxSelected>>", lambda _event: self.app.guard(self.switch)())
        self.loaded = self.live  # what the fields show; the chooser returns to it when a switch is called off
        self.button(bar, t("Save"), self.save, accent=True).pack(side="left", padx=(12, 0))
        self.button(bar, t("Save as new preset…"), self.save_as).pack(side="left", padx=(6, 0))
        self.button(bar, t("Delete preset"), self.delete).pack(side="left", padx=(6, 0))
        second = ttk.Frame(self)
        second.pack(fill="x", pady=(8, 8))
        self.button(second, t("Use in the game now"), self.apply).pack(side="right", padx=(10, 0))
        self.note = ttk.Label(second, style="Hint.TLabel", wraplength=700, justify="left")
        self.note.pack(side="left")
        self.area = ttk.Frame(self)
        self.area.pack(fill="both", expand=True)

    def preset(self) -> str | None:
        return None if self.choice.get() == self.live else self.choice.get()

    def refresh(self) -> None:
        names = self.manager.presets(self.kind)
        self.chooser.configure(values=[self.live, *names])
        if self.choice.get() not in (self.live, *names):
            self.choice.set(self.live)
        elif self.dirty():
            return  # keep unsaved edits; they would be lost by reading the file again
        self.load(quiet=True)

    def dirty(self) -> bool:
        """Whether the fields hold changes that are not saved yet."""
        if not self.text:
            return False
        try:
            return self.edited() != self.shown
        except (ValueError, TypeError, FogError):
            return True

    def switch(self) -> None:
        """Another preset was chosen: ask before edits that are not saved are dropped."""
        if self.choice.get() != self.loaded and self.dirty() and not confirm(
                t("'{name}' has changes that are not saved. Discard them?", name=self.loaded), self):
            self.choice.set(self.loaded)
            return
        self.load()

    def load(self, quiet: bool = False) -> None:
        self.loaded = self.choice.get()
        try:
            self.text, self.encoding = self.manager.read_preset(self.kind, self.preset())
        except FogError as error:
            self.text = ""
            self.shown = ""
            self.show("")
            self.note.configure(text=say(error))
            if not quiet:
                raise
            return
        self.note.configure(text=str(self.manager.preset_source(self.kind, self.preset())))
        self.show(self.text)
        try:
            self.shown = self.edited() if self.text else ""
        except (ValueError, TypeError, FogError):
            self.shown = ""

    def show(self, text: str) -> None:
        raise NotImplementedError

    def edited(self) -> str:
        raise NotImplementedError

    def save(self) -> None:
        if not self.text:
            raise FogError("There is nothing loaded to save.")
        self.manager.write_preset(self.kind, self.preset(), self.edited(), self.encoding)
        self.load()
        self.app.say(t("Saved: {file}", file=self.manager.preset_source(self.kind, self.preset())))

    def save_as(self) -> None:
        if not self.text:
            raise FogError("There is nothing loaded to save.")
        name = AskName(self, t("New preset"), t("Name of the preset")).show()
        if not name:
            return
        if name in self.manager.presets(self.kind) and not messagebox.askyesno(
            APP_NAME, t("Replace the preset '{name}'?", name=name), parent=self
        ):
            return
        file = self.manager.write_preset(self.kind, name, self.edited(), self.encoding)
        self.app.refresh()
        self.choice.set(file.name[len(self.manager.ini_path(self.kind).name) + 1:])
        self.load()

    def delete(self) -> None:
        name = self.preset()
        if not name:
            raise FogError("Choose a preset first. The current game settings cannot be deleted.")
        if confirm(t("Delete the preset '{name}'?", name=name), self):
            self.manager.delete_preset(self.kind, name)
            self.choice.set(self.live)
            self.text = ""  # the deleted preset's fields are not edits worth keeping
            self.app.refresh()

    def apply(self) -> None:
        name = self.preset()
        if not name:
            raise FogError("Choose a preset first.")
        self.manager.backup(self.kind)
        self.manager.apply_preset(self.kind, name)
        self.app.say(t("The preset '{name}' is now the game's setting. The previous file is in the backups.", name=name))


class GraphicsTab(PresetTab):
    title = "Graphics"
    kind = "graphics"

    def __init__(self, app: "App"):
        super().__init__(app)
        self.modes = [t("Fullscreen"), t("Borderless window"), t("Window")]
        self.levels = [t("Low"), t("Medium"), t("High"), t("Ultra"), "4"]
        self.variables: dict[str, tk.Variable] = {}
        self.widgets: dict[str, tk.Widget] = {}
        general = ttk.LabelFrame(self.area, text=t("Display and sound"))
        general.pack(side="left", fill="y", padx=(0, 28))
        labels = {
            "width": "Width", "height": "Height", "fullscreen": "Display mode", "fps": "FPS limit (0 = none)",
            "render_scale": "Render scale in %", "vsync": "VSync", "dynamic_resolution": "Dynamic resolution",
            "main_volume": "Main volume", "menu_music_volume": "Menu music volume",
        }
        quality = ttk.LabelFrame(self.area, text=t("Quality"))
        quality.pack(side="left", fill="y")
        ttk.Label(quality, style="Hint.TLabel", wraplength=440, justify="left",
                  text=t("Greyed-out fields are not in this file and stay untouched.")).grid(
            row=20, column=0, columnspan=4, sticky="w", pady=(14, 0))
        half = (len(ini.QUALITY_KEYS) + 1) // 2
        rows = {general: 0, quality: 0}
        for field in ini.FIELDS:
            parent = quality if field.kind == "quality" else general
            row = rows[parent]
            rows[parent] += 1
            label = QUALITY_LABELS[field.name] if field.kind == "quality" else labels[field.name]
            column = 0
            if field.kind == "quality" and row >= half:
                row, column = row - half, 2
            ttk.Label(parent, text=t(label)).grid(
                row=row, column=column, sticky="w", pady=3, padx=(18 if column else 0, 10))
            if field.kind == "bool":
                variable: tk.Variable = tk.BooleanVar()
                widget: tk.Widget = ttk.Checkbutton(parent, variable=variable)
            elif field.kind == "quality":
                variable = tk.StringVar()
                widget = ttk.Combobox(parent, textvariable=variable, values=self.levels, state="readonly", width=7)
            elif field.name == "fullscreen":
                variable = tk.StringVar()
                widget = ttk.Combobox(parent, textvariable=variable, values=self.modes, state="readonly", width=18)
            else:
                variable = tk.StringVar()
                widget = ttk.Spinbox(parent, textvariable=variable, from_=field.low, to=field.high, width=8)
            widget.grid(row=row, column=column + 1, sticky="w", pady=3)
            self.variables[field.name] = variable
            self.widgets[field.name] = widget

    def _choices(self, field: ini.Field) -> list[str] | None:
        if field.kind == "quality":
            return self.levels
        if field.name == "fullscreen":
            return self.modes
        return None

    def show(self, text: str) -> None:
        settings = ini.graphics_from_text(text)
        for field in ini.FIELDS:
            variable, widget = self.variables[field.name], self.widgets[field.name]
            present = field.name in settings
            choices = self._choices(field)
            if isinstance(widget, ttk.Combobox):
                widget.configure(state="readonly" if present else "disabled")
            else:
                widget.configure(state="normal" if present else "disabled")
            if not present:
                variable.set(False if field.kind == "bool" else "")
            elif choices:
                value = int(settings[field.name])  # type: ignore[call-overload]
                variable.set(choices[value] if 0 <= value < len(choices) else str(value))
            else:
                variable.set(settings[field.name])

    def edited(self) -> str:
        known = ini.graphics_from_text(self.text)
        settings: dict[str, object] = {}
        for field in ini.FIELDS:
            if field.name not in known:
                continue
            value = self.variables[field.name].get()
            choices = self._choices(field)
            if choices:
                value = choices.index(value) if value in choices else value
            settings[field.name] = value
        return ini.graphics_to_text(self.text, settings)


class InputTab(PresetTab):
    title = "Input"
    kind = "input"

    def __init__(self, app: "App"):
        super().__init__(app)
        self.bindings: list[ini.Binding] = []
        self.tree = table(
            self.area,
            [("kind", t("Type"), 70), ("name", t("Name in the game"), 300), ("key", t("Key"), 180),
             ("held", t("Held with it"), 120), ("scale", t("Scale"), 90)],
            height=9,
        )
        self.tree.frame.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda _event: self.app.guard(self.edit)())
        self.tree.bind("<Return>", lambda _event: self.app.guard(self.edit)())
        self.tree.bind("<Delete>", lambda _event: self.app.guard(self.remove)())
        bar = ttk.Frame(self.area)
        bar.pack(fill="x", pady=(10, 0))
        self.button(bar, t("Add…"), self.add).pack(side="left")
        self.button(bar, t("Edit…"), self.edit).pack(side="left", padx=(6, 0))
        self.button(bar, t("Remove"), self.remove).pack(side="left", padx=(6, 0))
        ttk.Label(bar, style="Hint.TLabel", text=t("Changes take effect once you press Save.")).pack(
            side="left", padx=(14, 0))

    def show(self, text: str) -> None:
        self.bindings = ini.bindings_from_text(text) if text else []
        self.fill()

    def fill(self, select: int | None = None) -> None:
        self.tree.delete(*self.tree.get_children())
        for binding in self.bindings:
            action = binding.kind == "action"
            self.tree.insert("", "end", values=(
                t("Action") if action else t("Axis"), binding.name, binding.key,
                binding.modifiers() if action else "", "" if action else binding.scale,
            ))
        children = self.tree.get_children()
        if children and select is not None:
            item = children[max(0, min(select, len(children) - 1))]
            self.tree.selection_set(item)
            self.tree.see(item)

    def names(self) -> list[str]:
        return sorted({binding.name for binding in self.bindings}, key=str.casefold)

    def add(self) -> None:
        if not self.text:
            raise FogError("There is nothing loaded to save.")
        binding = BindingDialog(self, self.names()).show()
        if binding:
            self.bindings.append(binding)
            self.fill(len(self.bindings) - 1)

    def edit(self) -> None:
        index = selected_index(self.tree)
        if index is None:
            raise FogError("Select an entry first.")
        binding = BindingDialog(self, self.names(), self.bindings[index]).show()
        if binding:
            self.bindings[index] = binding
            self.fill(index)

    def remove(self) -> None:
        index = selected_index(self.tree)
        if index is not None:
            del self.bindings[index]
            self.fill(index)

    def edited(self) -> str:
        return ini.bindings_to_text(self.text, self.bindings)


class SettingsTab(Tab):
    title = "Settings"

    def __init__(self, app: "App"):
        super().__init__(app)
        self.columnconfigure(1, weight=1)
        self.paths: dict[str, tk.StringVar] = {}
        rows = (
            ("library", t("Profile folder"), self.choose_library),
            ("game_dir", t("Dead by Daylight folder"), self.choose_game),
            ("settings_ini", "GameUserSettings.ini", lambda: self.choose_ini("graphics")),
            ("input_ini", "Input.ini", lambda: self.choose_ini("input")),
            ("legendary", "Legendary", self.choose_legendary),
        )
        self.download_button: ttk.Button | None = None
        for row, (key, label, command) in enumerate(rows):
            ttk.Label(self, text=label).grid(row=row, column=0, sticky="w", pady=5, padx=(0, 14))
            self.paths[key] = tk.StringVar()
            ttk.Entry(self, textvariable=self.paths[key], state="readonly").grid(row=row, column=1, sticky="ew", pady=3)
            self.button(self, t("Browse…"), command).grid(row=row, column=2, padx=(6, 0))
        row = len(rows)
        self.button(self, t("Download Legendary"), self.app.download_legendary, action=True).grid(
            row=row, column=1, sticky="w", pady=(0, 6))
        row += 1
        ttk.Label(self, text=t("Extra game arguments")).grid(row=row, column=0, sticky="w", pady=5, padx=(0, 14))
        self.arguments = tk.StringVar()
        entry = ttk.Entry(self, textvariable=self.arguments)
        entry.grid(row=row, column=1, sticky="ew", pady=5)
        entry.bind("<FocusOut>", lambda _event: self.app.guard(self.store)())
        self.skip = tk.BooleanVar()
        ttk.Checkbutton(
            self, variable=self.skip, command=self.app.guard(self.store),
            text=t("Skip Legendary's version check when launching (needed for shared installations)"),
        ).grid(row=row + 1, column=1, columnspan=2, sticky="w", pady=5)
        self.encrypt = tk.BooleanVar()
        self.encrypt_box = ttk.Checkbutton(
            self, variable=self.encrypt, command=self.app.guard(self.toggle_encryption),
            text=t("Encrypt the Epic sign-ins with Windows (DPAPI)"),
        )
        self.encrypt_box.grid(row=row + 2, column=1, columnspan=2, sticky="w", pady=5)
        row += 1
        ttk.Label(self, text=t("Language")).grid(row=row + 2, column=0, sticky="w", pady=5, padx=(0, 14))
        self.languages = {t("Automatic"): "auto", "Deutsch": "de", "English": "en"}
        self.language = tk.StringVar()
        chooser = ttk.Combobox(self, textvariable=self.language, values=list(self.languages), state="readonly", width=16)
        chooser.grid(row=row + 2, column=1, sticky="w", pady=5)
        chooser.bind("<<ComboboxSelected>>", lambda _event: self.app.guard(self.store_language)())
        bar = ttk.Frame(self)
        bar.grid(row=row + 3, column=0, columnspan=3, sticky="w", pady=(10, 0))
        self.button(bar, t("Take over from Better Together…"), self.app.take_over, action=True).pack(side="left")
        self.button(bar, t("Open Fog Launch's data folder"), lambda: open_folder(self.manager.config.dir)).pack(
            side="left", padx=(6, 0))
        self.button(bar, t("Licenses…"), lambda: LicenseWindow(self, license_text())).pack(side="left", padx=(6, 0))
        ttk.Label(
            self, style="Hint.TLabel", wraplength=800, justify="left",
            text=t(
                "The profile folder holds one subfolder per profile with that profile's Epic sign-in. "
                "Treat it like a password: do not share it or put it in a synced folder."
            ),
        ).grid(row=row + 4, column=0, columnspan=3, sticky="w", pady=(10, 0))

    def refresh(self) -> None:
        manager = self.manager
        self.paths["library"].set(str(manager.library or ""))
        self.paths["game_dir"].set(str(manager.game_dir or ""))
        self.paths["settings_ini"].set(str(manager.settings_ini))
        self.paths["input_ini"].set(str(manager.input_ini))
        try:
            self.paths["legendary"].set(manager.find_legendary())
        except FogError:
            self.paths["legendary"].set(t("not found – download it or choose legendary.exe"))
        self.encrypt.set(manager.encrypting)
        if not manager.cipher.available:
            self.encrypt_box.configure(state="disabled")
        self.arguments.set(manager.config.get("launch_args") or "")
        self.skip.set(bool(manager.config.get("skip_version_check")))
        code = manager.config.get("language")
        self.language.set(next((label for label, value in self.languages.items() if value == code), t("Automatic")))

    def choose_library(self) -> None:
        chosen = filedialog.askdirectory(parent=self, title=t("Profile folder"))
        if chosen:
            self.manager.set_library(chosen)
            self.app.refresh()

    def choose_game(self) -> None:
        chosen = filedialog.askdirectory(parent=self, title=t("Dead by Daylight folder"))
        if chosen:
            self.manager.set_game_dir(chosen)
            if self.manager.game_template():
                self.manager.link_game()
            self.app.refresh()

    def choose_ini(self, kind: str) -> None:
        current = self.manager.ini_path(kind)
        chosen = filedialog.askopenfilename(
            parent=self, initialdir=str(current.parent) if current.parent.is_dir() else None,
            filetypes=[("INI", "*.ini"), ("*", "*")],
        )
        if chosen:
            self.manager.set_ini(kind, chosen)
            self.app.refresh()

    def choose_legendary(self) -> None:
        chosen = filedialog.askopenfilename(parent=self, title="Legendary")
        if chosen:
            self.manager.config.set("legendary", chosen)
            self.app.refresh()

    def store(self) -> None:
        split_arguments(self.arguments.get())
        self.manager.config.data["launch_args"] = self.arguments.get().strip()
        self.manager.config.data["skip_version_check"] = bool(self.skip.get())
        self.manager.config.save()

    def toggle_encryption(self) -> None:
        on = bool(self.encrypt.get())
        if self.app.runner:
            self.encrypt.set(not on)
            raise FogError("Fog Launch is still busy. Wait for it, or press Cancel.")
        question = t(
            "Encrypt the sign-ins of all profiles? They can then only be used by this Windows user on this PC, "
            "and Better Together can no longer use profiles in the same folder. A profile folder copied to "
            "another PC has to be signed in again."
        ) if on else t("Store the sign-ins of all profiles unencrypted again?")
        if not confirm(question, self, warn=on):
            self.encrypt.set(not on)
            return
        try:
            count = self.manager.set_encryption(on)
        except FogError:
            self.encrypt.set(self.manager.encrypting)
            raise
        self.app.refresh()
        self.app.say(t("Sign-ins encrypted: {count}", count=count) if on
                     else t("Sign-ins decrypted: {count}", count=count))

    def store_language(self) -> None:
        self.manager.config.set("language", self.languages[self.language.get()])
        self.app.say(t("The language changes the next time Fog Launch starts."))


class LogPage(Tab):
    """What Legendary and Fog Launch wrote, newest at the bottom."""

    title = "Log"

    def __init__(self, app: "App"):
        super().__init__(app)
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 10))
        ttk.Label(bar, style="Hint.TLabel",
                  text=t("What Legendary and Fog Launch reported. The newest lines are at the bottom.")).pack(side="left")
        ttk.Button(bar, text=t("Clear log"), command=app.clear_log).pack(side="right")
        ttk.Button(bar, text=t("Copy log"), command=app.copy_log).pack(side="right", padx=(0, 6))
        frame = tk.Frame(self, background=SIDE)
        frame.pack(fill="both", expand=True)
        self.text = tk.Text(frame, background=SIDE, foreground=HAZE, insertbackground=MIST, borderwidth=0,
                            highlightthickness=0, padx=12, pady=10, state="disabled", wrap="word")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.text.yview, style="Side.Vertical.TScrollbar")
        self.text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)


class App(tk.Tk):
    def __init__(self, manager: Manager):
        super().__init__()
        self.manager = manager
        set_language(manager.config.get("language") or "auto")
        self.title(f"{APP_NAME} {__version__}")
        self.configure(background=GROUND)
        self.geometry("1100x720")
        self.minsize(960, 620)
        apply_style(self)
        self.set_icon()
        self.events: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.runner: Runner | None = None
        self.runners: list[Runner] = []  # every runner whose Legendary may still be running
        self.worker: threading.Thread | None = None
        self.closing = False
        self.instance: FileLock | None = None  # held while this is the one open window (see main)
        self.tracker = Tracker()
        try:
            manager.unlock_leftovers()
            manager.seal_leftovers()
        except (FogError, OSError):
            pass

        # Laid out like Fog Translate: the pages in a sidebar, beside it the head with the page's name and the
        # status, the page itself, and at the bottom the one thing to do next.
        side = tk.Frame(self, background=SIDE, width=SIDE_WIDTH)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        tk.Frame(self, background=HAIR, width=1).pack(side="left", fill="y")
        main = ttk.Frame(self)
        main.pack(side="left", fill="both", expand=True)

        head = ttk.Frame(main, padding=(28, 11, 20, 11))
        head.pack(fill="x")
        self.page_title = ttk.Label(head, style="Page.TLabel")
        self.page_title.pack(side="left")
        pill = ttk.Frame(head)
        pill.pack(side="left", padx=(16, 0))
        self.status_dot = ttk.Label(pill, text="●", style="Idle.Dot.TLabel")
        self.status_dot.pack(side="left", padx=(0, 6))
        self.status = tk.StringVar(value=t("Ready"))
        self.status_label = ttk.Label(pill, textvariable=self.status, style="Idle.Pill.TLabel")
        self.status_label.pack(side="left")
        self.cancel_button = ttk.Button(head, text=t("Cancel"), command=self.cancel, state="disabled")
        self.cancel_button.pack(side="right")
        tk.Frame(main, background=HAIR, height=1).pack(fill="x")

        self.call = tk.Frame(main, background=CALL)
        self.call_text = ttk.Label(self.call, style="Call.TLabel", wraplength=560, justify="left")
        self.call_text.pack(side="left", padx=14, pady=10)
        self.call_button = ttk.Button(self.call, text=t("Show me"), command=self.follow_hint, style="Call.TButton")
        self.call_button.pack(side="right", padx=14, pady=8)
        self.call_page = 0

        self.pages = ttk.Frame(main)
        self.pages.pack(fill="both", expand=True)
        self.pages.rowconfigure(0, weight=1)
        self.pages.columnconfigure(0, weight=1)
        self.tabs: list[Tab] = [cls(self) for cls in (ProfilesTab, SequencesTab, GraphicsTab, InputTab, SettingsTab)]
        self.log_page = LogPage(self)
        self.log = self.log_page.text
        self.shown_pages: list[Tab] = [*self.tabs, self.log_page]
        for page in self.shown_pages:
            page.grid(row=0, column=0, sticky="nsew")

        brand = tk.Frame(side, background=SIDE)
        brand.pack(fill="x", padx=18, pady=(14, 14))
        if getattr(self, "logo_small", None) is not None:
            tk.Label(brand, image=self.logo_small, background=SIDE).pack(side="left", padx=(0, 9))
        tk.Label(brand, text=APP_NAME, background=SIDE, foreground=MIST,
                 font=("Segoe UI" if os.name == "nt" else "TkDefaultFont", 11, "bold")).pack(side="left")
        self.nav: list[Nav] = []
        for index, page in enumerate(self.shown_pages):
            entry = Nav(side, t(page.title), page.title, lambda index=index: self.show_page(index))
            self.nav.append(entry)
            if page is not self.log_page:
                entry.pack(fill="x", padx=10, pady=1)
            self.bind(f"<Control-Key-{index + 1}>", lambda _event, index=index: self.show_page(index))
        tk.Label(side, text=t("Version {version}", version=__version__), background=SIDE, foreground=HAZE,
                 anchor="w").pack(side="bottom", fill="x", padx=19, pady=(6, 14))
        self.update_nav = Nav(side, t("Update Fog Launch…"), "Update Fog Launch…", self.guard(self.update_program))
        self.update_nav.pack(side="bottom", fill="x", padx=10, pady=1)
        self.nav[-1].pack(side="bottom", fill="x", padx=10, pady=1)
        self.page = 0
        self.show_page(0)

        self.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh()
        self.after(100, self.drain)
        self.after(300, self.first_start)
        self.after(600, self.warm_legendary, True)  # once the window is drawn, so it does not slow that down

    # ----------------------------------------------------------------- helpers

    def set_icon(self) -> None:
        """Show the logo in the title bar and, on Windows, in the taskbar."""
        try:
            if os.name == "nt":
                import ctypes

                # Without its own ID, Windows groups the window under Python's icon.
                shell32 = ctypes.WinDLL("shell32", winmode=SYSTEM32_ONLY)
                shell32.SetCurrentProcessExplicitAppUserModelID.argtypes = [ctypes.c_wchar_p]
                shell32.SetCurrentProcessExplicitAppUserModelID("senisinx.FogLaunch")
                self.iconbitmap(default=str(ASSETS / "icon.ico"))
            # The large picture for big icons, the simpler 32 px variant for the title bar and the taskbar.
            self.logo = tk.PhotoImage(file=str(ASSETS / "icon.png"))
            self.logo_small = tk.PhotoImage(file=str(ASSETS / "icon-32.png"))
            self.iconphoto(True, self.logo, self.logo_small)
        except (tk.TclError, OSError, AttributeError):
            pass  # a missing icon must never stop the program

    def guard(self, action: Callable[[], None]) -> Callable[[], None]:
        """Wrap a button action so that a FogError becomes a message box."""

        def guarded() -> None:
            try:
                action()
            except FogError as error:
                messagebox.showerror(APP_NAME, say(error), parent=self)
            except OSError as error:
                messagebox.showerror(APP_NAME, str(error), parent=self)

        return guarded

    def refresh(self) -> None:
        for tab in self.tabs:
            tab.refresh()
        self.show_hint()

    def show_page(self, index: int) -> None:
        """Bring a page to the front and mark it in the sidebar."""
        self.page = index
        page = self.shown_pages[index]
        page.tkraise()
        self.page_title.configure(text=t(page.title))
        for number, entry in enumerate(self.nav):
            entry.choose(number == index)

    def next_step(self) -> tuple[str, int] | None:
        """What still has to be done before a game can be launched, and the page it is done on."""
        manager, settings = self.manager, len(self.tabs) - 1
        try:
            manager.find_legendary()
        except FogError:
            return t("Legendary is missing. Download it in the settings."), settings
        if not manager.library:
            return t("Start in the settings: choose a profile folder, or take over Better Together."), settings
        if not self.tabs[0].shown:  # type: ignore[attr-defined]
            return t("No profiles yet. Create one, then sign it in to Epic."), 0
        if not self.tabs[0].signed_in:  # type: ignore[attr-defined]
            return t("No profile is signed in yet. Select one and press \"Sign in…\"."), 0
        if not manager.game_dir:
            return t("Choose the Dead by Daylight folder in the settings first."), settings
        return None

    def show_hint(self) -> None:
        """The one thing to do next, at the bottom of the window; gone once a game can be launched."""
        step = self.next_step()
        if step is None:
            self.call.pack_forget()
            return
        self.call_text.configure(text=step[0])
        self.call_page = step[1]
        if not self.call.winfo_manager():
            self.call.pack(side="bottom", fill="x", padx=(28, 20), pady=(6, 18), before=self.pages)

    def follow_hint(self) -> None:
        self.show_page(self.call_page)

    def say(self, text: str, bad: bool = False, look: str = "") -> None:
        """Set the status beside the page's name. `look`: "Idle", "Busy", "Good" or "Bad"."""
        look = "Bad" if bad else look or "Good"
        self.status.set(text)
        self.status_dot.configure(style=f"{look}.Dot.TLabel")
        self.status_label.configure(style=f"{look}.Pill.TLabel")

    def write_log(self, text: str) -> None:
        """Add to the log. It keeps the newest LOG_LINES lines and stays where the user scrolled to."""
        lines = text.splitlines(keepends=True)
        if len(lines) > LOG_LINES:  # more than the log holds: only the end of it is ever seen
            text = "".join(lines[-LOG_LINES:])
        at_end = self.log.yview()[1] >= 0.999
        self.log.configure(state="normal")
        self.log.insert("end", text)
        # The line "end-1c" is on is empty when the text ends with a line break, as it nearly always does.
        ended = self.log.get("end-2c", "end-1c") == "\n"
        extra = int(self.log.index("end-1c").split(".")[0]) - (1 if ended else 0) - LOG_LINES
        if extra > 0:
            self.log.delete("1.0", f"{extra + 1}.0")
        if at_end:
            self.log.see("end")
        self.log.configure(state="disabled")

    def clear_log(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def copy_log(self) -> None:
        self.clipboard_clear()
        self.clipboard_append(self.log.get("1.0", "end-1c"))
        self.say(t("Log copied."))

    # ------------------------------------------------------- background work

    def work(
        self,
        label: str,
        job: Callable[[Runner], Any],
        legendary: bool = True,
        then: Callable[[Any], None] | None = None,
    ) -> None:
        """Run a job in the background, without freezing the window.

        `then` is called in the window's thread with what the job returned.
        """
        if self.runner:
            raise FogError("Fog Launch is still busy. Wait for it, or press Cancel.")
        if legendary and not self.check_legendary():
            return
        runner = Runner(self.manager, lambda kind, text: self.events.put((kind, text)), t, self.tracker)
        self.runner = runner
        self.runners = [old for old in self.runners if old.running()] + [runner]
        self.set_busy(True)
        self.say(label, look="Busy")

        def run() -> None:
            try:
                result = job(runner)
            except Cancelled:
                self.events.put(("end", t("Cancelled")))
            except FogError as error:
                self.events.put(("fail", say(error)))
            except Exception as error:  # noqa: BLE001 - shown to the user, never swallowed
                self.events.put(("fail", f"{type(error).__name__}: {error}"))
            else:
                self.events.put(("end", t("Done: {what}", what=label)))
                if then:
                    self.events.put(("then", lambda: then(result)))

        self.worker = threading.Thread(target=run, daemon=True)
        self.worker.start()

    def check_legendary(self) -> bool:
        """Make sure Legendary is there and trusted; ask about an unknown build."""
        try:
            self.manager.legendary()
        except UnknownLegendary as error:
            question = say(error) + "\n\n" + t(
                "Only continue if you downloaded this file yourself from Legendary's official releases. "
                "Trust it from now on?"
            )
            if not confirm(question, self, warn=True):
                return False
            self.manager.trust_legendary(error.sha256)
        return True

    def set_busy(self, busy: bool) -> None:
        self.cancel_button.configure(state="normal" if busy else "disabled")
        for tab in self.tabs:
            for button in tab.actions:
                button.configure(state="disabled" if busy else "normal")
        self.update_nav.enable(not busy)

    def cancel(self) -> None:
        if self.runner:
            self.runner.stop()

    def drain(self) -> None:
        """Take what the worker sent. Log lines are written in one go, however many came."""
        lines: list[str] = []

        def flush() -> None:
            if lines:
                self.write_log("".join(lines))
                lines.clear()

        try:
            for _ in range(EVENTS_PER_LOOK):
                kind, text = self.events.get_nowait()
                if kind == "log":
                    lines.append(text)
                elif kind == "status":
                    self.say(text, look="Busy")
                elif kind == "then":
                    flush()
                    if not self.closing:
                        text()
                else:
                    flush()
                    self.runner = None
                    if self.closing:
                        continue
                    self.set_busy(False)
                    self.refresh()
                    self.say(text, bad=kind == "fail")
                    if kind == "fail":
                        self.write_log(text + "\n")
                        messagebox.showerror(APP_NAME, text, parent=self)
        except queue.Empty:
            pass
        flush()
        self.after(100 if self.events.empty() else 10, self.drain)

    # ----------------------------------------------------------------- flows

    def take_over(self) -> None:
        choice = TakeOver(self, better_together_dir()).show()
        if not choice:
            return
        notes = import_better_together(self.manager, choice[0], choice[1])
        self.refresh()
        self.show_page(0)
        text = t("Taken over: {count} profiles.", count=len(self.manager.profiles()))
        if notes:
            text += "\n\n" + "\n".join(say(note) for note in notes)
        messagebox.showinfo(APP_NAME, text, parent=self)

    def update_program(self) -> None:
        """Ask GitHub for the newest release, then offer it."""
        self.work(t("Looking for a new version"), lambda _runner: updates().latest_release(), legendary=False,
                  then=self.offer_update)

    @staticmethod
    def progress(runner: Runner, label: str) -> Callable[[int, int], None]:
        """A progress callback for update.fetch that shows the megabytes in the status line."""
        shown = [-1]

        def report(done: int, total: int) -> None:
            tenth = done * 10 // (1024 * 1024)  # update the line every 0.1 MB, not for every piece
            if tenth == shown[0]:
                return
            shown[0] = tenth
            text = f"{done / 1048576:.1f} / {total / 1048576:.1f} MB" if total else f"{done / 1048576:.1f} MB"
            runner.emit("status", f"{label} … {text}")

        return report

    def offer_update(self, release: "update_module.Release") -> None:
        update = updates()
        if not release.newer:
            messagebox.showinfo(APP_NAME, t("Fog Launch {version} is the newest version.", version=__version__),
                                parent=self)
            return
        notes = release.notes[:1200] + ("…" if len(release.notes) > 1200 else "")
        question = t(
            "Version {new} is available (you have {old}). Install it now? Your profiles and settings are "
            "not touched.",
            new=release.tag,
            old=__version__,
        )
        if notes:
            question += "\n\n" + notes
        if messagebox.askyesno(APP_NAME, question, parent=self):
            self.work(t("Updating Fog Launch"),
                      lambda runner: update.install(release, progress=self.progress(runner, t("Updating Fog Launch")),
                                                    cancel=runner.cancel),
                      legendary=False, then=self.after_update)

    def after_update(self, changed: int) -> None:
        if not changed:
            messagebox.showinfo(APP_NAME, t("Fog Launch is already up to date."), parent=self)
            return
        question = t("{count} files were updated. Restart Fog Launch now to use the new version?", count=changed)
        if messagebox.askyesno(APP_NAME, question, parent=self) and self.close():
            update = updates()
            subprocess.Popen(update.restart_command(), cwd=update.program_dir(), env=update.restart_environment())

    def download_legendary(self) -> None:
        update = updates()
        question = t(
            "Download Legendary {version} from its official GitHub releases? Fog Launch keeps the file only "
            "if its checksum is right.",
            version=update.LEGENDARY_VERSION,
        )
        if messagebox.askyesno(APP_NAME, question, parent=self):
            self.work(t("Downloading Legendary"),
                      lambda runner: update.download_legendary(
                          progress=self.progress(runner, t("Downloading Legendary")), cancel=runner.cancel),
                      legendary=False, then=self.after_legendary)

    def after_legendary(self, path: Path) -> None:
        if self.manager.config.get("legendary") and Path(self.manager.config.get("legendary")) != path:
            self.manager.config.set("legendary", str(path))
        self.refresh()
        self.warm_legendary()
        self.say(t("Legendary saved: {file}", file=path))

    def make_shortcut(self, kind: str, name: str) -> None:
        """PowerShell can take seconds to start, so the shortcut is made in the background."""
        label = f"{APP_NAME} – {name}"
        self.work(t("Creating a shortcut"), lambda _runner: cli.create_shortcut(kind, name, label), legendary=False,
                  then=lambda path: self.say(t("Shortcut created: {file}", file=path)))

    def warm_legendary(self, first: bool = False) -> None:
        """Hash legendary.exe in the background, so the first launch does not wait for it in the window.

        At the start the same thread loads the update code, which the window
        does not need to open, and removes what an update left behind.
        """

        def check() -> None:
            try:
                if first:
                    updates().remove_old_exe()
                self.manager.legendary()
            except Exception:  # noqa: BLE001 - only filling the cache; the real check reports problems
                pass

        threading.Thread(target=check, daemon=True).start()

    def first_start(self) -> None:
        unreadable = self.manager.config.unreadable
        if unreadable:
            messagebox.showwarning(APP_NAME, t(
                "Fog Launch's settings file could not be read, so it starts with empty settings. "
                "Your profiles are not affected. The unreadable file was kept as '{file}'.", file=unreadable),
                parent=self)
        if self.manager.library:
            return
        if better_together_dir():
            question = t("Better Together was used on this PC. Take over its profiles and launch presets now?")
            if messagebox.askyesno(APP_NAME, question, parent=self):
                self.guard(self.take_over)()
                return
        self.show_page(len(self.tabs) - 1)

    def unsaved(self) -> list[str]:
        """The titles of the preset tabs that hold edits which are not saved."""
        return [t(tab.title) for tab in self.tabs if isinstance(tab, PresetTab) and tab.dirty()]

    def close(self) -> bool:
        """Close the window, after asking about work in progress and unsaved edits. False: it stays open.

        A sequence in progress is stopped first, so that it gives the game's
        settings file back writable, and a Legendary that is still starting a
        game is waited for, so that its sign-in is encrypted again. The window
        is gone at once; the program follows within CLOSE_WAIT seconds.
        """
        if self.closing:
            return True
        if self.runner and not confirm(
                t("Fog Launch is still working. Stop it and close? Games that are already running stay open."), self):
            return False
        unsaved = self.unsaved()
        if unsaved and not confirm(
                t("There are changes that are not saved in: {tabs}. Close anyway?", tabs=", ".join(unsaved)), self):
            return False
        self.closing = True
        if self.runner:
            self.runner.stop()
        if self.instance:
            self.instance.release()  # the window is gone for the user: another one may open
        self.withdraw()
        self._leave(time.monotonic() + CLOSE_WAIT)
        return True

    def _leave(self, deadline: float) -> None:
        working = bool(self.worker and self.worker.is_alive())
        waiting = self.manager.encrypting and any(runner.running() for runner in self.runners)
        if (working or waiting) and time.monotonic() < deadline:
            self.after(100, self._leave, deadline)
            return
        self.destroy()

    def destroy(self) -> None:
        """Drop the timers that are still waiting (drain, watch), so none fires into a window that is gone."""
        try:
            for job in self.tk.splitlist(self.tk.call("after", "info")):
                self.tk.call("after", "cancel", job)  # each widget removes its own callbacks when destroyed
        except tk.TclError:
            pass
        super().destroy()


def main() -> None:
    manager = Manager()
    instance = FileLock(manager.config.dir / "window.lock")
    end = time.monotonic() + 3  # a window that is just closing, or restarting after an update, lets go soon
    while not instance.acquire():
        if time.monotonic() >= end:
            set_language(manager.config.get("language") or "auto")
            cli.show_error(t("Fog Launch is already open. Use that window; two windows would overwrite each "
                             "other's settings."))
            return
        time.sleep(0.1)
    app = App(manager)
    app.instance = instance
    app.mainloop()
    instance.release()
