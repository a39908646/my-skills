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

注入链路（2026-11-28 真机实测，见审计报告 1.6 节）：

  标题  bsk fill --selector .title-editor__input .ProseMirror
  正文  window.__mpBodyChecktextView.pasteHTML(inlined_html)
        微信编辑器正文就是 ProseMirror，pasteHTML 走它自己的解析器，
        块级标签的原始 style 会存进 para.attributes，内联样式因此保留。
  图片  bsk upload 在本机不可用（CDP setFileInputFiles 返回 Not allowed），
        改为在页面里用 base64 造 File → 写进 #js_editor_insertimage 的
        file input → 派发 change，由微信自己上传，换回 mmbiz URL。

所有动作都必须带一次新鲜的 bsk observation（bsk 0.5+ 的强制要求），
没有这一步连 navigate 都会被拒。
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

# 同目录的 blocks/source 是平级模块：被当成脚本跑时脚本目录自动在 sys.path 里，
# 但被 import（serve.py / 测试）时不会，所以这里显式补上。
sys.path.insert(0, str(Path(__file__).resolve().parent))

import blocks as blocklib
import source as sourcelib

MP_HOME = "https://mp.weixin.qq.com/"
EDITOR_URL = (
    "https://mp.weixin.qq.com/cgi-bin/appmsg?"
    "t=media/appmsg_edit_v2&action=edit&isNew=1&type=77&createType=0&token={token}&lang=zh_CN"
)
# 实测（2026-11-29）：isNew=0 + appmsgid 打开的就是草稿箱里那一篇，编辑器正常加载。
# 这是「改一版就多一篇草稿」的解法：更新而不是新建。
EDITOR_URL_UPDATE = (
    "https://mp.weixin.qq.com/cgi-bin/appmsg?"
    "t=media/appmsg_edit_v2&action=edit&isNew=0&type=77&appmsgid={appmsgid}&token={token}&lang=zh_CN"
)
# 草稿箱列表（实测能用）：卡片祖先 div 上带 data-appid
DRAFT_LIST_URL = (
    "https://mp.weixin.qq.com/cgi-bin/appmsg?"
    "begin=0&count=20&type=77&action=list_card&token={token}"
)

# 实测（2026-11-28）：页面上 .ProseMirror 有两个，标题在前 ——
# 所以绝不能再用 `.ProseMirror` 这种宽选择器去找正文。
BODY_SELECTOR = "#ueditor_0 .ProseMirror"
TITLE_SELECTOR = ".title-editor__input .ProseMirror"
AUTHOR_SELECTOR = "#author"
SAVE_SELECTOR = "#js_submit"
IMAGE_INPUT_SELECTOR = "#js_editor_insertimage input[type=file]"

# 浏览器控制浮层里显示的身份（让用户看得出来是谁在动鼠标）
AGENT_NAME = "柚子的驴"
PROJECT_LABEL = "公众号发布"

# `bsk doctor` 里必须全 ok 的检查项 → 不满足时给用户的修法
REQUIRED_DOCTOR_CHECKS = {
    "daemon running": "启动 daemon：`bsk daemon start`",
    "extension connected": "在 Chrome/Edge 装 BrowserSkill 扩展，并保持该 profile 的窗口开着",
    "local connection verification": "配对没完成：跑 `bsk daemon pair`，在扩展弹窗里确认",
    "browser protocol compatible": "扩展与 bsk 版本不一致：`bsk update` 后重启浏览器",
    "feature availability": "扩展/daemon 功能不齐：`bsk update` 后重启浏览器",
}

# 校验阈值：正文按去空白字符数比较；样式节点允许少量损耗（微信会合并重复 style）
CHARS_MIN_RATIO = 0.95
STYLED_MIN_RATIO = 0.80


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


def _run(*args: str, timeout: float = 120) -> subprocess.CompletedProcess:
    cmd = [bsk_bin(), *args]
    return subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout
    )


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


def obs_of(session: str, timeout: float = 120) -> str:
    """取一次新鲜的 observation —— bsk 0.5+ 每个动作都要一个，用完即废。"""
    proc = _run("sync", "--session", session, "--json", timeout=timeout)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise BskError(f"`bsk sync --session {session}` 失败\n{detail}")
    data = _extract_json(proc.stdout) or {}
    oid = data.get("observation_id")
    if not oid:
        raise BskError(f"bsk sync 没有返回 observation_id：{proc.stdout[:400]}")
    return oid


def act(session: str, *args: str, timeout: float = 180, want_json: bool = True, attempts: int = 4):
    """带 observation 执行一个动作。

    bsk 0.5+ 的严格模式：observation 取完后页面一变（公众号编辑器一直在动）
    就报 observation_changed 并拒执行。所以这是个「重新观察再试」的小循环，
    不是刷屏重试：每次都用新 observation，且只对这两类错误重试。
    """
    last = ""
    for attempt in range(attempts):
        cmd = [*args, "--session", session, "--observation", obs_of(session)]
        if want_json:
            cmd.append("--json")
        proc = _run(*cmd, timeout=timeout)
        if proc.returncode == 0:
            if not want_json:
                return proc
            data = _extract_json(proc.stdout)
            if data is None:
                raise BskError(f"无法解析 bsk 输出：{proc.stdout[:400]}")
            return data
        last = (proc.stderr or proc.stdout or "").strip()
        if "observation_changed" not in last and "observation_required" not in last:
            break
        time.sleep(0.4 + 0.3 * attempt)
    raise BskError(f"`bsk {' '.join(args[:2])} …` 失败\n{last}")


