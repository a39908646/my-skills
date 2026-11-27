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
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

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


def publish(args, inlined_html: str, plain_text: str) -> None:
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

        print(">>> 注入正文…")
        report = insert_content(session, inlined_html, plain_text, args.chunk_chars, args.insert_timeout)
        print(f">>> 插入方式: {report.get('strategy')}  正文长度 {report.get('before')} → {report.get('after')} 字"
              f"  图片 {report.get('images')} 张")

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


def dry_run(html: str, plain: str, args) -> None:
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
        "bsk click --selector #js_submit --session <id>" if not args.no_save else "（--no-save：跳过点击保存）",
        "bsk close <id>",
    ):
        print(f"  - {step}")


def main() -> None:
    parser = argparse.ArgumentParser(description="把高定 HTML 导入微信公众号草稿箱（通过 BrowserSkill，无需 Playwright）")
    parser.add_argument("--html", help="输入的语义化 HTML 文件路径（--check 时不需要）")
    parser.add_argument("--css", help="自定义 CSS 路径，默认 templates/theme.css")
    parser.add_argument("--preview", help="仅生成本地预览 HTML，不启动浏览器")
    parser.add_argument("--title", default="", help="文章标题")
    parser.add_argument("--author", default="", help="作者名")
    parser.add_argument("--no-save", action="store_true", help="只粘贴不点保存草稿")
    parser.add_argument("--keep-open", action="store_true", help="结束后不关闭 Agent Window")
    parser.add_argument("--login-timeout", type=float, default=180, help="等待扫码登录秒数（默认 180）")
    parser.add_argument("--insert-timeout", type=float, default=120, help="正文注入超时秒数（默认 120）")
    parser.add_argument("--chunk-chars", type=int, default=6000, help="分块注入时每块字符数（默认 6000）")
    parser.add_argument("--check", action="store_true", help="只检查 bsk 与浏览器连接，不发布")
    parser.add_argument("--dry-run", action="store_true", help="只打印将要执行的 bsk 命令，不接触浏览器")
    args = parser.parse_args()

    if args.check:
        try:
            preflight()
            print("bsk 与浏览器连接正常。")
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
    css_path = Path(args.css).resolve() if args.css else skill_root / "templates" / "theme.css"
    raw_html = html_path.read_text(encoding="utf-8")
    inlined_html = inline_css(raw_html, css_path.read_text(encoding="utf-8"))
    plain_text = BeautifulSoup(raw_html, "lxml").get_text("\n", strip=True)

    if args.preview:
        preview_doc = (
            "<!DOCTYPE html><html><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<style>body{max-width:677px;margin:20px auto;background:#fff;}</style>"
            f"</head><body>{inlined_html}</body></html>"
        )
        Path(args.preview).write_text(preview_doc, encoding="utf-8")
        print(f"预览文件已生成: {Path(args.preview).resolve()}")
        return

    try:
        if args.dry_run:
            dry_run(inlined_html, plain_text, args)
            return
        publish(args, inlined_html, plain_text)
    except BskError as exc:
        sys.exit(f"错误：{exc}")


if __name__ == "__main__":
    main()
