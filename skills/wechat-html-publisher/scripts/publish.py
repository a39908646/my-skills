# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "playwright>=1.45.0",
#     "premailer>=3.10.0",
#     "beautifulsoup4>=4.12.0",
#     "lxml>=5.0.0",
# ]
# ///

import argparse
import os
import platform
import re
import sys
from pathlib import Path

from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
from premailer import Premailer


def default_profile_dir() -> Path:
    """登录态保存到用户级缓存目录，不写入 skill 安装目录。"""
    system = platform.system()
    if system == "Windows":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    elif system == "Darwin":
        base = Path.home() / "Library" / "Caches"
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "wechat-html-publisher" / "profile"


def inline_css(raw_html: str, css_text: str) -> str:
    """将外部 CSS 编译为微信公众号认可的纯内联样式"""
    full_doc = f"<html><head><style>{css_text}</style></head><body>{raw_html}</body></html>"
    p = Premailer(
        full_doc,
        strip_important=True,
        keep_style_tags=False,
        remove_classes=True,
        cssutils_logging_level="CRITICAL",
    )
    inlined = p.transform()
    soup = BeautifulSoup(inlined, "lxml")
    body = soup.find("body")
    return body.decode_contents() if body else inlined


def publish_via_browser(
    inlined_html: str,
    title: str,
    author: str,
    profile_dir: Path,
    auto_save: bool = True,
):
    mod_key = "Meta" if platform.system() == "Darwin" else "Control"

    with sync_playwright() as p:
        # 持久化上下文保存登录态，扫码一次后长期免登
        context = p.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            headless=False,
            viewport={"width": 1366, "height": 860},
            args=["--disable-blink-features=AutomationControlled"],
        )

        page = context.pages[0] if context.pages else context.new_page()
        page.goto("https://mp.weixin.qq.com/", wait_until="domcontentloaded")

        # 检查是否已登录（登录后 URL 会带上 token=xxxx）
        if "token=" not in page.url:
            print(f">>> 登录态目录: {profile_dir}")
            print(">>> 请在弹出的浏览器窗口中用微信扫码登录公众号后台...")
            page.wait_for_url(re.compile(r".*token=\d+.*"), timeout=180_000)
            print(">>> 登录成功！")

        match = re.search(r"token=(\d+)", page.url)
        if not match:
            raise RuntimeError(f"无法从 URL 中提取 token: {page.url}")
        token = match.group(1)

        # 直接跳转至新建图文消息编辑器
        editor_url = (
            f"https://mp.weixin.qq.com/cgi-bin/appmsg?"
            f"t=media/appmsg_edit_v2&action=edit&isNew=1&type=77&createType=0&token={token}&lang=zh_CN"
        )
        page.goto(editor_url, wait_until="domcontentloaded")

        # 等待标题输入框加载完成
        title_input = page.locator("#title")
        title_input.wait_for(state="visible", timeout=30_000)

        if title:
            title_input.fill(title)
        if author:
            author_input = page.locator("#author")
            if author_input.count() > 0:
                author_input.fill(author)

        # 通过临时标签页渲染并复制富文本，确保 100% 保留内联样式
        temp_page = context.new_page()
        temp_page.set_content(
            f"<!DOCTYPE html><html><head><meta charset='utf-8'></head><body>{inlined_html}</body></html>"
        )
        temp_page.keyboard.press(f"{mod_key}+KeyA")
        temp_page.keyboard.press(f"{mod_key}+KeyC")
        temp_page.close()

        # 切回编辑器并定位正文区域（兼容新版 ProseMirror 与旧版 UEditor）
        page.bring_to_front()
        editor_area = page.locator(".ProseMirror, .edui-body-container").first
        editor_area.wait_for(state="visible", timeout=15_000)
        editor_area.click()
        page.wait_for_timeout(300)
        page.keyboard.press(f"{mod_key}+KeyV")

        # 等待微信后台自动处理粘贴内容及外链图片转存
        print(">>> 正文已粘贴，等待编辑器渲染与图片转存...")
        page.wait_for_timeout(3000)

        if auto_save:
            save_btn = page.locator("#js_submit")
            if save_btn.count() > 0:
                save_btn.click()
                page.wait_for_timeout(2000)
                print(">>> 已点击「保存为草稿」！请在浏览器中核对封面图后关闭窗口。")
            else:
                print(">>> 未找到自动保存按钮，请手动点击保存。")
        else:
            print(">>> 已停留在编辑页（--no-save 模式），请手动微调并保存。")

        # 保持浏览器打开，直到用户手动关闭窗口
        print(">>> 确认无误后直接关闭浏览器窗口即可结束脚本。")
        try:
            page.wait_for_event("close", timeout=0)
        except Exception:
            pass
        context.close()


def main():
    parser = argparse.ArgumentParser(description="通过浏览器自动化将高定 HTML 导入微信公众号草稿箱")
    parser.add_argument("--html", required=True, help="输入的语义化 HTML 文件路径")
    parser.add_argument("--css", help="自定义 CSS 路径，默认使用 templates/theme.css")
    parser.add_argument("--preview", help="仅输出本地预览 HTML 文件，不启动浏览器")
    parser.add_argument("--title", default="", help="文章标题")
    parser.add_argument("--author", default="", help="作者名")
    parser.add_argument("--no-save", action="store_true", help="只粘贴不自动点击保存草稿")
    parser.add_argument("--profile-dir", help="浏览器登录态目录，默认使用用户缓存目录")
    args = parser.parse_args()

    html_path = Path(args.html).resolve()
    if not html_path.exists():
        sys.exit(f"错误：找不到 HTML 文件 {html_path}")

    skill_root = Path(__file__).resolve().parent.parent
    css_path = Path(args.css).resolve() if args.css else skill_root / "templates" / "theme.css"
    inlined_html = inline_css(html_path.read_text(encoding="utf-8"), css_path.read_text(encoding="utf-8"))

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

    profile_dir = Path(args.profile_dir).resolve() if args.profile_dir else default_profile_dir()
    publish_via_browser(
        inlined_html=inlined_html,
        title=args.title,
        author=args.author,
        profile_dir=profile_dir,
        auto_save=not args.no_save,
    )


if __name__ == "__main__":
    main()