def ev(session: str, expression: str, timeout: float = 60, attempts: int = 3):
    """在页面里求值，返回 JS 的值。

    用 --unverified：脚本自己先检查前置条件（__mpBodyChecktextView 在不在），
    被检查的东西不对就直接 return {error}，不靠 bsk 的截图比对。
    否则公众号页面一直在动，observation 一取就过期，evaluate 永远被拒。

    但 --unverified 仍要求 control context 是新的：点保存/上传这类动作会让它失效，
    所以遇到 control_context_invalid 就重新 sync 一次再试，不是无脑重试。
    """
    last = ""
    for attempt in range(attempts):
        # control context 由 cooperate sync 提供；navigate/click/保存 都会把它作废。
        try:
            obs_of(session)
        except BskError as exc:
            last = str(exc)
            time.sleep(0.6 + 0.4 * attempt)
            continue
        proc = _run(
            "evaluate", expression, "--session", session, "--unverified",
            "--timeout", f"{int(timeout)}s", "--json", timeout=timeout + 30,
        )
        if proc.returncode == 0:
            data = _extract_json(proc.stdout)
            if data is None:
                raise BskError(f"无法解析 bsk evaluate 输出：{proc.stdout[:400]}")
            if isinstance(data, dict):
                for key in ("value", "result", "data", "output"):
                    if key in data:
                        return data[key]
                return data
            return data
        last = (proc.stderr or proc.stdout or "").strip()
        if "control_context" not in last and "synchronize" not in last.lower():
            break
        try:
            obs_of(session)  # 重新同步＝刷新 control context
        except BskError:
            pass
        time.sleep(0.6 + 0.4 * attempt)
    raise BskError(f"bsk evaluate 失败\n{last[:800]}")


def js_error(value) -> str | None:
    if isinstance(value, dict) and value.get("error"):
        return str(value["error"])
    return None


# --------------------------------------------------------------------------- #
# 页面动作
# --------------------------------------------------------------------------- #
def fill(session: str, selector: str, value: str, timeout: float = 90) -> None:
    act(session, "fill", "--selector", selector, "--value", value, timeout=timeout)


def click(session: str, selector: str, timeout: float = 90) -> None:
    act(session, "click", "--selector", selector, timeout=timeout)


def wait_selector(session: str, selector: str, timeout_s: float = 90, must: bool = True) -> bool:
    proc = _run(
        "wait-for-element", "--selector", selector, "--state", "visible",
        "--timeout", f"{int(timeout_s)}s", "--session", session,
        "--observation", obs_of(session), "--json",
        timeout=timeout_s + 60,
    )
    data = _extract_json(proc.stdout) or {}
    ok = bool(data.get("satisfied") or data.get("found") or data.get("visible")) or proc.returncode == 0
    if not ok and must:
        raise BskError(f"等不到元素 {selector}（{int(timeout_s)}s）")
    return ok


def prepare_editor(session: str) -> None:
    """等编辑器就位：正文 ProseMirror 和视图实例都必须可用。"""
    wait_selector(session, BODY_SELECTOR, 90)
    probe = ev(
        session,
        "(() => ({view: typeof window.__mpBodyChecktextView,"
        " body: !!document.querySelector(%s),"
        " title: !!document.querySelector(%s)}))()"
        % (json.dumps(BODY_SELECTOR), json.dumps(TITLE_SELECTOR)),
        timeout=40,
    )
    if not isinstance(probe, dict) or probe.get("view") != "object":
        raise BskError(
            "公众号编辑器结构变了：找不到 window.__mpBodyChecktextView。\n"
            "  先跑 `uv run scripts/publish.py --probe-editor` 看现场，"
            "再改 BODY_SELECTOR / 注入方式 —— 不要靠猜。"
        )
    if not probe.get("title"):
        raise BskError(f"找不到标题编辑器 {TITLE_SELECTOR}")


# --------------------------------------------------------------------------- #
# 正文注入（ProseMirror pasteHTML）
# --------------------------------------------------------------------------- #
MAX_EXPR_CHARS = 20000  # Windows 命令行上限 32767，留余量给 bsk 自身参数
CHUNK_EXPR_TEMPLATE = "window.__%(var)s = window.__%(var)s || []; window.__%(var)s.push(%(payload)s); window.__%(var)s.length"

JS_READBACK = r"""
(() => {
  const view = window.__mpBodyChecktextView;
  if (!view) return {error: '没有 window.__mpBodyChecktextView'};
  const dom = view.dom;
  const imgs = [...dom.querySelectorAll('img')]
    .filter(el => !el.classList.contains('ProseMirror-separator'));
  const styled = [...dom.querySelectorAll('[style]')]
    .filter(el => (el.getAttribute('style') || '').trim().length > 0
                  && !el.classList.contains('ProseMirror-widget')
                  && !el.classList.contains('editor_content_placeholder'));
  return {
    chars: view.state.doc.textContent.replace(/\s+/g, '').length,
    paragraphs: view.state.doc.content.childCount,
    images: imgs.length,
    image_srcs: imgs.map(el => el.getAttribute('src') || ''),
    styled_nodes: styled.length,
    has_background: styled.some(el => /background|gradient/i.test(el.getAttribute('style') || '')),
  };
})()
"""

JS_INJECT = r"""
(() => {
  const html = window.__bskHtml ? window.__bskHtml.join('') : '';
  delete window.__bskHtml;
  if (!html) return {error: '没有收到待插入的 HTML'};
  const view = window.__mpBodyChecktextView;
  if (!view) return {error: '没有 window.__mpBodyChecktextView'};
  view.focus();
  // 清空后从文档开头注入，保证可重复执行
  view.dispatch(view.state.tr.delete(0, view.state.doc.content.size));
  view.pasteHTML(html);
  return {html_len: html.length};
})()
"""


