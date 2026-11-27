# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "premailer>=3.10.0",
#     "beautifulsoup4>=4.12.0",
#     "lxml>=5.0.0",
# ]
# ///

"""把语义化 HTML 编译成微信内联样式，并通过 BrowserSkill(bsk) 导入公众号草稿箱。

不依赖 Chromium / Playwright：所有浏览器操作都交给 bsk CLI，
复用用户本机已登录的 Chrome/Edge 与 BrowserSkill 扩展。
"""

import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

from bs4 import BeautifulSoup
from premailer import Premailer

MP_HOME = "https://mp.weixin.qq.com/"
EDITOR_URL = (
    "https://mp.weixin.qq.com/cgi-bin/appmsg?"
    "t=media/appmsg_edit_v2&action=edit&isNew=1&type=77&createType=0&token={token}&lang=zh_CN"
)
EDITOR_SELECTORS = ".ProseMirror, .edui-body-container, #ueditor_0"


class BskError(RuntimeError):
    pass


# --------------------------------------------------------------------------- #
# bsk CLI 封装
# --------------------------------------------------------------------------- #
def bsk_bin() -> str:
    override = (os.environ.get("BSK_BIN") or "").strip()
    if override:
        candidate = Path(override).expanduser()
        if candidate.exists():
            return str(candidate)
        found = shutil.which(override)
        if found:
            return found
        raise BskError(f"BSK_BIN 指向的 bsk 不存在：{override}")
    path = shutil.which("bsk")
    if not path:
        raise BskError(
            "找不到 bsk CLI。先安装 BrowserSkill：\n"
            "  pwsh -c \"irm https://raw.githubusercontent.com/Tencent/BrowserSkill/main/install.ps1 | iex\"\n"
            "  # macOS/Linux: curl -fsSL .../install.sh | sh"
        )
    return path


def bsk(*args: str, check: bool = True, timeout: float = 120) -> subprocess.CompletedProcess:
    cmd = [bsk_bin(), *args]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if check and proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise BskError(f"`bsk {' '.join(args)}` 失败 (exit {proc.returncode})\n{detail}")
    return proc


def _extract_json(text: str):
    """bsk 的 --json 输出可能被提示行包裹，取最后一个完整 JSON 值。"""
    text = (text or "").strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    for opener, closer in (("{", "}"), ("[", "]")):
        end = text.rfind(closer)
        while end != -1:
            start = text.rfind(opener, 0, end)
            if start == -1:
                break
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                end = text.rfind(closer, 0, end)
    return None


def bsk_json(*args: str, timeout: float = 120):
    proc = bsk(*args, "--json", timeout=timeout)
    data = _extract_json(proc.stdout)
    if data is None:
        raise BskError(f"无法解析 bsk 输出：{proc.stdout[:400]}")
    return data


def eval_js(session: str, expression: str, timeout: float = 60):
    """在页面里求值。脚本自带前置检查，因此用 --unverified 跳过指纹比对。"""
    data = bsk_json(
        "evaluate", expression,
        "--session", session,
        "--unverified",
        "--timeout", f"{int(timeout)}s",
        timeout=timeout + 15,
    )
    if isinstance(data, dict):
        for key in ("result", "value", "data", "output"):
            if key in data:
                return data[key]
        return data
    return data


def preflight() -> None:
    """没有可用浏览器时尽早失败，别等到 paste 那一步。"""
    try:
        data = bsk_json("status", timeout=30)
    except BskError:
        raise
    browsers = data.get("browsers") if isinstance(data, dict) else None
    if not browsers:
        raise BskError(
            "没有已连接的浏览器。请确认：\n"
            "  1. BrowserSkill 扩展已装进要用的 Chrome/Edge profile\n"
            "     https://chromewebstore.google.com/detail/hhcmgoofomhgciiibhipgmgkgnoenaoi\n"
            "  2. 该浏览器窗口保持打开\n"
            "  3. `bsk doctor` 中 “extension connected” 为 ok"
        )


# --------------------------------------------------------------------------- #
# CSS 内联
# --------------------------------------------------------------------------- #
def inline_css(raw_html: str, css_text: str) -> str:
    """编译为微信认可的纯内联样式：class 全部消解进 style 属性。"""
    full_doc = f"<html><head><style>{css_text}</style></head><body>{raw_html}</body></html>"
    inlined = Premailer(
        full_doc,
        strip_important=True,
        keep_style_tags=False,
        remove_classes=True,
        cssutils_logging_level="CRITICAL",
    ).transform()
    soup = BeautifulSoup(inlined, "lxml")
    body = soup.find("body")
    return body.decode_contents() if body else inlined


