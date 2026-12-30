"""The Android app's Material 3 look for the two Tk windows: themed ttk widgets, drawn here.
Also what both windows share: the settings menu and the dialog for unexpected errors."""
import base64
import functools
import pathlib
import struct
import subprocess
import sys
import tkinter
import tkinter.font
import webbrowser
import zlib
from tkinter import filedialog, messagebox, ttk

import prefs
from prefs import t

from server import find_browser

ROOT = pathlib.Path(__file__).resolve().parent

# The same colours as theme.css.
BG, CARD, HIGH, FG, MUTED = "#000000", "#1a1a1a", "#222222", "#f5f5f5", "#a1a1a1"
OUTLINE, HOVER, PRIMARY, OK = "#3a3a3a", "#262626", "#346bf1", "#22c55e"
TONAL, TONAL_HOVER, ON_TONAL = "#1a2a55", "#22356a", "#dce5ff"
PRIMARY_HOVER, PRIMARY_OFF, DISABLED = "#4a7df5", "#1c2f5c", "#6f6f6f"
LIGHT = dict(BG="#fcfcfc", CARD="#f1f1f3", HIGH="#e9e9ec", FG="#18181b", MUTED="#71717b", OUTLINE="#a1a1aa",
             HOVER="#e4e4e7", PRIMARY="#1b4ed8", OK="#16a34a", TONAL="#dce5ff", TONAL_HOVER="#cfdbfd",
             ON_TONAL="#0b2070", PRIMARY_HOVER="#2a5fe8", PRIMARY_OFF="#b4c3ee", DISABLED="#a1a1aa")
WIDTH = 420  # of the column both windows lay their widgets in
# A segmented list: large corners outside, small ones where rows meet. name: (top radius, bottom radius)
SEGMENTS = {"Card": (20, 20), "First": (20, 4), "Middle": (4, 4), "Last": (4, 20)}


def positions(count):
    """The segment style of each of `count` stacked rows."""
    return ["Card"] if count == 1 else ["First", *["Middle"] * (count - 2), "Last"][:count]


@functools.cache
def _rounded(width, height, radius, fill, border=None, margin=0):
    """A smooth rounded rectangle as PNG data, transparent outside (plus `margin` px on the right).
    `radius` is one number, or (top, bottom)."""
    colour = lambda c: [int(c[i:i + 2], 16) for i in (1, 3, 5)]
    inner, outer = colour(fill), colour(border or fill)
    @functools.cache  # the straight middle is the same pixel again and again
    def pixel(dx, dy, r):
        edge = (dx * dx + dy * dy) ** 0.5 - r if dx and dy else max(dx, dy) - r  # < 0 inside
        mix = max(0.0, min(1.0, -edge - 0.5))  # 0 on the border line, 1 inside it
        return bytes(round(o + (i - o) * mix) for i, o in zip(inner, outer)) + bytes([round(max(0.0, min(1.0, 0.5 - edge)) * 255)])
    rows = bytearray()
    for y in range(height):
        r = radius if isinstance(radius, int) else radius[y >= height / 2]
        dy = max(r - y - 0.5, y + 0.5 - (height - r), 0)
        rows += b"\0" + b"".join(pixel(max(r - x - 0.5, x + 0.5 - (width - r), 0), dy, r) for x in range(width)) + bytes(4 * margin)
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return base64.b64encode(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", width + margin, height, 8, 6, 0, 0, 0))
                            + chunk(b"IDAT", zlib.compress(bytes(rows))) + chunk(b"IEND", b""))