def plan_chunks(payload: str, var: str, chunk_chars: int) -> list[str]:
    pieces = [payload[i : i + chunk_chars] for i in range(0, len(payload), chunk_chars)] or [""]
    return [
        CHUNK_EXPR_TEMPLATE % {"var": var, "payload": json.dumps(piece, ensure_ascii=False)}
        for piece in pieces
    ]


def stage_payload(session: str, payload: str, var: str, chunk_chars: int, timeout: float) -> int:
    """把长字符串分块塞进页面变量，规避命令行长度限制。"""
    planned = plan_chunks(payload, var, chunk_chars)
    for expr in planned:
        if len(expr) > MAX_EXPR_CHARS:
            raise BskError(f"分块过大：单条表达式 {len(expr)} 字符")
        result = ev(session, expr, timeout=timeout)
        if js_error(result):
            raise BskError(f"分块暂存失败：{result}")
    return len(planned)


def inject_body(session: str, html: str, chunk_chars: int, timeout: float) -> dict:
    """把 inlined_html 塞进正文编辑器，返回编辑器自己的读回结果。"""
    stage_payload(session, html, "bskHtml", chunk_chars, timeout)
    result = ev(session, JS_INJECT, timeout=timeout)
    err = js_error(result)
    if err:
        raise BskError(f"正文注入失败：{err}")
    back = ev(session, JS_READBACK, timeout=timeout)
    err = js_error(back)
    if err:
        raise BskError(f"正文读回失败：{err}")
    return back if isinstance(back, dict) else {}


# --------------------------------------------------------------------------- #
# 图片：页面内 base64 → File → 微信自己的上传器
# --------------------------------------------------------------------------- #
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
EXT_MIME = {v: k for k, v in IMAGE_MIME_EXT.items()}
EXT_MIME.update({".jpeg": "image/jpeg"})

JS_IMG_STATE = r"""
(() => {
  const view = window.__mpBodyChecktextView;
  if (!view) return {error: '没有 window.__mpBodyChecktextView'};
  const imgs = [...view.dom.querySelectorAll('img')]
    .filter(el => !el.classList.contains('ProseMirror-separator'));
  return {
    srcs: imgs.map(el => el.getAttribute('src') || ''),
    nodes: imgs.map(el => {
      const attrs = {};
      for (const a of el.attributes) attrs[a.name] = a.value;
      return attrs;
    }),
  };
})()
"""

JS_IMG_UPLOAD = r"""
(() => {
  const b64 = (window.__bskB64 || []).join('');
  delete window.__bskB64;
  if (!b64) return {error: '没有收到图片数据'};
  const view = window.__mpBodyChecktextView;
  if (!view) return {error: '没有 window.__mpBodyChecktextView'};
  const input = document.querySelector(%INPUT%);
  if (!input) return {error: '找不到微信的图片 file input'};
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  const file = new File([bytes], %NAME%, {type: %MIME%});
  // 光标放到正文末尾：微信会把上传结果插在光标处，我们随后删掉它
  try {
    view.focus();
    const size = view.state.doc.content.size;
    const Sel = view.state.selection.constructor;
    const sel = Sel.atEnd ? Sel.atEnd(view.state.doc) : Sel.near(view.state.doc.resolve(size));
    view.dispatch(view.state.tr.setSelection(sel));
  } catch (e) { /* 选区失败不致命，上传仍会插到默认位置 */ }
  const before = [...view.dom.querySelectorAll('img')]
    .map(el => el.getAttribute('src') || '');
  const dt = new DataTransfer();
  dt.items.add(file);
  input.files = dt.files;
  input.dispatchEvent(new Event('change', {bubbles: true}));
  return {before, size: bytes.length, name: file.name};
})()
"""

JS_IMG_DROP = r"""
(() => {
  const view = window.__mpBodyChecktextView;
  const want = %SRC%;
  let pos = null, node = null;
  view.state.doc.descendants((n, p) => {
    if (pos === null && n.type.name === 'image' && (n.attrs.src || '') === want) { pos = p; node = n; }
  });
  if (pos === null) return {removed: false};
  view.dispatch(view.state.tr.delete(pos, pos + node.nodeSize));
  return {removed: true};
})()
"""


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


def materialize_data_uri(src: str, workdir: Path, index: int) -> Path:
    """data:image/...;base64,xxx → 临时文件，好按统一路径读取字节。"""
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


def _wait_new_image(session: str, before: list[str], timeout: float) -> dict | None:
    deadline = time.time() + timeout
    seen = set(before)
    while True:
        state = ev(session, JS_IMG_STATE, timeout=40)
        if js_error(state):
            raise BskError(f"读图片状态失败：{state}")
        for attrs in (state.get("nodes") or []):
            src = attrs.get("src") or ""
            if src and src not in seen and ("mmbiz.qpic.cn" in src or "mmbiz.qlogo.cn" in src):
                return attrs
        if time.time() >= deadline:
            return None
        time.sleep(1.5)


