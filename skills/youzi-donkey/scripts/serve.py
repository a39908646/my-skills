# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "beautifulsoup4>=4.12.0",
#     "lxml>=5.0.0",
#     "premailer>=3.10.0",
# ]
# ///
"""本地可编辑预览：在浏览器里改字，样式不会坏，改完一键推到同一篇草稿。

为什么不是「在公众号编辑器里改」
--------------------------------
微信公众号编辑器（ProseMirror）只对**注入进去的内联样式**负责，不对**你的编辑动作**负责：
回车分段丢样式、跨段合并取其一、并排卡片塌掉。所以那里的编辑必然破坏排版。

这里的做法：
  · 页面按最终排版渲染（和草稿里一模一样，样式是编译期内联出来的）
  · 每个文字块可以就地编辑，但只能改文字 —— 结构、卡片、样式都在编译层，动不到
  · 保存时只把**改过的那几个块的文字**按 data-eid 写回语义源，然后重新编译
  · 推送沿用 publish.py：`isNew=0 & appmsgid=…` 覆盖同一篇草稿，不再新建

用法：
  uv run scripts/serve.py --html draft.html --theme warm
  uv run scripts/serve.py --html draft.html --theme warm --fidelity safe --port 8765

打开它打印的地址即可。Ctrl+S 保存，右上角按钮推到草稿箱。
"""

from __future__ import annotations

import argparse
import html as htmllib
import json
import os
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import blocks as blocklib  # noqa: E402
import publish as publib  # noqa: E402
import source as sourcelib  # noqa: E402

STATE_LOCK = threading.Lock()
STATE: dict = {
    "html": "",
    "theme": "default",
    "fidelity": "rich",
    "title": "",
    "author": "",
    "draft_id": "",
    "saved_at": "",
    "blocks_seen": [],
    "job": {"state": "idle", "log": [], "started_at": None, "draft_id": ""},
}
SRC_PATH: Path | None = None


# --------------------------------------------------------------------------- #
# 编译
# --------------------------------------------------------------------------- #
def theme_css_path(theme: str) -> Path:
    root = HERE.parent / "templates"
    name = "theme.css" if theme in ("default", "elegant") else f"theme-{theme}.css"
    path = root / name
    if not path.is_file():
        available = sorted(
            c.stem[len("theme-"):] if c.stem.startswith("theme-") else "default"
            for c in root.glob("theme*.css")
        )
        raise SystemExit(f"没有主题 {theme}（可用：{', '.join(available)}）")
    return path


def compile_page() -> str:
    """语义源 → 展开块 → 内联样式 → 带编辑器的整页 HTML。"""
    assert SRC_PATH is not None
    soup = sourcelib.parse(SRC_PATH)
    # 首次给源稿补 data-eid 并落盘，之后 id 就稳定了。
    # 注意别用 ensure_eids() 的返回值判断「要不要落盘」：parse() 内部已经补过一遍，
    # 这里拿到的 added 永远是 0（踩过，导致 id 只在内存里、保存时对不上号）。
    if 'data-eid="' not in SRC_PATH.read_text(encoding="utf-8-sig"):
        sourcelib.save(SRC_PATH, soup)
        soup = sourcelib.parse(SRC_PATH)

    block_names = blocklib.expand(soup, fidelity=STATE["fidelity"])
    body = soup.find("body")
    frag = body.decode_contents() if body else str(soup)

    css_text = theme_css_path(STATE["theme"]).read_text(encoding="utf-8")
    if STATE["fidelity"] == "safe":
        css_text += "\n" + blocklib.safe_css(STATE["theme"])

    inlined = publib.inline_css(frag, css_text)

    # 本地图片：编辑器页是本机文件，file:// 直接显示，不用上传
    try:
        images = publib.collect_images(frag, SRC_PATH.parent)
        local = [i for i in images if i["kind"] in ("file", "data")]
        inlined = publib.rewrite_preview_images(inlined, local)
    except Exception:
        pass

    # 给每个可编辑块补上「原文快照 + 标签名」，保存时用来检测源稿被别人改过
    probe = sourcelib.parse(SRC_PATH)
    blocklib.expand(probe, fidelity=STATE["fidelity"])
    snap = {}
    for tag in probe.find_all(attrs={"data-eid": True}):
        eid = str(tag.get("data-eid"))
        snap[eid] = {"tag": tag.name, "text": tag.get_text(" ", strip=True)}

    page = EDITOR_PAGE
    page = page.replace("%%BODY%%", inlined)
    page = page.replace("%%SNAP%%", json.dumps(snap, ensure_ascii=False))
    page = page.replace("%%META%%", json.dumps({
        "source": str(SRC_PATH),
        "theme": STATE["theme"],
        "fidelity": STATE["fidelity"],
        "title": STATE["title"],
        "draft_id": STATE["draft_id"],
        "blocks": sorted(set(block_names)),
        "saved_at": STATE["saved_at"],
    }, ensure_ascii=False))
    return page


