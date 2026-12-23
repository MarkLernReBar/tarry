#!/usr/bin/env python3
"""Builds plugin/app/look.css from look.src.css and the fonts beside it. Run: python3 tools/look.py"""
import base64, os, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
# The mark: an open ring where the work was promised, a lit one where it will land.
MARK = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 420 120'><defs><linearGradient id='g'><stop stop-color='#94a7ab' stop-opacity='0'/><stop offset='.4' stop-color='#94a7ab' stop-opacity='.7'/></linearGradient></defs>"
        "<rect y='59' width='128' height='2' fill='url(#g)'/><ellipse cx='190' cy='60' rx='62' ry='17' fill='none' stroke='#cfdcdc' stroke-width='2.5'/><path d='M252 60h32' stroke='#ff7f45' stroke-width='2.5' stroke-dasharray='2 6' stroke-linecap='round'/><ellipse cx='346' cy='60' rx='62' ry='17' fill='#ff7f45'/></svg>")


def main():
    with open(os.path.join(HERE, "look.src.css"), encoding="utf-8") as f:
        css = f.read()
    for fam, f, w in (("Display", "libre-caslon-condensed-latin-ext-500-normal", "500"), ("Display", "libre-caslon-condensed-latin-500-normal", "500"),
                      ("Text", "instrument-sans-latin-ext-wght-normal", "400 700"), ("Text", "instrument-sans-latin-wght-normal", "400 700")):
        rng = "U+100-2BA,U+1E00-1EFF,U+20A0-20AB,U+20AD-20C0" if "-ext-" in f else "U+0-FF,U+131,U+152-153,U+2BB-2BC,U+2C6,U+2DA,U+2DC,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215"
        with open(os.path.join(HERE, "fonts", f + ".woff2"), "rb") as b:
            css += "@font-face{font-family:\"Tarry %s\";font-weight:%s;font-display:swap;unicode-range:%s;src:url(data:font/woff2;base64,%s) format(\"woff2\")}\n" % (fam, w, rng, base64.b64encode(b.read()).decode())
    css = css.replace("__MARK__", "url(\"data:image/svg+xml,%s\")" % urllib.parse.quote(MARK, safe=" '=:/,;().-"))
    with open(os.path.join(HERE, "..", "plugin", "app", "look.css"), "w", encoding="utf-8") as f:
        f.write(css)
    print("%d KB" % (len(css) // 1024))


if __name__ == "__main__":
    main()