def upload_local_images(
    session: str, images: list[dict], args, chunk_chars: int
) -> dict[str, dict]:
    """把本地图片逐张过微信自己的上传器，换回 mmbiz URL 及其元数据。

    返回 {原 src: {src, data-s, data-type, data-upload, data-imgfileid, class}}。
    bsk upload 在本机不可用（CDP 返回 Not allowed），所以走页面内 File 注入。
    """
    mapping: dict[str, dict] = {}
    todo = [i for i in images if i["kind"] in ("file", "data")]
    if not todo:
        return mapping

    workdir = Path(tempfile.mkdtemp(prefix="youzi-img-"))
    try:
        for index, item in enumerate(todo, start=1):
            path = item.get("path")
            if item["kind"] == "data" or not path:
                path = materialize_data_uri(item["src"], workdir, index)
            path = Path(path)
            label = path.name
            print(f">>> 上传图片 {index}/{len(todo)}：{label}")
            kind = sniff_image(path)
            if kind not in UPLOAD_OK_KINDS:
                print(f"   · 注意：{label} 实际格式是 {kind}，正文图接口可能拒收")
            mime = EXT_MIME.get(path.suffix.lower()) or f"image/{'jpeg' if kind == 'jpg' else kind}"
            payload = base64.b64encode(path.read_bytes()).decode("ascii")
            stage_payload(session, payload, "bskB64", chunk_chars, args.upload_timeout)

            probe = ev(
                session,
                JS_IMG_UPLOAD.replace("%INPUT%", json.dumps(IMAGE_INPUT_SELECTOR))
                .replace("%NAME%", json.dumps(path.name))
                .replace("%MIME%", json.dumps(mime)),
                timeout=args.upload_timeout,
            )
            err = js_error(probe)
            if err:
                raise BskError(f"注入图片失败（{label}）：{err}")

            before = probe.get("before") or [] if isinstance(probe, dict) else []
            attrs = _wait_new_image(session, before, args.upload_timeout)
            if not attrs:
                raise BskError(
                    f"图片上传超时：{label}\n"
                    f"  等了 {int(args.upload_timeout)}s 没等到新的 mmbiz 图片节点。\n"
                    "  排查：uv run scripts/publish.py --probe-editor 看图片入口是否还在 "
                    f"{IMAGE_INPUT_SELECTOR}"
                )
            src = attrs.get("src") or ""
            dropped = ev(session, JS_IMG_DROP.replace("%SRC%", json.dumps(src)), timeout=60)
            if not (isinstance(dropped, dict) and dropped.get("removed")):
                print("   · 警告：上传时插进来的临时图没删掉，草稿里可能多一张重复图")
            mapping[item["src"]] = {
                "src": src,
                "data-s": attrs.get("data-s") or "",
                "data-type": attrs.get("data-type") or "",
                "data-imgfileid": attrs.get("data-imgfileid") or "",
                "data-upload": attrs.get("data-upload") or "1",
                "class": attrs.get("class") or "rich_pages wxw-img",
            }
            print(f"   · 换回 {src[:70]}…")
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    return mapping


# --------------------------------------------------------------------------- #
# 图片：发现 / 重写 / 统计
# --------------------------------------------------------------------------- #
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


def rewrite_uploaded_images(html: str, mapping: dict[str, dict]) -> str:
    """把已上传图片的 mmbiz URL 与元数据写回正文 img 标签。

    元数据（data-s / data-type / data-imgfileid）必须一起写：
    只给 src 的话微信仍能显示，但比例信息会丢，长图容易被压扁。
    """
    if not mapping:
        return html
    soup = _fragment(html)
    for img in soup.find_all("img"):
        src = (img.get("src") or img.get("data-src") or "").strip()
        meta = mapping.get(src)
        if not meta:
            continue
        img.attrs.pop("data-src", None)
        img["src"] = meta["src"]
        img["class"] = meta["class"]
        for key in ("data-s", "data-type", "data-imgfileid", "data-upload"):
            if meta.get(key):
                img[key] = meta[key]
    return _fragment_html(soup, html)


def count_source_styles(html: str) -> int:
    return len(re.findall(r'style="[^"]+"', html))


def count_source_images(html: str) -> int:
    return len(re.findall(r"<img\b", html))


# --------------------------------------------------------------------------- #
# CSS 内联
# --------------------------------------------------------------------------- #
def normalize_fragment(raw_html: str) -> str:
    """把输入归一成「正文片段」。

    很多人（包括上一版排好的预览稿）会直接丢一个完整文档过来：
    `<!DOCTYPE html><html><head><style>…</style></head><body>…</body></html>`。
    直接套 premailer 会嵌套出第二层 html/body，`<style>` 也会把 body 样式揉进去。
    这里先剥到 body 内容、丢掉 head/style/script，保证下游拿到的只是一段片段。
    """
    text = (raw_html or "").lstrip("\ufeff")
    if "<body" not in text.lower() and "<html" not in text.lower():
        return text
    soup = BeautifulSoup(text, "lxml")
    for tag in soup.find_all(["style", "script"]):
        tag.decompose()
    body = soup.find("body")
    return body.decode_contents() if body else text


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
# 体检 / 探测
# --------------------------------------------------------------------------- #
JS_FIND_DRAFT = r"""(() => {
  const want = %s;
  const norm = (s) => (s || "").replace(/\s+/g, "");
  const target = norm(want);
  const cards = [...document.querySelectorAll("[class*=appmsg]")];
  for (const card of cards) {
    if (!norm(card.innerText).includes(target)) continue;
    let node = card;
    for (let d = 0; d < 6 && node; d++, node = node.parentElement) {
      const id = node.getAttribute && (node.getAttribute("data-appid") || node.getAttribute("data-appmsgid"));
      if (id) return {found: true, appmsgid: id, title: (card.innerText || "").trim().slice(0, 60)};
    }
  }
  return {found: false};
})()"""


def find_draft_appmsgid(session: str, token: str, title: str) -> dict:
    """在草稿箱列表里按标题找草稿，返回 {found, appmsgid, title}。只读。"""
    act(session, "navigate", DRAFT_LIST_URL.format(token=token), timeout=180)
    deadline = time.time() + 40
    last = {"found": False}
    while time.time() < deadline:
        last = ev(session, JS_FIND_DRAFT % json.dumps(title)) or {"found": False}
        if isinstance(last, dict) and last.get("found"):
            return last
        time.sleep(2)
    return last if isinstance(last, dict) else {"found": False}


