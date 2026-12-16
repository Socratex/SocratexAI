#!/usr/bin/env python3
"""Render the mermaid mindmap of a STATUS-MAP.md into one self-contained HTML file with pan and zoom.

The .md stays the source of truth (agents edit it, git diffs it). The .html is generated.
Rendering: headless Chrome loads the vendored Mermaid bundle (no network), the SVG is read
back from the DOM and wrapped with a small pan/zoom viewer (wheel, drag, buttons, double click = fit).

Usage:
    status_map_render.py PATH/STATUS-MAP.md [--out PATH/STATUS-MAP.html] [--chrome BIN]
"""

from __future__ import annotations

import argparse
import html
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
MERMAID = HERE.parent / "vendor" / "mermaid" / "mermaid.min.js"
MARK_A, MARK_B = "<<<SVG-START>>>", "<<<SVG-END>>>"

PAGE = """<!doctype html><html><body><pre id="src" style="display:none">{src}</pre>
<pre id="out"></pre>
<script src="{mermaid}"></script>
<script>
(async () => {{
  const out = document.getElementById('out');
  try {{
    mermaid.initialize({{startOnLoad: false, theme: 'dark', maxTextSize: 900000}});
    const text = document.getElementById('src').textContent;
    const r = await mermaid.render('map', text);
    out.textContent = '{a1}' + '{a2}' + r.svg + '{b1}' + '{b2}';
  }} catch (e) {{
    out.textContent = '{a1}' + '{a2}' + 'ERROR ' + (e && e.message ? e.message : e) + '{b1}' + '{b2}';
  }}
}})();
</script></body></html>"""

VIEWER = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<style>
html,body{{margin:0;height:100%;background:#1e1e1e;color:#ddd;font-family:system-ui,sans-serif;overflow:hidden}}
#bar{{position:fixed;top:8px;left:8px;z-index:2;display:flex;gap:6px;align-items:center;
  background:#2b2b2b;border:1px solid #444;border-radius:6px;padding:4px 8px;font-size:13px}}
#bar button{{background:#3a3a3a;color:#eee;border:1px solid #555;border-radius:4px;padding:2px 9px;cursor:pointer;font-size:15px}}
#view{{position:absolute;inset:0;cursor:grab}}
#view.drag{{cursor:grabbing}}
#stage{{position:absolute;left:0;top:0;transform-origin:0 0}}
</style></head><body>
<div id="bar"><b>{title}</b><button id="zi" title="zoom in">+</button><button id="zo" title="zoom out">&minus;</button>
<button id="fit" title="fit to window">fit</button><span id="pct"></span>
<span style="color:#888">wheel = zoom, drag = move, double click = fit</span></div>
<div id="view"><div id="stage">{svg}</div></div>
<script>
const view=document.getElementById('view'), stage=document.getElementById('stage');
const svg=stage.querySelector('svg');
const vb=svg.viewBox.baseVal; const W=vb.width||svg.getBoundingClientRect().width, H=vb.height||svg.getBoundingClientRect().height;
svg.removeAttribute('style'); svg.setAttribute('width',W); svg.setAttribute('height',H);
let s=1,x=0,y=0;
const pct=document.getElementById('pct');
function apply(){{stage.style.transform=`translate(${{x}}px,${{y}}px) scale(${{s}})`;pct.textContent=Math.round(s*100)+'%';}}
function fit(){{const vw=view.clientWidth,vh=view.clientHeight;s=Math.min(vw/W,vh/H)*0.95;x=(vw-W*s)/2;y=(vh-H*s)/2;apply();}}
function zoomAt(f,cx,cy){{const ns=Math.min(20,Math.max(0.05,s*f));x=cx-(cx-x)*(ns/s);y=cy-(cy-y)*(ns/s);s=ns;apply();}}
view.addEventListener('wheel',e=>{{e.preventDefault();zoomAt(e.deltaY<0?1.15:1/1.15,e.clientX,e.clientY);}},{{passive:false}});
let d=null;
view.addEventListener('pointerdown',e=>{{d={{px:e.clientX,py:e.clientY,x,y}};view.classList.add('drag');view.setPointerCapture(e.pointerId);}});
view.addEventListener('pointermove',e=>{{if(!d)return;x=d.x+e.clientX-d.px;y=d.y+e.clientY-d.py;apply();}});
view.addEventListener('pointerup',()=>{{d=null;view.classList.remove('drag');}});
view.addEventListener('dblclick',fit);
document.getElementById('fit').onclick=fit;
document.getElementById('zi').onclick=()=>zoomAt(1.3,view.clientWidth/2,view.clientHeight/2);
document.getElementById('zo').onclick=()=>zoomAt(1/1.3,view.clientWidth/2,view.clientHeight/2);
addEventListener('resize',fit); fit();
</script></body></html>"""


def find_chrome(explicit: str | None) -> str:
    for c in [explicit, "google-chrome", "google-chrome-stable", "chromium", "chromium-browser"]:
        if c and shutil.which(c):
            return shutil.which(c)  # type: ignore[return-value]
    sys.exit("no Chrome found: pass --chrome BIN")


def extract_mermaid(md: str) -> str:
    m = re.search(r"```mermaid\n(.*?)\n```", md, re.S)
    if not m:
        sys.exit("no ```mermaid block in the file")
    return m.group(1)


def render_svg(mm: str, chrome: str) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "render.html"
        page.write_text(
            PAGE.format(src=html.escape(mm), mermaid=MERMAID.as_uri(), a1=MARK_A[:8], a2=MARK_A[8:], b1=MARK_B[:8], b2=MARK_B[8:]),
            encoding="utf-8",
        )
        cmd = [chrome, "--headless=new", "--disable-gpu", "--no-sandbox", "--allow-file-access-from-files",
               "--virtual-time-budget=30000", "--dump-dom", page.as_uri()]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    dom = html.unescape(res.stdout)
    m = re.search(re.escape(MARK_A) + r"(.*?)" + re.escape(MARK_B), dom, re.S)
    if not m:
        sys.exit("render failed: no SVG in the page output\n" + res.stderr[-500:])
    svg = m.group(1)
    if svg.startswith("ERROR"):
        sys.exit("mermaid error: " + svg[6:])
    return svg


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("md")
    ap.add_argument("--out")
    ap.add_argument("--chrome")
    a = ap.parse_args()
    src = Path(a.md)
    if not MERMAID.is_file():
        sys.exit(f"missing {MERMAID}")
    svg = render_svg(extract_mermaid(src.read_text(encoding="utf-8")), find_chrome(a.chrome))
    title = re.search(r"^title:\s*(.+)$", src.read_text(encoding="utf-8"), re.M)
    out = Path(a.out) if a.out else src.with_suffix(".html")
    out.write_text(VIEWER.format(title=html.escape(title.group(1) if title else src.stem), svg=svg), encoding="utf-8")
    print(f"wrote {out} ({out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