def read_title() -> str:
    assert SRC_PATH is not None
    soup = sourcelib.parse(SRC_PATH)
    h1 = soup.find("h1")
    return h1.get_text(" ", strip=True) if h1 else ""


# --------------------------------------------------------------------------- #
# 推送（后台线程）
# --------------------------------------------------------------------------- #
def push_job(args_payload: dict) -> None:
    def log(line: str) -> None:
        with STATE_LOCK:
            STATE["job"]["log"].append(line.rstrip())

    with STATE_LOCK:
        STATE["job"] = {"state": "running", "log": [], "started_at": time.time(), "draft_id": ""}
    cmd = [
        sys.executable, str(HERE / "publish.py"),
        "--html", str(SRC_PATH),
        "--theme", STATE["theme"],
        "--fidelity", STATE["fidelity"],
        "--save", "--yes",
    ]
    if STATE["title"]:
        cmd += ["--title", STATE["title"]]
    if STATE["author"]:
        cmd += ["--author", STATE["author"]]
    if STATE["draft_id"]:
        cmd += ["--draft-id", STATE["draft_id"]]
    elif STATE["title"]:
        cmd += ["--update"]          # 按标题找同名草稿，找到就更新
    log("$ " + " ".join(Path(c).name if i == 0 else c for i, c in enumerate(cmd)))
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace", bufsize=1,
                                cwd=str(HERE.parent))
        for line in proc.stdout or []:
            log(line)
        code = proc.wait()
        ok = code == 0
        with STATE_LOCK:
            STATE["job"]["state"] = "done" if ok else "error"
            STATE["saved_at"] = time.strftime("%H:%M:%S")
        log(f"—— {'成功' if ok else '失败'}（退出码 {code}）")
    except Exception as exc:  # pragma: no cover
        log(f"!!! 推送崩了：{exc}")
        log(traceback.format_exc(limit=3))
        with STATE_LOCK:
            STATE["job"]["state"] = "error"


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #
class Handler(BaseHTTPRequestHandler):
    server_version = "youzi-serve/1.0"

    def log_message(self, fmt, *args):  # 安静一点
        pass

    def _send(self, code: int, body: bytes, ctype: str = "text/html; charset=utf-8") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, code: int = 200) -> None:
        self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def do_GET(self):  # noqa: N802
        path = self.path.split("?")[0]
        try:
            if path in ("/", "/index.html"):
                with STATE_LOCK:
                    page = compile_page()
                self._send(200, page.encode("utf-8"))
            elif path == "/api/state":
                with STATE_LOCK:
                    self._json({
                        "source": str(SRC_PATH), "theme": STATE["theme"],
                        "fidelity": STATE["fidelity"], "title": STATE["title"],
                        "draft_id": STATE["draft_id"], "saved_at": STATE["saved_at"],
                        "job": STATE["job"],
                    })
            elif path == "/api/push-status":
                with STATE_LOCK:
                    self._json(STATE["job"])
            else:
                self._send(404, b"not found")
        except Exception as exc:
            self._json({"ok": False, "error": f"{type(exc).__name__}: {exc}",
                        "trace": traceback.format_exc(limit=4)}, 500)

    def do_POST(self):  # noqa: N802
        path = self.path.split("?")[0]
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            payload = {}

        try:
            if path == "/api/save":
                self._json(self.handle_save(payload))
            elif path == "/api/push":
                with STATE_LOCK:
                    if STATE["job"]["state"] == "running":
                        self._json({"ok": False, "error": "上一次推送还在跑"})
                        return
                    STATE["title"] = payload.get("title") or STATE["title"] or read_title()
                    threading.Thread(target=push_job, args=(payload,), daemon=True).start()
                self._json({"ok": True, "started": True})
            elif path == "/api/meta":
                with STATE_LOCK:
                    if payload.get("theme"):
                        STATE["theme"] = str(payload["theme"])
                    if payload.get("fidelity") in ("rich", "safe"):
                        STATE["fidelity"] = str(payload["fidelity"])
                    if payload.get("draft_id") is not None:
                        STATE["draft_id"] = str(payload["draft_id"]).strip()
                    if payload.get("title"):
                        STATE["title"] = str(payload["title"]).strip()
                    page = compile_page()
                self._send(200, page.encode("utf-8"))
            else:
                self._send(404, b"not found")
        except Exception as exc:
            self._json({"ok": False, "error": f"{type(exc).__name__}: {exc}",
                        "trace": traceback.format_exc(limit=4)}, 500)

    def handle_save(self, payload: dict) -> dict:
        edits = payload.get("edits") or []
        if not isinstance(edits, list) or not edits:
            return {"ok": True, "warnings": [], "blocks": {}, "saved_at": STATE["saved_at"]}
        html_map: dict[str, str] = {}
        expect_map: dict[str, dict] = {}
        for item in edits:
            eid = str(item.get("eid") or "")
            if not eid:
                continue
            html_map[eid] = str(item.get("html") or "")
            meta = item.get("meta") or {}
            if meta:
                expect_map[eid] = {"tag": meta.get("tag"), "text": meta.get("text")}
        with STATE_LOCK:
            _, warnings = sourcelib.apply_edits(SRC_PATH, html_map, expects=expect_map)
            STATE["saved_at"] = time.strftime("%H:%M:%S")
            soup = sourcelib.parse(SRC_PATH)
            fresh = {str(t.get("data-eid")): t for t in soup.find_all(attrs={"data-eid": True})}
            out = {}
            for eid in html_map:
                tag = fresh.get(eid)
                if tag is not None:
                    out[eid] = {"html": tag.decode_contents(),
                                "text": tag.get_text(" ", strip=True),
                                "tag": tag.name}
        return {"ok": True, "warnings": warnings, "blocks": out, "saved_at": STATE["saved_at"]}