def preflight() -> None:
    """把 bsk 这条链从头查到尾：daemon → 扩展 → 配对 → 协议 → 功能。

    只查「browsers connected」是不够的：**扩展装了但没配对时，它照样显示已连接**，
    而每个动作都会被 permission_denied 挡回来，表现就是「装完就开始疯狂调用、权限不全」。
    """
    checks = doctor_checks()
    if not checks:
        raise BskError("`bsk doctor` 没输出可解析的检查项；先手动跑一次看看。")
    problems = []
    for label, fix in REQUIRED_DOCTOR_CHECKS.items():
        status, detail = checks.get(label, ("missing", "检查项不存在（bsk 版本可能太老）"))
        if status != "ok":
            problems.append(
                f"  · {label}：{status.upper()} — {detail or '无明细'}\n      修法：{fix}"
            )
    if problems:
        raise BskError("bsk 侧环境没准备好，先修这些再发：\n" + "\n".join(problems))
    if not paired_devices():
        raise BskError(
            "daemon 里没有任何「已激活」的本地设备 —— 扩展还没完成配对。\n"
            "  1) 跑 `bsk daemon pair`，它会给出一个配对链接\n"
            "  2) 在要用的浏览器里打开它，并在 BrowserSkill 扩展弹窗里点确认\n"
            "  3) 回来先跑 `uv run scripts/publish.py --check` 验一遍"
        )


def probe_editor(args) -> None:
    """校准用：打开新建图文页，把实测到的结构打出来（不改正文、不保存）。"""
    preflight()
    session, interaction = start_or_reuse_session()
    report_interaction(interaction)
    act_home(session)  # 空白 Agent Window 先导到真实页面，否则 sync 会报 about:
    try:
        token, _ = wait_for_token(session, url_of(session), args.login_timeout)
        act(session, "navigate", EDITOR_URL.format(token=token), timeout=180)
        wait_selector(session, BODY_SELECTOR, 90, must=False)
        facts = ev(
            session,
            """(() => {
  const q = s => { try { return document.querySelectorAll(s).length; } catch (e) { return -1; } };
  const imgInput = document.querySelector(%s);
  return {
    counts: {
      '.ProseMirror': q('.ProseMirror'),
      '#ueditor_0 .ProseMirror': q('#ueditor_0 .ProseMirror'),
      '.title-editor__input .ProseMirror': q('.title-editor__input .ProseMirror'),
      '#author': q('#author'),
      '#js_submit': q('#js_submit'),
      '真 iframe': q('iframe'),
    },
    globals: {
      '__mpBodyChecktextView': typeof window.__mpBodyChecktextView,
      '__mpTitleEditor': typeof window.__mpTitleEditor,
      '__MpEditor': typeof window.__MpEditor,
    },
    image_input: imgInput ? {accept: imgInput.accept, multiple: imgInput.multiple} : null,
    image_input_selector: %s,
  };
})()"""
            % (json.dumps(IMAGE_INPUT_SELECTOR), json.dumps(IMAGE_INPUT_SELECTOR)),
            timeout=60,
        )
        print(json.dumps(facts, ensure_ascii=False, indent=2))
        print("\n对照基准（2026-11-28 实测）：\n"
              "  .ProseMirror = 2（标题在前）、#ueditor_0 .ProseMirror = 1\n"
              "  __mpBodyChecktextView = object、__mpTitleEditor = object\n"
              "  真 iframe = 1（与正文无关）、#js_submit 文案是「保存为草稿」")
    finally:
        if args.keep_open:
            print(">>> --keep-open：窗口保留，你可以手动看一眼。")
        else:
            _run("close", "--session", session, timeout=60)
            print(">>> 已结束浏览器会话。")


def doctor_checks() -> dict[str, tuple[str, str]]:
    """跑一次 `bsk doctor`，把「检查项 → (状态, 明细)」解出来。

    输出是固定列（`ok    daemon running    pid 3728 at …`），列间是两个以上空格。
    """
    proc = _run("doctor", timeout=180)
    text = (proc.stdout or "") + "\n" + (proc.stderr or "")
    checks: dict[str, tuple[str, str]] = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        parts = re.split(r"\s{2,}", line.strip(), maxsplit=2)
        if len(parts) < 2:
            continue
        status = parts[0].strip().lower()
        if status not in ("ok", "warn", "fail", "error", "failed"):
            continue
        label = parts[1].strip()
        detail = parts[2].strip() if len(parts) > 2 else ""
        checks[label] = (status, detail)
    return checks


def paired_devices() -> list[dict]:
    """daemon 里已激活的配对设备（扩展完成配对后才会出现）。"""
    proc = _run("daemon", "devices", "--json", timeout=60)
    data = _extract_json(proc.stdout)
    if not isinstance(data, list):
        return []
    return [d for d in data if isinstance(d, dict) and d.get("status") == "active"]


def list_sessions() -> list[dict]:
    proc = _run("session", "list", "--json", timeout=60)
    data = _extract_json(proc.stdout)
    if not isinstance(data, list):
        return []
    return [s for s in data if isinstance(s, dict) and s.get("session_id")]


def report_interaction(interaction: dict) -> None:
    """把扩展那边的「自动化授权」状态摆到台面上，别默默跑。"""
    if not interaction:
        return
    borrow = interaction.get("borrow_confirmation")
    if borrow == "always":
        print(">>> 扩展设置：借你的标签页需要每次确认（borrow_confirmation=always）。"
              "本脚本用自己的 Agent Window，不受影响；"
              "但要动用你已经开着的标签页时，浏览器里会弹一次确认，得你点。")
    if interaction.get("request_help") != "enabled":
        print("!!! 警告：扩展的 request-help 不是 enabled —— 扫码登录那一步没法叫你，"
              "脚本会一直等到超时。去扩展设置里打开它。")