# --------------------------------------------------------------------------- #
# 向编辑器插入富文本（分块注入，规避命令行长度限制与 CSP）
# --------------------------------------------------------------------------- #
INSERT_JS = """
(async () => {
  const html = window.__bskHtml ? window.__bskHtml.join('') : '';
  const plain = window.__bskPlain ? window.__bskPlain.join('') : '';
  delete window.__bskHtml; delete window.__bskPlain;
  if (!html) throw new Error('没有收到待插入的 HTML');

  const claimed = document.querySelector('%EDITOR%');
  const editor = claimed && claimed.tagName === 'IFRAME' && claimed.contentDocument
    ? claimed.contentDocument.body
    : claimed;
  if (!editor) throw new Error('找不到正文编辑器');

  const doc = editor.ownerDocument;
  const before = (editor.innerText || '').length;
  const report = { strategy: 'none', before, after: before, ok: false };

  const measure = () => (editor.innerText || '').length;
  const settled = () => new Promise(r => setTimeout(r, 250));

  // 1) 合成 paste 事件：编辑器按真实粘贴路径解析 HTML，样式/图片转存行为一致
  try {
    editor.focus();
    const dt = new DataTransfer();
    dt.setData('text/html', html);
    dt.setData('text/plain', plain);
    const ev = new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true });
    editor.dispatchEvent(ev);
    await settled();
    if (measure() > before + 5) { report.strategy = 'paste-event'; }
  } catch (e) { report.paste_error = String(e); }

  // 2) execCommand('insertHTML')：老版 UEditor 的稳妥路径
  if (!report.strategy.startsWith('paste')) {
    try {
      editor.focus();
      const ok = doc.execCommand('insertHTML', false, html);
      await settled();
      if (measure() > before + 5) report.strategy = 'execCommand';
      report.exec_command_returned = !!ok;
    } catch (e) { report.exec_error = String(e); }
  }

  // 3) 兜底：直接写 innerHTML（样式在，但编辑器内部状态可能不同步）
  if (report.strategy === 'none') {
    try {
      const sel = doc.getSelection();
      const range = doc.createRange();
      range.selectNodeContents(editor);
      range.collapse(false);
      sel.removeAllRanges(); sel.addRange(range);
      doc.execCommand('insertHTML', false, html) ||
        editor.insertAdjacentHTML('beforeend', html);
      await settled();
      if (measure() > before + 5) report.strategy = 'innerHTML';
    } catch (e) { report.last_error = String(e); }
  }

  report.after = measure();
  report.ok = report.after > before + 5;
  report.images = editor.querySelectorAll('img').length;
  report.html_length = editor.innerHTML.length;
  return report;
})()
"""

STAGE_JS = "window.__%VAR% = window.__%VAR% || []; window.__%VAR%.push(%PAYLOAD%); window.__%VAR%.at(-1).length"

# Windows CreateProcess 命令行上限 32767 字符，这里留出余量给 bsk 自身参数
MAX_EXPR_CHARS = 20000


def stage_expression(var: str, piece: str) -> str:
    payload = (
        json.dumps(piece, ensure_ascii=False)
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )
    return STAGE_JS.replace("%VAR%", var).replace("%PAYLOAD%", payload)


def plan_chunks(payload: str, var: str, chunk_chars: int) -> list[tuple[str, str]]:
    """分块并保证单条表达式不超长（超长自动缩小块）；dry-run 与实际执行共用同一逻辑。"""
    size = max(1, chunk_chars)
    planned: list[tuple[str, str]] = []
    index = 0
    while index < len(payload):
        while True:
            piece = payload[index : index + size]
            expr = stage_expression(var, piece)
            if len(expr) <= MAX_EXPR_CHARS or size <= 200:
                break
            size = max(200, size // 2)
        planned.append((piece, expr))
        index += len(piece)
    if not planned:
        planned.append(("", stage_expression(var, "")))
    return planned


def stage_html(session: str, html: str, plain: str, chunk_chars: int = 6000) -> dict[str, int]:
    """把 HTML/纯文本分块塞进页面全局数组，避开超长命令行参数。"""
    counts: dict[str, int] = {}
    for var, payload in (("bskHtml", html), ("bskPlain", plain)):
        planned = plan_chunks(payload, var, chunk_chars)
        for _, expr in planned:
            eval_js(session, expr)
        counts[var] = len(planned)
    return counts


def insert_content(session: str, html: str, plain: str, chunk_chars: int, timeout: float) -> dict:
    stage_html(session, html, plain, chunk_chars)
    expr = INSERT_JS.replace("%EDITOR%", EDITOR_SELECTORS)
    result = eval_js(session, expr, timeout=timeout)
    if not isinstance(result, dict):
        raise BskError(f"插入结果异常：{result!r}")
    return result


# --------------------------------------------------------------------------- #
# 图片：本地文件 discover → 预览改写 → 浏览器本地上传换 mmbiz URL
# --------------------------------------------------------------------------- #
# 微信正文图只收 jpg/png 且 <1MB（官方 media/uploadimg 口径），详见 references/image-spec.md
UPLOAD_OK_KINDS = {"png", "jpg"}
UNSAFE_OK_KINDS = UPLOAD_OK_KINDS | {"gif", "bmp"}
IMAGE_MAX_BYTES = 1 * 1024 * 1024
IMAGE_MAX_BYTES_UNSAFE = 10 * 1024 * 1024

IMAGE_MIME_EXT = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "image/bmp": ".bmp",
}