def window(title):
    if not prefs.dark():
        globals().update(LIGHT)
    root = tkinter.Tk()
    root.report_callback_exception = lambda kind, error, trace: crashed(error)
    root.title(title)
    root.configure(bg=BG, padx=24, pady=16)
    root.resizable(False, False)
    families = set(tkinter.font.families(root))
    family = next((f for f in ("Roboto", "Inter", "Segoe UI", "Noto Sans") if f in families), "TkDefaultFont")
    mono = next((f for f in ("Roboto Mono", "Consolas", "DejaVu Sans Mono", "Noto Sans Mono") if f in families), "TkFixedFont")
    root.fonts = {"body": (family, -14), "bold": (family, -14, "bold"), "small": (family, -12),
                  "title": (family, -28, "bold"), "headline": (family, -20, "bold"), "mono": (mono, -12)}
    root.images = []  # Tk drops images nothing refers to
    ttk.Frame(root, width=WIDTH).pack()  # holds the column open

    def image(*shape, **options):
        root.images.append(tkinter.PhotoImage(master=root, data=_rounded(*shape, **options)))
        return root.images[-1]

    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background=BG, foreground=FG, font=root.fonts["body"], focuscolor=FG)

    def button(name, behind, text, normal, disabled, focus, active, size, border, **options):
        """A button drawn from four images. `behind` shows outside its corners, so must match what is there."""
        element = name + ".box"
        style.element_create(element, "image", normal, ("disabled", disabled), ("focus", focus),
                             ("active", active), width=size[0], height=size[1], border=border, padding=0,
                             sticky="nsew")
        style.layout(name, [(element, {"sticky": "nsew", "children": [
            ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
        style.configure(name, background=behind, foreground=text, font=root.fonts["bold"], anchor="center", **options)
        style.map(name, foreground=[("disabled", DISABLED)], background=[("disabled", behind), ("active", behind)])

    pill = lambda fill, border=None: image(48, 44, 22, fill, border)
    # name: (fill, hover fill, disabled fill, text). Tonal is the default, filled the main action.
    for name, (fill, hover, off, text) in {
            "TButton": (TONAL, TONAL_HOVER, CARD, ON_TONAL),
            "Primary.TButton": (PRIMARY, PRIMARY_HOVER, PRIMARY_OFF, "#ffffff"),
            "Light.TButton": (LIGHT["TONAL"], LIGHT["TONAL_HOVER"], CARD, LIGHT["ON_TONAL"]),  # light in both themes
            "Text.TButton": (BG, CARD, BG, PRIMARY)}.items():
        button(name, BG, text, pill(fill), pill(off), pill(fill, FG), pill(hover), (48, 44), (23, 21),
               padding=(16, 0))
    for name, radii in SEGMENTS.items():
        segment = lambda fill, border=None: image(48, 48, radii, fill, border)
        style.element_create(name + ".panel", "image", segment(CARD), border=21, padding=0, sticky="nsew")
        style.layout(name + ".TFrame", [(name + ".panel", {"sticky": "nsew"})])
        button(name + ".Row.TButton", BG, FG, segment(CARD), segment(CARD), segment(CARD, PRIMARY), segment(HIGH),
               (48, 48), 21, padding=(16, 6))
        style.configure(name + ".Row.TButton", anchor="w", justify="left", font=root.fonts["body"])
    root.bind_class("TButton", "<Return>", lambda event: event.widget.invoke())
    style.element_create("Field.box", "image", image(40, 44, 16, BG, OUTLINE), ("focus", image(40, 44, 16, BG, PRIMARY)),
                         border=(18, 21), padding=0, sticky="nsew")
    style.layout("TEntry", [("Field.box", {"sticky": "nsew", "children": [
        ("Entry.padding", {"sticky": "nsew", "children": [("Entry.textarea", {"sticky": "nsew"})]})]})])
    style.configure("TEntry", padding=(16, 12), foreground=FG, insertcolor=FG)

    # A checkbox drawn as Material's switch: a small thumb in an outlined track, a large one in a filled track.
    def switch(track, border, thumb, size, x):
        picture = tkinter.PhotoImage(master=root, width=64, height=32)  # 12 px of space before the track
        for part, left, top in ((image(52, 32, 16, border), 12, 0), (image(48, 28, 14, track), 14, 2),
                                (image(size, size, size // 2, thumb), 12 + x, (32 - size) // 2)):
            picture.tk.call(picture, "copy", part, "-to", left, top, "-compositingrule", "overlay")
        root.images.append(picture)
        return picture

    off, on = switch(HIGH, OUTLINE, MUTED, 16, 8), switch(PRIMARY, PRIMARY, "#ffffff", 24, 24)
    style.element_create("Switch.knob", "image", off, ("selected", on), sticky="")
    style.layout("Switch.TCheckbutton", [("Checkbutton.padding", {"sticky": "nsew", "children": [
        ("Switch.knob", {"side": "right"}), ("Checkbutton.label", {"side": "left"})]})])
    style.configure("Switch.TCheckbutton", background=CARD, padding=0)
    style.map("Switch.TCheckbutton", background=[("active", CARD)], foreground=[("focus", PRIMARY)])
    style.configure("TLabel", background=BG)
    style.configure("Muted.TLabel", foreground=MUTED, font=root.fonts["small"])
    style.configure("Section.TLabel", foreground=PRIMARY, font=root.fonts["bold"])
    style.configure("Title.TLabel", font=root.fonts["title"])
    style.configure("Headline.TLabel", font=root.fonts["headline"])
    style.configure("Fingerprint.TLabel", background=CARD, font=root.fonts["mono"])
    root.dot_on, root.dot_off = image(8, 8, 4, OK, margin=8), image(8, 8, 4, MUTED, margin=8)
    # Drawn from assets/icon.svg: Tk reads PNG, not SVG.
    root.logo = tkinter.PhotoImage(master=root, file=ROOT / "assets" / "icon-56.png")
    root.iconphoto(True, tkinter.PhotoImage(master=root, file=ROOT / "assets" / "icon-128.png"))
    return root


def header(root, title):
    """The mark over a large title, or beside it where the screen is short."""
    short = root.winfo_screenheight() < 900
    row = ttk.Frame(root)
    row.pack(fill="x", pady=(0, 12))
    side = "left" if short else "top"
    ttk.Label(row, image=root.logo).pack(side=side, anchor="w")
    ttk.Label(row, text=title, style="Title.TLabel").pack(side=side, anchor="w", padx=(12 if short else 0, 0),
                                                          pady=(0 if short else 8, 0))


def switches(parent, items):
    """Segmented rows, one switch each. `items`: (text, variable, command)."""
    for (text, variable, command), position in zip(items, positions(len(items))):
        row = ttk.Frame(parent, style=position + ".TFrame", padding=(16, 6))
        row.pack(fill="x", pady=1)
        ttk.Checkbutton(row, text=text, variable=variable, command=command,
                        style="Switch.TCheckbutton").pack(fill="x")


def card(root, **pack):
    frame = ttk.Frame(root, style="Card.TFrame", padding=16)
    frame.pack(fill="x", **pack)
    return frame


def flat(widget_class, parent, **options):
    """A plain Tk Listbox or Text coloured to sit on a card."""
    return widget_class(parent, bg=CARD, fg=FG, bd=0, relief="flat", highlightthickness=0,
                        selectbackground=PRIMARY, selectforeground="#ffffff", **options)


def crashed(error):
    """The last resort: say so, and offer a bug report that holds no names or addresses."""
    sys.__excepthook__(type(error), error, error.__traceback__)
    if messagebox.askyesno("Commander", t("tk.error", error=type(error).__name__), icon="error"):
        webbrowser.open(prefs.bug_link(type(error).__name__))


def open_help():
    page, browser = prefs.help_page().as_uri(), find_browser()
    if browser:
        subprocess.Popen([browser, f"--app={page}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        webbrowser.open(page)


def _import(root, reload):
    path = filedialog.askopenfilename(parent=root, filetypes=[("JSON", "*.json")])
    if not path:
        return
    try:
        desktop = prefs.parse_import(pathlib.Path(path).read_text(encoding="utf-8")[:100_001])
    except (OSError, UnicodeError):
        desktop = "data.invalid"
    if isinstance(desktop, str):
        return messagebox.showerror("Commander", t(desktop), parent=root)
    dialog = tkinter.Toplevel(root, bg=BG, padx=24, pady=20)
    dialog.title(t("data.import"))
    dialog.transient(root)

    def done(replace):
        prefs.apply_import(desktop, replace)
        messagebox.showinfo("Commander", t("data.imported") + " " + t("tk.reopen"), parent=dialog)
        reload()

    for text, action in (("data.merge", lambda: done(False)), ("data.replace", lambda: done(True)),
                         ("cancel", dialog.destroy)):
        ttk.Button(dialog, text=t(text), command=action).pack(fill="x", pady=4)


def settings(root, parent, reload, before_clear=lambda: None):
    """The settings button. `reload` closes the window without saving, after its data changed."""
    chosen = prefs.read("settings")
    colours = dict(bg=CARD, fg=FG, activebackground=HIGH, activeforeground=FG, selectcolor=FG, bd=0, tearoff=0)
    menu = tkinter.Menu(root, **colours)

    def choose(name, value):
        prefs.save("settings", **{name: value})
        messagebox.showinfo("Commander", t("tk.reopen"), parent=root)

    for label, name, options in (
            ("settings.language", "lang", [(code, table["language.name"]) for code, table in prefs.STRINGS.items()]),
            ("settings.theme", "theme", [("", t("settings.system")), ("light", t("theme.light")),
                                         ("dark", t("theme.dark"))])):
        submenu = tkinter.Menu(menu, **colours)
        current = tkinter.StringVar(root, chosen.get(name, "") if name == "theme" else prefs.language())
        for value, text in options:
            submenu.add_radiobutton(label=text, value=value, variable=current,
                                    command=lambda name=name, value=value: choose(name, value))
        submenu.variable = current  # Tk does not keep it
        menu.add_cascade(label=t(label), menu=submenu)

    def export():
        path = filedialog.asksaveasfilename(parent=root, initialfile="commander-settings.json",
                                            defaultextension=".json", filetypes=[("JSON", "*.json")])
        if path:
            try:
                pathlib.Path(path).write_text(prefs.export_text(), encoding="utf-8")
            except OSError as error:
                messagebox.showerror("Commander", str(error), parent=root)

    def clear():
        if messagebox.askyesno("Commander", t("tk.confirmClear"), default="no", parent=root):
            before_clear()
            if prefs.clear():
                messagebox.showinfo("Commander", t("data.cleared"), parent=root)
            else:
                messagebox.showerror("Commander", t("tk.clearFailed"), parent=root)
            reload()

    menu.add_separator()
    menu.add_command(label=t("help.about"), command=open_help)
    menu.add_separator()
    menu.add_command(label=t("data.export"), command=export)
    menu.add_command(label=t("data.import"), command=lambda: _import(root, reload))
    menu.add_command(label=t("data.clear"), command=clear)
    button = ttk.Button(parent, text=t("nav.settings"),
                        command=lambda: menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height()))
    return button
