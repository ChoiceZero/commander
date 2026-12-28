"""T3 Code's dark look for the two Tk windows: themed ttk widgets, drawn here, no image files."""
import base64
import pathlib
import struct
import tkinter
import tkinter.font
import zlib
from tkinter import ttk

ROOT = pathlib.Path(__file__).resolve().parent

BG, CARD, FG, MUTED = "#000000", "#111111", "#f5f5f5", "#a1a1a1"
BORDER, INPUT, HOVER, PRIMARY, OK = "#262626", "#2e2e2e", "#1f1f1f", "#346bf1", "#00bc7d"


def _rounded(width, height, radius, fill, border=None, margin=0):
    """A smooth rounded rectangle as PNG data, transparent outside (plus `margin` px on the right)."""
    colour = lambda c: [int(c[i:i + 2], 16) for i in (1, 3, 5)]
    inner, outer = colour(fill), colour(border or fill)
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        for x in range(width + margin):
            dx = max(radius - x - 0.5, x + 0.5 - (width - radius), 0)
            dy = max(radius - y - 0.5, y + 0.5 - (height - radius), 0)
            edge = (dx * dx + dy * dy) ** 0.5 - radius if dx and dy else max(dx, dy) - radius  # < 0 inside
            cover = max(0.0, min(1.0, 0.5 - edge)) if x < width else 0.0
            mix = max(0.0, min(1.0, -edge - 0.5))  # 0 on the border line, 1 inside it
            rows += bytes(round(o + (i - o) * mix) for i, o in zip(inner, outer)) + bytes([round(cover * 255)])
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return base64.b64encode(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", width + margin, height, 8, 6, 0, 0, 0))
                            + chunk(b"IDAT", zlib.compress(bytes(rows))) + chunk(b"IEND", b""))


def window(title):
    root = tkinter.Tk()
    root.title(title)
    root.configure(bg=BG, padx=16, pady=14)
    root.resizable(False, False)
    families = set(tkinter.font.families(root))
    family = next((f for f in ("Inter", "Inter Variable", "Segoe UI", "Noto Sans") if f in families), "TkDefaultFont")
    mono = next((f for f in ("JetBrains Mono", "Consolas", "DejaVu Sans Mono", "Noto Sans Mono") if f in families), "TkFixedFont")
    root.fonts = {"body": (family, -13), "bold": (family, -15, "bold"), "small": (family, -12), "mono": (mono, -12)}
    root.images = []  # Tk drops images nothing refers to

    def image(*shape, **options):
        root.images.append(tkinter.PhotoImage(master=root, data=_rounded(*shape, **options)))
        return root.images[-1]

    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background=BG, foreground=FG, font=root.fonts["body"], focuscolor=FG)
    # name: (fill, border, hover fill, text)
    for name, (fill, border, hover, text) in {"TButton": (CARD, INPUT, HOVER, FG),
                                             "Primary.TButton": (PRIMARY, PRIMARY, "#4a7df5", "#ffffff")}.items():
        element = name + ".box"
        style.element_create(element, "image", image(32, 32, 8, fill, border),
                             ("disabled", image(32, 32, 8, CARD if name == "TButton" else "#1c2f5c", BORDER)),
                             ("focus", image(32, 32, 8, fill, FG)), ("active", image(32, 32, 8, hover, border)),
                             border=10, padding=0, sticky="nsew")
        style.layout(name, [(element, {"sticky": "nsew", "children": [
            ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
        # The corners outside the rounded box show the widget's background, so it must match what is behind.
        for variant, behind in ((name, BG), ("Card." + name, CARD)):
            style.configure(variant, padding=(14, 7), background=behind, foreground=text, anchor="center")
            style.map(variant, foreground=[("disabled", "#6f6f6f")], background=[("disabled", behind), ("active", behind)])
    for name, background in (("Card.TFrame", CARD),):
        style.element_create("Card.box", "image", image(40, 40, 12, background, BORDER), border=14, padding=0, sticky="nsew")
        style.layout(name, [("Card.box", {"sticky": "nsew"})])
    style.element_create("Field.box", "image", image(32, 32, 8, CARD, INPUT), ("focus", image(32, 32, 8, CARD, PRIMARY)),
                         border=10, padding=0, sticky="nsew")
    style.layout("TEntry", [("Field.box", {"sticky": "nsew", "children": [
        ("Entry.padding", {"sticky": "nsew", "children": [("Entry.textarea", {"sticky": "nsew"})]})]})])
    style.configure("TEntry", padding=(10, 6), foreground=FG, insertcolor=FG)
    # a checkbox drawn as a switch: track and knob composed by Tk itself
    off, on = image(32, 18, 9, INPUT, margin=8), image(32, 18, 9, PRIMARY, margin=8)
    knob = image(14, 14, 7, "#ffffff")
    off.tk.call(off, "copy", knob, "-to", 2, 2, "-compositingrule", "overlay")
    on.tk.call(on, "copy", knob, "-to", 16, 2, "-compositingrule", "overlay")
    style.element_create("Switch.knob", "image", off, ("selected", on), sticky="w")
    for name, background in (("Switch.TCheckbutton", BG), ("Card.Switch.TCheckbutton", CARD)):
        style.layout(name, [("Checkbutton.padding", {"sticky": "nsew", "children": [
            ("Switch.knob", {"side": "left"}), ("Checkbutton.label", {"side": "left"})]})])
        style.configure(name, background=background, padding=(0, 3))
        style.map(name, background=[("active", background)], foreground=[("focus", "#ffffff")])
    style.configure("TLabel", background=BG)
    style.configure("Muted.TLabel", foreground=MUTED, font=root.fonts["small"])
    style.configure("Title.TLabel", font=root.fonts["bold"])
    root.dot_on, root.dot_off = image(8, 8, 4, OK, margin=6), image(8, 8, 4, MUTED, margin=6)
    # Drawn from assets/icon.svg: Tk reads PNG, not SVG.
    root.logo = tkinter.PhotoImage(master=root, file=ROOT / "assets" / "icon-26.png")
    root.iconphoto(True, tkinter.PhotoImage(master=root, file=ROOT / "assets" / "icon-128.png"))
    return root


def header(root, title):
    """The title row. Returns it so a status can be packed on its right."""
    row = ttk.Frame(root)
    row.pack(fill="x", pady=(0, 10))
    mark = ttk.Label(row, image=root.logo)
    mark.pack(side="left", padx=(0, 10))
    ttk.Label(row, text=title, style="Title.TLabel").pack(side="left")
    return row


def card(root, **pack):
    frame = ttk.Frame(root, style="Card.TFrame", padding=10)
    frame.pack(fill="x", **pack)
    return frame


def flat(widget_class, parent, **options):
    """A plain Tk Listbox or Text coloured to sit on a card."""
    return widget_class(parent, bg=CARD, fg=FG, bd=0, relief="flat", highlightthickness=0,
                        selectbackground=PRIMARY, selectforeground="#ffffff", **options)