# 探测页面上的 file input（顺手盖上稳定 id，避免用 nth-of-type 瞎猜），
# 以及编辑器里可能触发“插入图片”的按钮。
PROBE_JS = """
(() => {
  document.querySelectorAll('input[type=file]').forEach((el, i) => {
    if (!el.id || el.id.startsWith('bsk-probe-')) el.id = 'bsk-probe-input-' + i;
  });
  const inputs = [...document.querySelectorAll('input[type=file]')].map(el => {
    const rect = el.getBoundingClientRect();
    return {
      selector: '#' + el.id,
      accept: el.accept || null,
      visible: !!(rect.width || rect.height),
      name: el.name || null,
    };
  });
  const seeds = ['.edui-for-insertimage', '[class*="insertimage"]', '[class*="insertImage"]',
                 '[class*="insert-image"]', '[aria-label*="图片"]', '[title*="图片"]',
                 '[data-testid*="image"]', '[data-tooltip*="图片"]'];
  const triggers = [];
  const seen = new Set();
  for (const s of seeds) {
    let nodes = [];
    try { nodes = [...document.querySelectorAll(s)]; } catch (e) { continue; }
    for (const el of nodes) {
      const rect = el.getBoundingClientRect();
      if (!rect.width || !rect.height || seen.has(el)) continue;
      seen.add(el);
      if (!el.id) el.id = 'bsk-probe-trigger-' + triggers.length;
      triggers.push({ selector: '#' + el.id, seed: s, title: el.getAttribute('title') || null });
      if (triggers.length >= 6) break;
    }
  }
  return { inputs, triggers, ready: document.readyState };
})()
"""

IMAGE_STATE_JS = r"""
(() => {
  const root = document.querySelector(%ROOT%);
  const doc = root ? root.ownerDocument : document;
  const urls = [...doc.querySelectorAll('img')]
    .map(img => img.currentSrc || img.src || img.getAttribute('data-src') || '')
    .filter(s => /mmbiz\.qpic\.cn|mmbiz\.qlogo\.cn/.test(s));
  return { count: urls.length, urls };
})()
"""

CLICK_JS = """
(() => {
  const el = document.querySelector(%SEL%);
  if (!el) return false;
  el.scrollIntoView({ block: 'center' });
  el.click();
  return true;
})()
"""

REMOVE_IMG_JS = r"""
(() => {
  const wanted = %URLS%;
  let removed = 0;
  document.querySelectorAll('img').forEach(img => {
    const src = img.currentSrc || img.src || '';
    if (!wanted.includes(src)) return;
    const parent = img.parentElement;
    img.remove();
    removed += 1;
    if (parent && parent !== document.body && !(parent.textContent || '').trim()
        && !parent.querySelector('img,video,section,div,p,table')) {
      parent.remove();
    }
  });
  return removed;
})()
"""


def _fragment(html: str) -> BeautifulSoup:
    return BeautifulSoup(f"<html><body>{html}</body></html>", "lxml")


def _fragment_html(soup: BeautifulSoup, fallback: str) -> str:
    body = soup.find("body")
    return body.decode_contents() if body else fallback


def collect_images(html: str, base_dir: Path) -> list[dict]:
    """列出正文里所有 img，并按 src 形态分类：remote / file / data / missing。"""
    soup = _fragment(html)
    items: list[dict] = []
    seen: set[str] = set()
    for img in soup.find_all("img"):
        raw = (img.get("src") or img.get("data-src") or "").strip()
        if raw in seen:
            continue
        seen.add(raw)
        low = raw.lower()
        if not raw:
            items.append({"src": raw, "kind": "missing", "path": None})
        elif low.startswith(("http://", "https://", "//")):
            items.append({"src": raw, "kind": "remote", "path": None})
        elif low.startswith("data:"):
            items.append({"src": raw, "kind": "data", "path": None})
        else:
            path = None
            if low.startswith("file://"):
                parts = urlparse(raw)
                path = Path(unquote(parts.path[3:] if re.match(r"^/[A-Za-z]:", parts.path) else parts.path))
            else:
                path = (base_dir / unquote(raw.split("?")[0].split("#")[0])).expanduser()
            try:
                path = path.resolve()
            except OSError:
                pass
            items.append({"src": raw, "kind": "file", "path": path})
    return items


def rewrite_preview_images(html: str, images: list[dict]) -> str:
    """预览是本机文件，本地图片直接换成 file:// URI 就能显示（不需要上传、不需要图床）。"""
    mapping = {}
    for item in images:
        if item["kind"] == "file" and item["path"]:
            mapping[item["src"]] = item["path"].as_uri()
    return rewrite_img_srcs(html, mapping)


def rewrite_img_srcs(html: str, mapping: dict[str, str]) -> str:
    if not mapping:
        return html
    soup = _fragment(html)
    for img in soup.find_all("img"):
        src = (img.get("src") or "").strip()
        if src in mapping:
            img["src"] = mapping[src]
            img.attrs.pop("data-src", None)
    return _fragment_html(soup, html)


