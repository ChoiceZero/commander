#!/usr/bin/env python3
"""Everything the pages share: app.json, the languages, and pages.html as one self-contained file.

The server serves them as it runs. The Android builds call this to put the pages and the strings in the APKs:
  python3 bundle.py --out DIR [--version 1.2.3] [--notices FILE]
The iPhone app gets its pages from the host, so it only needs the strings:
  python3 bundle.py --ios DIR
"""
import argparse
import base64
import json
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent


def read(*parts):
    return ROOT.joinpath(*parts).read_text(encoding="utf-8")


def app(version=None):
    info = json.loads(read("app.json"))
    if version:
        info["version"] = version
    return info


def strings():
    return {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in sorted((ROOT / "i18n").glob("*.json"))}


def literal(value):
    """JSON that is safe inside a <script> element."""
    return json.dumps(value, ensure_ascii=False).replace("<", "\\u003c")


def script(info=None):
    """common.js, with what it needs in front."""
    return f"const APP = {literal(info or app())}, STRINGS = {literal(strings())};\n" + read("common.js")


def docs():
    """{language: {help, tutorials, privacy}}. The English privacy policy is PRIVACY.md itself."""
    return {lang: {name: read("PRIVACY.md") if (lang, name) == ("en", "privacy") else read("docs", lang, f"{name}.md")
                   for name in ("help", "tutorials", "privacy")} for lang in strings()}


def page(info=None, notices=None):
    if notices is None:  # a release build writes the licenses of what it bundles here
        path = ROOT / "THIRD_PARTY.txt"
        notices = path.read_text(encoding="utf-8") if path.exists() else ""
    icon = base64.b64encode((ROOT / "assets" / "icon.svg").read_bytes()).decode()
    text = read("pages.html")
    for marker, value in (("__STYLE__", read("theme.css").replace("url(/icon.svg)", "none")),
                          ("__ICON__", "data:image/svg+xml;base64," + icon),
                          ("__LICENSE__", literal(read("LICENSE"))), ("__NOTICES__", literal(notices)),
                          ("__DOCS__", literal(docs())), ("__SCRIPT__", script(info))):
        text = text.replace(marker, value)
    return text


def android_strings(folder):
    """res/values*/strings.xml from the "android." keys, so that translators edit one place."""
    for lang, table in strings().items():
        lines = []
        for key, value in table.items():
            if key.startswith("android."):
                value = escape(value).replace("\\", "\\\\").replace("'", "\\'").replace('"', '\\"')
                lines.append(f'    <string name="{key.split(".", 1)[1]}">{value}</string>')
        values = folder / ("values" if lang == "en" else f"values-{lang}")
        values.mkdir(parents=True, exist_ok=True)
        (values / "strings.xml").write_text('<?xml version="1.0" encoding="utf-8"?>\n<resources>\n'
                                            + "\n".join(lines) + "\n</resources>\n", encoding="utf-8")


def ios_strings(folder):
    """*.lproj/Localizable.strings from the same keys as the Android app's."""
    for lang, table in strings().items():
        path = folder / f"{lang}.lproj" / "Localizable.strings"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(f"{json.dumps(key.split('.', 1)[1])} = {json.dumps(value, ensure_ascii=False)};\n"
                                for key, value in table.items() if key.startswith("android.")), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    where = parser.add_mutually_exclusive_group(required=True)
    where.add_argument("--out", type=Path, help="gets assets/pages.html and res/values*/")
    where.add_argument("--ios", type=Path, help="gets *.lproj/Localizable.strings")
    parser.add_argument("--version")
    parser.add_argument("--notices", type=Path, help="third-party licenses to show")
    args = parser.parse_args()
    if args.ios:
        return ios_strings(args.ios)
    notices = args.notices.read_text(encoding="utf-8") if args.notices else ""
    (args.out / "assets").mkdir(parents=True, exist_ok=True)
    (args.out / "assets" / "pages.html").write_text(page(app(args.version), notices), encoding="utf-8")
    android_strings(args.out / "res")


if __name__ == "__main__":
    main()