# --------------------------------------------------------------------------- #
# 页面
# --------------------------------------------------------------------------- #
EDITOR_PAGE = r"""<!DOCTYPE html>
<html lang="zh-CN"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>柚子的驴 · 本地改稿</title>
<style>
  :root { color-scheme: light; }
  * { box-sizing: border-box; }
  body { margin: 0; background: #f4f4f5; font-family: -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif; }
  #bar { position: sticky; top: 0; z-index: 20; display: flex; align-items: center; gap: 10px;
         padding: 10px 16px; background: #ffffff; border-bottom: 1px solid #e6e6e8; font-size: 13px; color: #333; }
  #bar .grow { flex: 1; }
  #bar button, #bar select { font: inherit; padding: 6px 12px; border-radius: 8px; border: 1px solid #d8d8db;
                             background: #fff; cursor: pointer; }
  #bar button.primary { background: #e2703a; border-color: #e2703a; color: #fff; font-weight: 600; }
  #bar button:disabled { opacity: .5; cursor: default; }
  #status { font-size: 12px; color: #888; min-width: 150px; }
  #status.dirty { color: #d9480f; font-weight: 600; }
  #status.ok { color: #2f9e44; }
  #wrap { max-width: 720px; margin: 18px auto 80px; background: #fff; padding: 28px 24px;
          border-radius: 14px; box-shadow: 0 2px 14px rgba(0,0,0,.06); }
  #article [data-eid] { outline: none; border-radius: 4px; }
  #article [data-eid]:hover { background: rgba(226,112,58,.05); }
  #article [data-eid]:focus { background: rgba(226,112,58,.09); box-shadow: 0 0 0 2px rgba(226,112,58,.25); }
  #toast { position: fixed; left: 50%; bottom: 26px; transform: translateX(-50%) translateY(20px);
           background: #2b2b2b; color: #fff; padding: 10px 16px; border-radius: 10px; font-size: 13px;
           opacity: 0; transition: all .25s; pointer-events: none; max-width: 80vw; }
  #toast.show { opacity: .95; transform: translateX(-50%) translateY(0); }
  #toast.err { background: #c92a2a; }
  #log { display: none; margin: 0 auto 60px; max-width: 720px; background: #1e1e1e; color: #dcdcdc;
         font: 12px/1.6 ui-monospace, Consolas, monospace; padding: 14px 16px; border-radius: 12px;
         max-height: 320px; overflow: auto; white-space: pre-wrap; }
  #log.show { display: block; }
</style>
</head><body>
<div id="bar">
  <strong>柚子的驴</strong>
  <select id="theme"></select>
  <select id="fidelity">
    <option value="rich">花活排版</option>
    <option value="safe">可改排版</option>
  </select>
  <span id="status">已就绪</span>
  <span class="grow"></span>
  <button id="save">保存 (Ctrl+S)</button>
  <button id="push" class="primary">推到草稿箱</button>
</div>
<div id="wrap"><div id="article">%%BODY%%</div></div>
<div id="log"></div>
<div id="toast"></div>
<script>
const SNAP = %%SNAP%%;
const META = %%META%%;
const THEMES = ["default","warm","magazine","minimal","tech"];
const article = document.getElementById('article');
const statusEl = document.getElementById('status');
const toastEl = document.getElementById('toast');
const logEl = document.getElementById('log');
const dirty = new Map();

function toast(msg, isErr) {
  toastEl.textContent = msg;
  toastEl.className = 'show' + (isErr ? ' err' : '');
  clearTimeout(toast._t);
  toast._t = setTimeout(() => { toastEl.className = ''; }, isErr ? 6000 : 2600);
}
function setStatus(text, cls) {
  statusEl.textContent = text;
  statusEl.className = cls || '';
}
function eachBlock(fn) {
  article.querySelectorAll('[data-eid]').forEach(el => fn(el, el.getAttribute('data-eid')));
}
function markAllEditable() {
  eachBlock(el => {
    el.setAttribute('contenteditable', 'true');
    el.setAttribute('spellcheck', 'false');
    el.dataset.orig = el.innerHTML;
  });
}
function refreshDirty() {
  if (dirty.size === 0) setStatus('没有改动', '');
  else setStatus(`未保存 · ${dirty.size} 处`, 'dirty');
}

document.getElementById('theme').innerHTML = THEMES
  .map(t => `<option value="${t}"${t === META.theme ? ' selected' : ''}>${t === 'default' ? '雅致' : t}</option>`).join('');
document.getElementById('fidelity').value = META.fidelity;

document.addEventListener('input', ev => {
  const el = ev.target.closest && ev.target.closest('[data-eid]');
  if (!el) return;
  const eid = el.getAttribute('data-eid');
  if (el.innerHTML === el.dataset.orig) dirty.delete(eid);
  else dirty.set(eid, el.innerHTML);
  refreshDirty();
});

async function save(silent) {
  if (dirty.size === 0) { if (!silent) toast('没有要保存的改动'); return true; }
  const edits = [...dirty.entries()].map(([eid, html]) => ({
    eid, html, meta: SNAP[eid] || null
  }));
  setStatus('保存中…', '');
  const res = await fetch('/api/save', {method:'POST', headers:{'Content-Type':'application/json'},
                                       body: JSON.stringify({edits})});
  const data = await res.json();
  if (!data.ok) { setStatus('保存失败', 'dirty'); toast(data.error || '保存失败', true); return false; }
  Object.entries(data.blocks || {}).forEach(([eid, info]) => {
    const el = article.querySelector(`[data-eid="${eid}"]`);
    if (!el) return;
    el.innerHTML = info.html;
    el.dataset.orig = el.innerHTML;
    SNAP[eid] = {tag: info.tag, text: info.text};
  });
  dirty.clear();
  setStatus('已保存 ' + (data.saved_at || ''), 'ok');
  if ((data.warnings || []).length) {
    toast(data.warnings.join('；'), true);
  } else if (!silent) {
    toast('已保存，样式已重新编译');
  }
  return true;
}

document.getElementById('save').onclick = () => save(false);

document.addEventListener('keydown', ev => {
  if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 's') { ev.preventDefault(); save(false); }
});

async function reloadWith(payload) {
  const res = await fetch('/api/meta', {method:'POST', headers:{'Content-Type':'application/json'},
                                        body: JSON.stringify(payload)});
  const html = await res.text();
  document.open(); document.write(html); document.close();
}
document.getElementById('theme').onchange = e => {
  if (dirty.size && !confirm('还有未保存的改动，切换主题会丢弃它们。继续？')) {
    e.target.value = META.theme; return;
  }
  reloadWith({theme: e.target.value});
};
document.getElementById('fidelity').onchange = e => {
  if (dirty.size && !confirm('还有未保存的改动，切换排版会丢弃它们。继续？')) {
    e.target.value = META.fidelity; return;
  }
  reloadWith({fidelity: e.target.value});
};

let pollTimer = null;
function pollPush() {
  fetch('/api/push-status').then(r => r.json()).then(job => {
    if (job.state === 'idle') return;
    logEl.classList.add('show');
    logEl.textContent = (job.log || []).join('\n');
    logEl.scrollTop = logEl.scrollHeight;
    if (job.state === 'running') {
      document.getElementById('push').disabled = true;
      setStatus('推送中…', '');
    } else {
      document.getElementById('push').disabled = false;
      clearInterval(pollTimer); pollTimer = null;
      if (job.state === 'done') { setStatus('已推到草稿箱', 'ok'); toast('已推到草稿箱'); }
      else { setStatus('推送失败', 'dirty'); toast('推送失败，看底部日志', true); }
    }
  }).catch(() => {});
}
document.getElementById('push').onclick = async () => {
  if (!(await save(true))) return;
  if (dirty.size) return;
  const ok = confirm('把当前稿子推到公众号草稿箱？\n' +
                     (META.draft_id ? '会覆盖已有草稿 appmsgid=' + META.draft_id
                                    : '会按标题找同名草稿更新，找不到才新建'));
  if (!ok) return;
  const res = await fetch('/api/push', {method:'POST', headers:{'Content-Type':'application/json'},
                                        body: JSON.stringify({title: META.title || ''})});
  const data = await res.json();
  if (!data.ok) { toast(data.error || '推送没起来', true); return; }
  logEl.classList.add('show'); logEl.textContent = '推送中…';
  if (!pollTimer) pollTimer = setInterval(pollPush, 2000);
};

markAllEditable();
refreshDirty();
</script>
</body></html>
"""