def materialize_data_uri(src: str, workdir: Path, index: int) -> Path:
    """data:image/...;base64,xxx → 临时文件，好走浏览器本地上传。"""
    header, _, payload = src.partition(",")
    mime = header[5:].split(";")[0].strip().lower() or "image/png"
    ext = IMAGE_MIME_EXT.get(mime, ".png")
    if ";base64" in header:
        data = base64.b64decode(payload)
    else:
        data = unquote(payload).encode("utf-8")
    path = workdir / f"inline-image-{index}{ext}"
    path.write_bytes(data)
    return path


def image_state(session: str, editor: str) -> dict:
    data = eval_js(session, IMAGE_STATE_JS.replace("%ROOT%", json.dumps(editor)), timeout=30)
    return data if isinstance(data, dict) else {"count": 0, "urls": []}


def sniff_image(path: Path) -> str:
    """按文件头判断真实格式——扩展名经常骗人（webp 改名 png 很常见）。"""
    try:
        with path.open("rb") as fh:
            head = fh.read(32)
    except OSError:
        return "unknown"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if head.startswith(b"BM"):
        return "bmp"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[4:8] == b"ftyp" and head[8:12] in (b"avif", b"avis"):
        return "avif"
    if head[4:8] == b"ftyp" and head[8:12] in (b"heic", b"heix", b"mif1"):
        return "heic"
    if head.startswith(b"II*\x00") or head.startswith(b"MM\x00*"):
        return "tiff"
    text = head.lstrip()[:16].lower()
    if text.startswith(b"<svg") or text.startswith(b"<?xml"):
        return "svg"
    return "unknown"


def validate_local_images(images: list[dict], allow_unsafe: bool) -> list[dict]:
    """上传前逐张校验格式与体积；返回问题列表（空表示全部合规）。"""
    allowed = UNSAFE_OK_KINDS if allow_unsafe else UPLOAD_OK_KINDS
    max_bytes = IMAGE_MAX_BYTES_UNSAFE if allow_unsafe else IMAGE_MAX_BYTES
    problems = []
    for item in images:
        path = item.get("path")
        if item["kind"] != "file" or not path or not Path(path).is_file():
            continue
        path = Path(path)
        kind = sniff_image(path)
        size = path.stat().st_size
        reasons = []
        if kind not in allowed:
            reasons.append(f"格式 {kind} 不在 {sorted(allowed)}")
        if size > max_bytes:
            reasons.append(f"{size / 1048576:.2f}MB 超过 {max_bytes / 1048576:.1f}MB")
        if reasons:
            problems.append({"path": path, "kind": kind, "size": size, "reasons": reasons})
    return problems


def probe_page(session: str) -> dict:
    data = eval_js(session, PROBE_JS, timeout=40)
    return data if isinstance(data, dict) else {}


def _wait_new_image(session: str, editor: str, baseline: set[str], timeout: float) -> str | None:
    deadline = time.time() + timeout
    while True:
        state = image_state(session, editor)
        fresh = [u for u in (state.get("urls") or []) if u not in baseline]
        if fresh:
            return fresh[-1]
        if time.time() >= deadline:
            return None
        time.sleep(1.5)


def _upload_input(session, selector, path, editor, baseline, args) -> str | None:
    bsk(
        "upload", "--selector", selector, "--file", str(path),
        "--session", session, "--timeout", f"{int(args.upload_timeout)}s",
        check=False, timeout=args.upload_timeout + 30,
    )
    return _wait_new_image(session, editor, baseline, args.upload_timeout)


def _upload_drop(session, path, editor, baseline, args) -> str | None:
    bsk(
        "upload", "--mode", "drop", "--selector", editor, "--file", str(path),
        "--session", session, "--timeout", f"{int(args.upload_timeout)}s",
        check=False, timeout=args.upload_timeout + 30,
    )
    return _wait_new_image(session, editor, baseline, args.upload_timeout)


def _upload_trigger(session, path, editor, baseline, args) -> str | None:
    probe = probe_page(session)
    triggers = probe.get("triggers") or []
    inputs_before = {i.get("selector") for i in (probe.get("inputs") or [])}
    for trigger in triggers[:4]:
        clicked = eval_js(session, CLICK_JS.replace("%SEL%", json.dumps(trigger["selector"])), timeout=30)
        if not clicked:
            continue
        time.sleep(2.5)
        fresh = probe_page(session)
        new_inputs = [
            i for i in (fresh.get("inputs") or [])
            if i.get("selector") not in inputs_before and "image" in (i.get("accept") or "")
        ]
        if new_inputs:
            return _upload_input(session, new_inputs[0]["selector"], path, editor, baseline, args)
        # 有些站点点了按钮就弹系统文件选择器——bsk 直接把按钮当 chooser trigger 也能处理
        bsk(
            "upload", "--selector", trigger["selector"], "--file", str(path),
            "--session", session, "--timeout", f"{int(args.upload_timeout)}s",
            check=False, timeout=args.upload_timeout + 30,
        )
        url = _wait_new_image(session, editor, baseline, max(20.0, args.upload_timeout / 2))
        if url:
            return url
    return None