def start_or_reuse_session() -> tuple[str, dict]:
    """复用已有会话；没有就显式 `session start`，把 agent 身份报到浏览器上。

    直接用 `bsk open` 也能开，但那样浏览器里看不到「谁在操作」，
    而且拿不到 interaction 授权状态——出问题只能干等。
    """
    sessions = list_sessions()
    if sessions:
        item = sessions[0]
        return item["session_id"], item.get("interaction") or {}
    proc = _run(
        "session", "start", "--agent-name", AGENT_NAME, "--project", PROJECT_LABEL,
        "--json", timeout=300,
    )
    if proc.returncode != 0:
        raise BskError(f"bsk session start 失败：{(proc.stderr or proc.stdout).strip()}")
    data = _extract_json(proc.stdout) or {}
    session = data.get("session_id")
    if not session:
        raise BskError(f"bsk session start 未返回 session_id：{proc.stdout[:400]}")
    return session, data.get("interaction") or {}


def act_home(session: str) -> str:
    """把会话导到公众号首页。

    刚 `session start` 出来的 Agent Window 是空白的（`about:`），这时**无法 sync**
    （`frame_unobservable: 0 (about:)`）；而空白页上的第一次 `open` 不需要 observation。
    所以：先试不带 observation 的 open；报 observation 相关错误（已有页面）才改用 act()。
    """
    proc = _run("open", MP_HOME, "--session", session, "--json", timeout=240)
    if proc.returncode == 0:
        return session
    detail = ((proc.stderr or "") + (proc.stdout or "")).strip()
    if "observation" in detail:
        act(session, "open", MP_HOME, timeout=240)
        return session
    raise BskError(f"bsk open {MP_HOME} 失败：{detail[:600]}")


def url_of(session: str) -> str:
    return str(ev(session, "location.href", timeout=40) or "")


def wait_for_token(session: str, first_url: str, timeout: float) -> tuple[str, str]:
    match = re.search(r"token=(\d+)", first_url)
    if match:
        return match.group(1), first_url

    print(">>> 未登录。已在浏览器里请求人工协助，请在窗口中用微信扫码。")
    proc = _run(
        "request-help", "--prompt", "请在此窗口中用微信扫码登录公众号后台，完成后点击“已完成”。",
        "--title", "需要扫码登录", "--session", session,
        timeout=timeout + 60,
    )
    if proc.returncode != 0:
        raise BskError(f"bsk request-help 失败：{(proc.stderr or proc.stdout).strip()}")

    deadline = time.time() + timeout
    while time.time() < deadline:
        current = url_of(session)
        match = re.search(r"token=(\d+)", current)
        if match:
            print(">>> 登录成功。")
            return match.group(1), current
        time.sleep(2)
    raise BskError(f"等待扫码超时（{int(timeout)}s）。当前页面：{url_of(session)}")


# --------------------------------------------------------------------------- #
# 保存
# --------------------------------------------------------------------------- #
JS_TOAST = """(() => {
  const nodes = [...document.querySelectorAll('.weui-desktop-toast, .weui-toast__content, .weui-desktop-tips__content')];
  return nodes.map(el => (el.innerText || '').trim()).filter(Boolean);
})()"""


def wait_toast(session: str, timeout: float = 20) -> str:
    deadline = time.time() + timeout
    seen: list[str] = []
    while time.time() < deadline:
        data = ev(session, JS_TOAST, timeout=30)
        if isinstance(data, list):
            seen = [t for t in data if t]
            if seen:
                return " / ".join(seen)
        time.sleep(1.5)
    return ""