# --------------------------------------------------------------------------- #
def main() -> None:
    global SRC_PATH
    parser = argparse.ArgumentParser(description="本地可编辑预览：改字不动样式，一键推到草稿箱")
    parser.add_argument("--html", required=True, help="语义源 HTML（只写标签和文字，不写样式）")
    parser.add_argument("--theme", default="default")
    parser.add_argument("--fidelity", choices=["rich", "safe"], default="rich")
    parser.add_argument("--title", default="", help="标题（默认取源稿里的 <h1>）")
    parser.add_argument("--author", default="", help="作者名")
    parser.add_argument("--draft-id", default="", help="要覆盖的草稿 appmsgid（留空=按标题找）")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true", help="启动后用默认浏览器打开")
    args = parser.parse_args()

    SRC_PATH = Path(args.html).resolve()
    if not SRC_PATH.is_file():
        raise SystemExit(f"找不到 {SRC_PATH}")
    with STATE_LOCK:
        STATE["theme"] = args.theme
        STATE["fidelity"] = args.fidelity
        STATE["author"] = args.author
        STATE["draft_id"] = args.draft_id
        STATE["title"] = args.title or read_title()

    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"🫏 本地改稿：{url}")
    print(f"   源稿：{SRC_PATH}")
    print(f"   主题：{STATE['theme']}｜排版：{STATE['fidelity']}"
          f"｜草稿：{STATE['draft_id'] or '(按标题找)'}")
    print("   Ctrl+S 保存并重新编译；右上角「推到草稿箱」覆盖同一篇草稿。Ctrl+C 退出。")
    if args.open:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已退出（源稿改动都已落盘）")


if __name__ == "__main__":
    main()