def upload_local_images(session: str, images: list[dict], editor: str, args) -> tuple[dict[str, str], list[str]]:
    """把本地图片逐张上传进编辑器，换回 mmbiz URL；随后清掉上传时插进来的占位图。"""
    mapping: dict[str, str] = {}
    leftovers: list[str] = []
    todo = [i for i in images if i["kind"] in ("file", "data")]
    if not todo:
        return mapping, leftovers

    workdir = Path(tempfile.mkdtemp(prefix="youzi-img-"))
    probe = probe_page(session)
    input_sel = next(
        (i["selector"] for i in (probe.get("inputs") or []) if "image" in (i.get("accept") or "")),
        (probe.get("inputs") or [{"selector": None}])[0].get("selector"),
    )

    for index, item in enumerate(todo, start=1):
        path = item["path"]
        if item["kind"] == "data" or not path:
            path = materialize_data_uri(item["src"], workdir, index)
        label = path.name if path else item["src"][:40]
        print(f">>> 上传图片 {index}/{len(todo)}：{label}")
        if path and sniff_image(path) not in UPLOAD_OK_KINDS:
            print(f"   · 注意：{path.name} 实际格式是 {sniff_image(path)}，正文图接口可能拒收")
        baseline = set((image_state(session, editor).get("urls") or []))
        strategies = {
            "input": lambda: _upload_input(session, input_sel, path, editor, baseline, args) if input_sel else None,
            "drop": lambda: _upload_drop(session, path, editor, baseline, args),
            "trigger": lambda: _upload_trigger(session, path, editor, baseline, args),
        }
        if args.image_strategy == "auto":
            order = ["input", "drop", "trigger"]
        else:
            order = [args.image_strategy]

        url = None
        for name in order:
            try:
                url = strategies[name]()
            except BskError as exc:
                print(f"   · {name} 不通：{exc}")
                url = None
            if url:
                print(f"   · 走通了 {name}：{url}")
                break
            print(f"   · {name} 没产生新图片")
        if not url:
            raise BskError(
                f"本地图片上传失败：{label}\n"
                f"  已尝试：{', '.join(order)}\n"
                "  排查顺序：\n"
                "    1. uv run scripts/publish.py --probe-editor   看页面里有没有 file input / 图片按钮\n"
                "    2. 换策略：--image-strategy drop | trigger | input\n"
                "    3. 微信编辑器结构变了就先用 --image-mode link，把图片放公网 https 再发\n"
                f"  页面探测结果：{json.dumps(probe_page(session), ensure_ascii=False)[:600]}"
            )
        mapping[item["src"]] = url
        removed = eval_js(session, REMOVE_IMG_JS.replace("%URLS%", json.dumps([url])), timeout=30)
        if not removed:
            leftovers.append(url)
            print("   · 警告：上传时插入的占位图没清掉，草稿里可能多一张重复图")
    return mapping, leftovers


def probe_editor(args) -> None:
    """校准用：打开新建图文页，把 file input / 图片按钮的探测结果打出来。"""
    preflight()
    opened = bsk_json("open", MP_HOME, timeout=180)
    session = opened.get("session_id") or (opened.get("session") or {}).get("id") if isinstance(opened, dict) else None
    if not session:
        raise BskError(f"bsk open 未返回 session_id：{opened!r}")
    try:
        token, _ = wait_for_token(session, url_of(session), args.login_timeout)
        bsk("navigate", EDITOR_URL.format(token=token), "--session", session, timeout=120)
        bsk(
            "wait-for-element", "--selector", "#title", "--state", "visible",
            "--timeout", "90s", "--session", session, check=False, timeout=120,
        )
        before = probe_page(session)
        print(json.dumps({"before_click": before}, ensure_ascii=False, indent=2))
        triggers = before.get("triggers") or []
        if triggers:
            eval_js(session, CLICK_JS.replace("%SEL%", json.dumps(triggers[0]["selector"])), timeout=30)
            time.sleep(3)
            print(json.dumps({"after_click": probe_page(session)}, ensure_ascii=False, indent=2))
        print("\n把上面的 JSON 贴回来即可定位该用 --image-strategy 哪个值。")
        if args.keep_open:
            print(">>> --keep-open：窗口保留，你可以手动看一眼。")
    finally:
        if not args.keep_open:
            bsk("close", session, check=False, timeout=60)


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def url_of(session: str) -> str:
    return str(eval_js(session, "location.href", timeout=30) or "")