def save_draft(session: str) -> tuple[bool, str]:
    """点「保存为草稿」。返回 (是否确认成功, 说明)。"""
    click(session, SAVE_SELECTOR)
    toast = wait_toast(session, 20)
    if toast:
        ok = bool(re.search(r"保存|成功|已存", toast))
        return ok, toast
    # 没有 toast 时，看编辑器是否转成「草稿已存在」形态（继续保存按钮出现）
    state = ev(
        session,
        "(() => ({continue_save: !!document.querySelector('#js_continue_save'),"
        " url: location.href}))()",
        timeout=40,
    )
    if isinstance(state, dict) and state.get("continue_save"):
        return True, "无提示文案，但页面已出现「继续保存」（草稿已存在）"
    return False, "没有任何成功信号：既没有 toast，也没出现「继续保存」"


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def publish(args, inlined_html: str, plain_text: str, images: list[dict]) -> int:
    preflight()
    session, interaction = start_or_reuse_session()
    print(f">>> session: {session}")
    report_interaction(interaction)
    act_home(session)

    exit_code = 0
    try:
        token, _ = wait_for_token(session, url_of(session), args.login_timeout)

        draft_id = getattr(args, "draft_id", None) or ""
        if not draft_id and getattr(args, "update", False):
            print(">>> --update：在草稿箱里按标题找同一篇…")
            hit = find_draft_appmsgid(session, token, args.title or "")
            if hit.get("found"):
                draft_id = str(hit["appmsgid"])
                print(f">>> 命中草稿 {draft_id}：{hit.get('title', '')}")
            else:
                print(">>> 没找到同名草稿，这次按新建处理")

        if draft_id:
            print(f">>> 打开已有草稿（更新而不是新建）：appmsgid={draft_id}")
            act(session, "navigate", EDITOR_URL_UPDATE.format(appmsgid=draft_id, token=token), timeout=180)
        else:
            print(">>> 打开新建图文页")
            act(session, "navigate", EDITOR_URL.format(token=token), timeout=180)
        prepare_editor(session)

        if args.title:
            fill(session, TITLE_SELECTOR, args.title)
            back = ev(session, "(() => ({t: document.querySelector(%s).innerText}))()"
                      % json.dumps(TITLE_SELECTOR), timeout=40)
            got = (back or {}).get("t", "") if isinstance(back, dict) else ""
            if args.title.strip() not in got:
                raise BskError(f"标题没写进去：期望 {args.title!r}，编辑器里是 {got!r}")
            print(f">>> 标题：{args.title}")

        if args.author:
            if wait_selector(session, AUTHOR_SELECTOR, 10, must=False):
                fill(session, AUTHOR_SELECTOR, args.author)
                print(f">>> 作者：{args.author}")
            else:
                print("!!! 警告：这一版编辑器没有作者输入框，署名没法自动填")

        # 图片：先上传换 URL+元数据，再注入正文（否则 file:// 图会被编辑器直接丢掉）
        uploaded = upload_local_images(session, images, args, args.chunk_chars)
        final_html = rewrite_uploaded_images(inlined_html, uploaded)
        expect_images = count_source_images(final_html)
        expect_styles = count_source_styles(final_html)
        expect_chars = len(re.sub(r"\s+", "", plain_text))

        print(">>> 注入正文（ProseMirror pasteHTML）…")
        back = inject_body(session, final_html, args.chunk_chars, args.insert_timeout)
        actual_chars = int(back.get("chars") or 0)
        actual_images = int(back.get("images") or 0)
        actual_styles = int(back.get("styled_nodes") or 0)
        degraded = actual_styles < max(1, int(expect_styles * STYLED_MIN_RATIO))

        print(f">>> 读回（编辑器里真实存在的）："
              f"文字 {actual_chars}/{expect_chars}，图片 {actual_images}/{expect_images}，"
              f"带样式节点 {actual_styles}/{expect_styles}")

        problems = []
        if actual_chars < expect_chars * CHARS_MIN_RATIO:
            problems.append(f"文字只有 {actual_chars}/{expect_chars}")
        if actual_images < expect_images:
            problems.append(f"图片只有 {actual_images}/{expect_images}")
        if degraded:
            problems.append(f"带样式节点只有 {actual_styles}/{expect_styles}（降级）")
        if problems:
            raise BskError(
                "正文没有完整落进编辑器，已停止（不保存）：\n  - " + "\n  - ".join(problems)
                + "\n  当前是 --keep-open 的话可以直接看浏览器；否则重跑加 --keep-open。"
            )

        if not args.save:
            print(">>> 未保存（默认只停在编辑页）。确认样式无误后加 --save 存成草稿。")
            if args.keep_open:
                print(">>> --keep-open：窗口保留。")
            return exit_code

        if not args.yes:
            if not sys.stdin.isatty():
                raise BskError("非交互环境：要保存必须显式加 --yes（这是硬停点，不是摆设）")
            answer = input(f">>> 即将存成草稿：{args.title or '(无标题)'}。确认？[y/N] ").strip().lower()
            if answer not in ("y", "yes", "是"):
                print(">>> 已取消保存，停在编辑页。")
                return exit_code

        print(">>> 点击「保存为草稿」")
        ok, detail = save_draft(session)
        if not ok:
            raise BskError(f"保存没拿到成功信号：{detail}\n  去草稿箱人工确认，别当成功。")
        print(f">>> 保存结果：{detail}")
        if draft_id:
            print(f">>> 这是更新：草稿箱里还是同一篇（appmsgid={draft_id}），没有新增")
        else:
            print(">>> 这是新建：下次想覆盖这篇，加 --draft-id <appmsgid> 或 --update 按标题找")
        print(">>> 验收要求：关掉再打开这条草稿，确认样式卡片/徽章/图片仍在 —— "
              "只在编辑页看着对不算通过。")
        if args.keep_open:
            print(">>> --keep-open：窗口保留。")
        return exit_code
    finally:
        if not args.keep_open:
            _run("close", "--session", session, timeout=60)
            print(">>> 已结束浏览器会话。")