def wait_for_token(session: str, first_url: str, timeout: float) -> tuple[str, str]:
    match = re.search(r"token=(\d+)", first_url)
    if match:
        return match.group(1), first_url

    print(">>> 未登录。已在浏览器里请求人工协助，请在窗口中用微信扫码。")
    bsk(
        "request-help",
        "--prompt", "请在此窗口中用微信扫码登录公众号后台，完成后点击“已完成”。",
        "--title", "需要扫码登录",
        "--session", session,
        check=False,
        timeout=timeout + 30,
    )

    deadline = time.time() + timeout
    while time.time() < deadline:
        current = url_of(session)
        match = re.search(r"token=(\d+)", current)
        if match:
            print(">>> 登录成功。")
            return match.group(1), current
        if "token=" in current and current != first_url:
            break
        time.sleep(2)
    raise BskError(f"等待扫码超时（{int(timeout)}s）。当前页面：{url_of(session)}")


def publish(args, inlined_html: str, plain_text: str, images: list[dict]) -> None:
    preflight()

    print(f">>> 在 Agent Window 打开 {MP_HOME}")
    opened = bsk_json("open", MP_HOME, timeout=180)
    session = None
    if isinstance(opened, dict):
        session = opened.get("session_id") or (opened.get("session") or {}).get("id")
    if not session:
        raise BskError(f"bsk open 未返回 session_id：{opened!r}")
    print(f">>> session: {session}")

    try:
        token, _ = wait_for_token(session, url_of(session), args.login_timeout)

        print(">>> 打开新建图文页")
        bsk("navigate", EDITOR_URL.format(token=token), "--session", session, timeout=120)
        bsk(
            "wait-for-element", "--selector", "#title", "--state", "visible",
            "--timeout", "90s", "--session", session, check=False, timeout=120,
        )

        if args.title:
            bsk("fill", "--selector", "#title", "--value", args.title, "--session", session, timeout=60)
            print(f">>> 标题：{args.title}")

        if args.author:
            probe = bsk_json(
                "wait-for-element", "--selector", "#author", "--state", "visible",
                "--timeout", "5s", "--session", session, timeout=30,
            )
            if probe.get("satisfied") or probe.get("ok"):
                bsk("fill", "--selector", "#author", "--value", args.author, "--session", session, timeout=60)
                print(f">>> 作者：{args.author}")

        total_images = inlined_html.count("<img")
        leftovers: list[str] = []
        todo = [i for i in images if i["kind"] in ("file", "data")]
        if todo:
            print(f">>> 本地上传 {len(todo)} 张图片（同一路径只传一次；走浏览器，不要求公网地址）…")
            mapping, leftovers = upload_local_images(session, todo, EDITOR_SELECTORS, args)
            inlined_html = rewrite_img_srcs(inlined_html, mapping)

        print(">>> 注入正文…")
        report = insert_content(session, inlined_html, plain_text, args.chunk_chars, args.insert_timeout)
        print(f">>> 插入方式: {report.get('strategy')}  正文长度 {report.get('before')} → {report.get('after')} 字"
              f"  图片 {report.get('images')} 张（源文 {total_images} 张）")
        inserted_images = report.get("images") or 0
        if total_images and inserted_images < total_images:
            print(f"!!! 警告：源文有 {total_images} 张图，编辑器里只数到 {inserted_images} 张，"
                  "先去草稿箱核对图片是否缺失")
        if leftovers:
            print(f"!!! 警告：有 {len(leftovers)} 张上传占位没清干净，草稿里可能多出重复图片：{leftovers}")

        expected = len(re.sub(r"\s+", "", plain_text))
        actual = report.get("after") or 0
        if not report.get("ok") or actual < expected * 0.6:
            raise BskError(
                "正文未成功写入编辑器（判据：插入后文本长度不足源文 60%）。\n"
                f"  源文 {expected} 字，编辑器 {actual} 字，策略 {report.get('strategy')}\n"
                f"  详情：{json.dumps(report, ensure_ascii=False)}\n"
                "  已跳过保存，请在浏览器里手动检查后处理。"
            )

        if args.no_save:
            print(">>> --no-save：已停在编辑页，请手动微调并保存。")
            return

        print(">>> 点击保存")
        clicked = bsk(
            "click", "--selector", "#js_submit", "--session", session, check=False, timeout=60,
        )
        if clicked.returncode != 0:
            raise BskError(f"点击保存失败：{(clicked.stderr or clicked.stdout).strip()}")
        time.sleep(3)
        toast = eval_js(
            session,
            "(() => { const t = document.querySelector('.weui-desktop-toast, .weui-toast__content');"
            " return t ? t.innerText.trim() : ''; })()",
            timeout=30,
        )
        print(f">>> 保存结果：{toast or '未捕获到提示文案，请人工确认草稿箱'}")
    finally:
        if not args.keep_open:
            bsk("close", session, check=False, timeout=60)
            print(">>> 已结束浏览器会话。")