def dry_run(html: str, plain: str, args, images: list[dict] | None = None) -> None:
    """不碰浏览器，只验证 payload 分块与命令行长度是否安全。"""
    print(f"正文 HTML {len(html)} 字符，纯文本 {len(plain)} 字符，分块 {args.chunk_chars}")
    worst = 0
    for var, payload in (("bskHtml", html), ("bskPlain", plain)):
        planned = plan_chunks(payload, var, args.chunk_chars)
        worst = max(worst, max(len(expr) for expr in planned))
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
        "bsk sync --session <id>  →  每次动作前都要一次新鲜 observation",
        f"bsk navigate <editor_url token={{token}}> --session <id>",
        f"bsk fill --selector {TITLE_SELECTOR} --value <title> --session <id>",
        f"bsk fill --selector {AUTHOR_SELECTOR} --value <author> --session <id>",
        f"bsk evaluate <分块暂存 window.__bskHtml> --session <id>",
        "bsk evaluate <__mpBodyChecktextView.pasteHTML(...)> --session <id>",
        f"bsk evaluate <图片 base64 → File → {IMAGE_INPUT_SELECTOR} → change>  ×{len(todo)}"
        if todo else "（无本地图片，跳过上传）",
        "bsk evaluate <读回 chars / images / styled_nodes> --session <id>",
        f"bsk click --selector {SAVE_SELECTOR} --session <id>（仅 --save）" if args.save
        else "（默认不保存：停在编辑页）",
        "bsk close <id>",
    ):
        print(f"  - {step}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="把高定 HTML 导入微信公众号草稿箱（通过 BrowserSkill，无需 Playwright）"
    )
    parser.add_argument("--html", help="输入的语义化 HTML 文件路径（--check 时不需要）")
    parser.add_argument("--css", help="自定义 CSS 路径，默认 templates/theme.css")
    parser.add_argument("--fidelity", choices=["rich", "safe"], default="rich",
                        help="排版保真度：rich=花活卡片（div+inline-block，好看但微信公众号编辑器里手改会塌）；"
                             "safe=可编辑形态（table/ol/blockquote/p，在里面改字也不塌）")
    parser.add_argument("--draft-id", default=None,
                        help="要更新的草稿 appmsgid（实测 isNew=0 可覆盖同一篇，不再新建）")
    parser.add_argument("--update", action="store_true",
                        help="不给 --draft-id 时，按 --title 在草稿箱里找同名草稿并更新")
    parser.add_argument("--theme", default=None,
                        help="排版主题：minimal / magazine / tech / warm（default=内置雅致主题）；与 --css 互斥，--css 优先")
    parser.add_argument("--list-themes", action="store_true", help="列出 templates/ 下所有可用主题后退出")
    parser.add_argument("--preview", help="仅生成本地预览 HTML，不启动浏览器")
    parser.add_argument("--title", default="", help="文章标题")
    parser.add_argument("--author", default="", help="作者名")
    parser.add_argument("--save", action="store_true",
                        help="真的存成草稿。默认不保存：注入完就停下，等你看过样式再决定")
    parser.add_argument("--yes", action="store_true", help="配合 --save，跳过交互确认（给脚本用）")
    parser.add_argument("--no-save", action="store_true", help="（已废弃）现在默认就不保存")
    parser.add_argument("--keep-open", action="store_true", help="结束后不关闭 Agent Window")
    parser.add_argument("--login-timeout", type=float, default=180, help="等待扫码登录秒数（默认 180）")
    parser.add_argument("--insert-timeout", type=float, default=120, help="正文注入/读回超时秒数（默认 120）")
    parser.add_argument("--chunk-chars", type=int, default=6000, help="分块注入时每块字符数（默认 6000）")
    parser.add_argument("--images", choices=["auto", "upload", "remote"], default="auto",
                        help="图片策略：auto=本地文件走浏览器上传、外链原样保留（默认）；"
                             "upload=全部必须本地（遇到外链报错）；remote=全部必须公网 https 外链")
    parser.add_argument("--image-base", default=None,
                        help="本地图片的相对路径基准目录，默认取 HTML 文件所在目录")
    parser.add_argument("--image-strategy", default=None,
                        help="（已废弃，保留仅为兼容旧命令）图片上传统一走页面内 File 注入")
    parser.add_argument("--upload-timeout", type=float, default=90, help="单张图片等待上传完成秒数（默认 90）")
    parser.add_argument("--allow-unsafe-images", action="store_true",
                        help="放行非 png/jpg（gif/bmp 等）并把体积上限放到 10MB；"
                             "默认按微信正文图口径硬卡 png/jpg ≤1MB，见 references/image-spec.md")
    parser.add_argument("--probe-editor", action="store_true",
                        help="校准用：打开新建图文页，打印实测到的选择器/句柄/图片入口")
    parser.add_argument("--check", action="store_true", help="只检查 bsk 与浏览器连接，不发布")
    parser.add_argument("--dry-run", action="store_true", help="只打印将要执行的 bsk 命令，不接触浏览器")
    args = parser.parse_args()

    if args.no_save:
        print(">>> 提示：--no-save 已废弃 —— 现在默认就不保存，要保存请加 --save。")
    if args.image_strategy:
        print(">>> 提示：--image-strategy 已废弃（bsk upload 在本机不可用，改走页面内 File 注入）。")

    if args.list_themes:
        for css in sorted((Path(__file__).resolve().parent.parent / "templates").glob("theme*.css")):
            name = css.stem[len("theme-"):] if css.stem.startswith("theme-") else "default"
            print(f"  {name:<10} {css.name}")
        return

    if args.check:
        try:
            checks = doctor_checks()
            for label, fix in REQUIRED_DOCTOR_CHECKS.items():
                status, detail = checks.get(label, ("missing", ""))
                mark = "✅" if status == "ok" else "❌"
                extra = f" — {detail}" if detail else ""
                print(f"  {mark} {label}{extra}")
                if status != "ok":
                    print(f"     ↳ 修法：{fix}")
            devices = paired_devices()
            print(f"  {'✅' if devices else '❌'} 已激活的配对设备：{len(devices)} 个")
            preflight()
            print("bsk 与浏览器连接正常，且已配对。")
        except BskError as exc:
            sys.exit(f"错误：{exc}")
        return

    if args.probe_editor:
        try:
            probe_editor(args)
        except BskError as exc:
            sys.exit(f"错误：{exc}")
        return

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

    # utf-8-sig：顺手吃掉 BOM，避免 BOM 混进正文第一个字
    raw_html = normalize_fragment(html_path.read_text(encoding="utf-8-sig"))

    # 语义源 → 展开 data-block（rich 花活 / safe 可编辑），并保证 data-eid 不丢
    _soup = BeautifulSoup(raw_html, "lxml")
    sourcelib.ensure_eids(_soup)
    _seen = blocklib.expand(_soup, fidelity=args.fidelity)
    _body = _soup.find("body")
    raw_html = (_body.decode_contents() if _body else str(_soup)).strip()
    if _seen:
        print(f">>> 块组件（{args.fidelity}）：{', '.join(sorted(set(_seen)))}")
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

    css_text = css_path.read_text(encoding="utf-8")
    if args.fidelity == "safe":
        css_text = css_text + "\n" + blocklib.safe_css(args.theme or "default")

    inlined_html = inline_css(raw_html, css_text)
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
        sys.exit(publish(args, inlined_html, plain_text, images))
    except BskError as exc:
        sys.exit(f"错误：{exc}")


if __name__ == "__main__":
    main()