def dry_run(html: str, plain: str, args, images: list[dict] | None = None) -> None:
    """不碰浏览器，只验证 payload 分块与命令行长度是否安全。"""
    print(f"正文 HTML {len(html)} 字符，纯文本 {len(plain)} 字符，分块 {args.chunk_chars}")
    worst = 0
    for var, payload in (("bskHtml", html), ("bskPlain", plain)):
        planned = plan_chunks(payload, var, args.chunk_chars)
        worst = max(worst, max(len(expr) for _, expr in planned))
        print(f"  {var}: {len(planned)} 块")
    print(f"最长单条 evaluate 表达式 {worst} 字符（自设上限 {MAX_EXPR_CHARS}，Windows 硬限 32767）")
    if worst > MAX_EXPR_CHARS:
        raise BskError(f"分块失败：单条表达式 {worst} 字符超限")
    images = images or []
    todo = [i for i in images if i["kind"] in ("file", "data")]
    remote = [i for i in images if i["kind"] == "remote"]
    print(f"图片 {len(images)} 张：本地待上传 {len(todo)}，公网外链 {len(remote)}")
    for item in todo:
        if item["path"]:
            path = Path(item["path"])
            kind = sniff_image(path)
            size = path.stat().st_size / 1024
            print(f"  - 上传 {path}（{kind}, {size:.0f}KB；硬约束 png/jpg ≤1MB）")
        else:
            print("  - 上传 data: URI（会先落成临时文件）")
    print("计划执行：")
    for step in (
        f"bsk open {MP_HOME} --json",
        "（未登录时）bsk request-help --prompt <扫码> --session <id>",
        "bsk evaluate location.href --unverified --session <id>",
        f"bsk navigate <editor_url token={{token}}> --session <id>",
        "bsk wait-for-element --selector #title --state visible --session <id>",
        "bsk fill --selector #title --value <title> --session <id>",
        "bsk fill --selector #author --value <author> --session <id>",
        "bsk evaluate <分块注入 window.__bskHtml> --session <id> --unverified",
        f"bsk evaluate <INSERT_JS pasting into {EDITOR_SELECTORS}> --session <id> --unverified",
        f"bsk upload --selector <file input | 图片按钮> --file <本地图> --session <id>  ×{len(todo)}"
        if todo else "（无本地图片，跳过上传）",
        "bsk click --selector #js_submit --session <id>" if not args.no_save else "（--no-save：跳过点击保存）",
        "bsk close <id>",
    ):
        print(f"  - {step}")


def main() -> None:
    parser = argparse.ArgumentParser(description="把高定 HTML 导入微信公众号草稿箱（通过 BrowserSkill，无需 Playwright）")
    parser.add_argument("--html", help="输入的语义化 HTML 文件路径（--check 时不需要）")
    parser.add_argument("--css", help="自定义 CSS 路径，默认 templates/theme.css")
    parser.add_argument("--theme", default=None,
                        help="排版主题：minimal / magazine / tech / warm（default=内置雅致主题）；与 --css 互斥，--css 优先")
    parser.add_argument("--list-themes", action="store_true", help="列出 templates/ 下所有可用主题后退出")
    parser.add_argument("--preview", help="仅生成本地预览 HTML，不启动浏览器")
    parser.add_argument("--title", default="", help="文章标题")
    parser.add_argument("--author", default="", help="作者名")
    parser.add_argument("--no-save", action="store_true", help="只粘贴不点保存草稿")
    parser.add_argument("--keep-open", action="store_true", help="结束后不关闭 Agent Window")
    parser.add_argument("--login-timeout", type=float, default=180, help="等待扫码登录秒数（默认 180）")
    parser.add_argument("--insert-timeout", type=float, default=120, help="正文注入超时秒数（默认 120）")
    parser.add_argument("--chunk-chars", type=int, default=6000, help="分块注入时每块字符数（默认 6000）")
    parser.add_argument("--images", choices=["auto", "upload", "remote"], default="auto",
                        help="图片策略：auto=本地文件走浏览器上传、外链原样保留（默认）；"
                             "upload=全部必须本地（遇到外链报错）；remote=全部必须公网 https 外链")
    parser.add_argument("--image-base", default=None,
                        help="本地图片的相对路径基准目录，默认取 HTML 文件所在目录")
    parser.add_argument("--image-strategy", choices=["auto", "input", "drop", "trigger"], default="auto",
                        help="浏览器上传方式：auto=依次尝试 file input→拖拽→点图片按钮；也可只用其中一种")
    parser.add_argument("--upload-timeout", type=float, default=90, help="单张图片等待上传完成秒数（默认 90）")
    parser.add_argument("--allow-unsafe-images", action="store_true",
                        help="放行非 png/jpg（gif/bmp 等）并把体积上限放到 10MB；"
                             "默认按微信正文图口径硬卡 png/jpg ≤1MB，见 references/image-spec.md")
    parser.add_argument("--probe-editor", action="store_true",
                        help="校准用：打开新建图文页，打印页面里的 file input / 图片按钮探测结果")
    parser.add_argument("--check", action="store_true", help="只检查 bsk 与浏览器连接，不发布")
    parser.add_argument("--dry-run", action="store_true", help="只打印将要执行的 bsk 命令，不接触浏览器")
    args = parser.parse_args()

    if args.list_themes:
        for css in sorted((Path(__file__).resolve().parent.parent / "templates").glob("theme*.css")):
            name = css.stem[len("theme-"):] if css.stem.startswith("theme-") else "default"
            print(f"  {name:<10} {css.name}")
        return

    if args.check:
        try:
            preflight()
            print("bsk 与浏览器连接正常。")
        except BskError as exc:
            sys.exit(f"错误：{exc}")
        return

    if args.probe_editor:
        try:
            probe_editor(args)
        except BskError as exc:
            sys.exit(f"错误：{exc}")
        return

    html_path = None
    if not args.html:
        sys.exit("错误：需要 --html <文件>（仅 --check 可省略）")
    html_path = Path(args.html).resolve()
    if not html_path.exists():
        sys.exit(f"错误：找不到 HTML 文件 {html_path}")

    skill_root = Path(__file__).resolve().parent.parent
    template_dir = skill_root / "templates"
    if args.css:
        css_path = Path(args.css).resolve()
    elif args.theme:
        theme = args.theme.strip().lower()
        css_path = template_dir / ("theme.css" if theme in ("default", "elegant") else f"theme-{theme}.css")
        if not css_path.exists():
            available = ", ".join(
                sorted(c.stem[len("theme-"):] if c.stem.startswith("theme-") else "default"
                       for c in template_dir.glob("theme*.css"))
            )
            sys.exit(f"错误：没有主题 {args.theme}（可用：{available}）")
    else:
        css_path = template_dir / "theme.css"
    if not css_path.exists():
        sys.exit(f"错误：找不到样式文件 {css_path}")
    raw_html = html_path.read_text(encoding="utf-8")
    image_base = Path(args.image_base).resolve() if args.image_base else html_path.parent
    images = collect_images(raw_html, image_base)
    local_images = [i for i in images if i["kind"] in ("file", "data")]
    remote_images = [i for i in images if i["kind"] == "remote"]
    missing = [i for i in images if i["kind"] == "missing"]
    missing_files = [i for i in local_images if i["kind"] == "file" and i["path"] and not i["path"].is_file()]

    if missing:
        sys.exit(f"错误：有 {len(missing)} 个 <img> 没有 src")
    if missing_files:
        listing = "\n".join(f"  - {i['path']}" for i in missing_files)
        sys.exit(f"错误：这些本地图片不存在（基准目录 {image_base}）：\n{listing}\n"
                 "  提示：用 --image-base 指定图片目录，或把图片放到 HTML 同目录下")
    if args.images == "remote" and local_images:
        listing = "\n".join(f"  - {i['src']}" for i in local_images)
        sys.exit(f"错误：--images remote 要求全部是公网外链，但这些是本地图片：\n{listing}\n"
                 "  去掉 --images remote（默认 auto 会自动本地上传）")
    if args.images == "upload" and remote_images:
        listing = "\n".join(f"  - {i['src']}" for i in remote_images)
        sys.exit(f"错误：--images upload 要求全部本地图片，但正文里还有外链：\n{listing}")

    image_problems = validate_local_images(local_images, args.allow_unsafe_images)
    if image_problems:
        lines = []
        for item in image_problems:
            lines.append(f"  - {item['path'].name}：{'；'.join(item['reasons'])}")
        fixes = "\n".join(
            f'    uv run scripts/optimize_image.py --in "{item["path"]}" --inplace'
            for item in image_problems
        )
        message = (
            "这些图片微信不会收（正文图只收 png/jpg 且 <1MB，见 references/image-spec.md）：\n"
            + "\n".join(lines)
            + "\n  不用重新生图，本地转一下就能过：\n"
            + fixes
            + ("\n  确实要放行（例如动图）再加 --allow-unsafe-images。"
               if not args.allow_unsafe_images else
               "\n  webp/svg/avif 平台不收，这个开关也放不过，必须转成 png/jpg。")
        )
        if args.preview:
            print("!!! 注意（预览照常生成）：" + message)
        else:
            sys.exit("错误：" + message)

    inlined_html = inline_css(raw_html, css_path.read_text(encoding="utf-8"))
    plain_text = BeautifulSoup(raw_html, "lxml").get_text("\n", strip=True)

    if args.preview:
        # 预览是本机文件：本地图片换成 file:// URI 即可显示，不用上传也不用图床
        preview_body = rewrite_preview_images(inlined_html, local_images)
        preview_doc = (
            "<!DOCTYPE html><html><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<style>body{max-width:677px;margin:20px auto;background:#fff;}</style>"
            f"</head><body>{preview_body}</body></html>"
        )
        Path(args.preview).write_text(preview_doc, encoding="utf-8")
        print(f"预览文件已生成: {Path(args.preview).resolve()}"
              f"（本地图片 {len(local_images)} 张，以 file:// 直接引用）")
        return

    try:
        if args.dry_run:
            dry_run(inlined_html, plain_text, args, images)
            return
        publish(args, inlined_html, plain_text, images)
    except BskError as exc:
        sys.exit(f"错误：{exc}")


if __name__ == "__main__":
    main()
