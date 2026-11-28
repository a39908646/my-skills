# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "beautifulsoup4>=4.12.0",
#     "lxml>=5.0.0",
# ]
# ///
"""语义源层：给「可编辑文本块」发持久 id，并支持按 id 回写文字。

为什么需要它 —— 旧链路里「内容」和「样式」是同一份内联 HTML，
改一个字就得重跑整套排版/上传/注入，而且改完的文件没法再和编辑器里的稿子对齐。
这里把源稿当成「语义源」：只写标签和文字，不写样式，
每个叶子文本块挂一个稳定的 `data-eid`，本地编辑面按 id 回写，
样式则永远由 templates/*.css 在编译期重算。样式因此不会被编辑动作破坏。

id 规则：
  · 只挂在「叶子文本块」上（p / h1-h5 / li / td / th / figcaption / dt / dd），
    也就是内部不再包含块级元素的那一层；
  · 已存在的 data-eid 一律保留（顺序调整、增删段落都不会串号）；
  · 新块按文档顺序补号 e1、e2…，最大号往后接。
"""

from __future__ import annotations

import re
from pathlib import Path

from bs4 import BeautifulSoup, NavigableString, Tag

BLOCK_TAGS = {
    "p", "h1", "h2", "h3", "h4", "h5", "h6",
    "li", "td", "th", "figcaption", "dt", "dd",
}

# 这些标签「当且仅当没有块级子节点」时，本身就是一个可编辑文本块
# （`<blockquote>一句话</blockquote>` 很常见，不补进来的话它编辑不了）
LEAF_EXTRA = {"blockquote"}

# 内部含这些标签就不算「叶子文本块」——它们自己会再出可编辑块
CONTAINER_TAGS = {
    "div", "section", "article", "blockquote", "ul", "ol", "table", "tr", "tbody",
    "thead", "figure", "header", "footer", "aside", "pre", "details",
}

EID_ATTR = "data-eid"
EID_RE = re.compile(r"^e(\d+)$")

# 回写时允许保留的行内标签（其余一律降级成纯文本，防止有人往里塞 script/style）
INLINE_ALLOWED = {
    "strong", "b", "em", "i", "u", "s", "del", "ins", "mark", "small", "sub", "sup",
    "br", "code", "kbd", "span", "a",
}
# 这些属性一律剥掉（内联样式会破坏「样式由编译期决定」这个前提）
STRIP_ATTRS = {"style", "class", "onclick", "onerror", "onload", "id"}


def _has_block_child(tag: Tag) -> bool:
    for child in tag.children:
        if isinstance(child, Tag) and child.name in CONTAINER_TAGS | BLOCK_TAGS:
            return True
    return False


def iter_editable(soup: BeautifulSoup) -> list[Tag]:
    """按文档顺序返回所有可编辑的叶子文本块。"""
    out = []
    for tag in soup.find_all(BLOCK_TAGS | LEAF_EXTRA):
        if not isinstance(tag, Tag) or _has_block_child(tag):
            continue
        if tag.name in LEAF_EXTRA and not tag.get_text(strip=True):
            continue
        out.append(tag)
    return out


def ensure_eids(soup: BeautifulSoup) -> tuple[int, int]:
    """补齐缺失的 data-eid。返回 (新增数, 总块数)。"""
    used = []
    for tag in soup.find_all(attrs={EID_ATTR: True}):
        m = EID_RE.match(str(tag.get(EID_ATTR)).strip())
        if m:
            used.append(int(m.group(1)))
    next_no = (max(used) + 1) if used else 1

    added = 0
    blocks = iter_editable(soup)
    for tag in blocks:
        if EID_RE.match(str(tag.get(EID_ATTR) or "").strip()):
            continue
        tag[EID_ATTR] = f"e{next_no}"
        next_no += 1
        added += 1
    return added, len(blocks)


def parse(path: Path) -> BeautifulSoup:
    """读语义源并补齐 id（内存里；要不要落盘由调用方决定）。"""
    raw = path.read_text(encoding="utf-8-sig")
    soup = BeautifulSoup(raw, "lxml")
    ensure_eids(soup)
    return soup


def dump(soup: BeautifulSoup) -> str:
    """序列化回文件。lxml 解析器会补 html/body，这里剥掉只留片段。"""
    body = soup.find("body")
    text = body.decode_contents() if body else str(soup)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text + "\n"


def save(path: Path, soup: BeautifulSoup) -> None:
    path.write_text(dump(soup), encoding="utf-8")


def _fragment(html: str) -> Tag:
    """把一段 HTML 片段包进 div 里解析。

    必须用 html.parser：lxml 解析裸文本会自动包一层 `<p>`，
    回写后就变成 `<p data-eid="e2"><p>…</p></p>` 这种嵌套段落。
    """
    soup = BeautifulSoup(f"<div id='__frag__'>{html or ''}</div>", "html.parser")
    return soup.find(id="__frag__")


def _clean_fragment(html: str) -> str:
    """白名单清洗用户/编辑器回传的行内 HTML。

    只允许行内标签；块级标签（p/div/table…）一律拆掉外壳保留文字，
    否则从浏览器粘一段带块级结构的 HTML 进来会把语义源的层级搞乱。
    """
    frag = _fragment(html)
    for tag in list(frag.find_all(True)):
        name = tag.name.lower()
        if name in INLINE_ALLOWED:
            keep = {}
            if name == "a":
                href = tag.get("href") or ""
                if href.startswith(("http://", "https://", "mailto:")):
                    keep["href"] = href
            for attr, value in tag.attrs.items():
                if attr.startswith("data-"):
                    keep[attr] = value
            tag.attrs = keep
            continue
        if name in ("script", "style", "iframe", "object", "embed", "link", "meta"):
            tag.decompose()
            continue
        # 其它标签：拆壳保内容
        tag.unwrap()

    return "".join(str(c) for c in frag.children).strip()


def apply_edits(
    path: Path,
    edits: dict[str, str],
    expects: dict[str, dict] | None = None,
) -> tuple[BeautifulSoup, list[str]]:
    """按 data-eid 回写文本块的 innerHTML，落盘，返回 (新 soup, 告警列表)。

    只改「文字」，不动结构：返回的 soup 里每个块的位置、标签、data-eid 都在原处。

    expects 可选，形如 {eid: {"tag": "p", "text": "原文快照"}}：
    浏览器里提交的改动如果和当前源稿对不上（tag 变了 / 原文已经被人改过），
    就跳过并告警——避免把一段文字写错到另一个块里。
    """
    soup = parse(path)
    index = {str(tag.get(EID_ATTR)): tag for tag in soup.find_all(attrs={EID_ATTR: True})}
    warnings: list[str] = []
    for eid, html in edits.items():
        tag = index.get(str(eid))
        if tag is None:
            warnings.append(f"{eid}: 源稿里没有这个块，已跳过")
            continue
        want = (expects or {}).get(str(eid)) or {}
        want_tag = want.get("tag")
        if want_tag and tag.name != want_tag:
            warnings.append(f"{eid}: 源稿里是 <{tag.name}>，编辑器以为是 <{want_tag}>，已跳过（源稿被改过？）")
            continue
        want_text = want.get("text")
        if want_text is not None and tag.get_text(" ", strip=True) != want_text:
            warnings.append(f"{eid}: 原文已变（浏览器快照与源稿不一致），已跳过")
            continue
        cleaned = _clean_fragment(html)
        if not re.sub(r"<[^>]+>", "", cleaned).strip():
            warnings.append(f"{eid}: 内容是空的，已跳过（避免误删整段）")
            continue
        tag.clear()
        # 必须先落到 list：node 从 fragment 里搬走后，原来的 children 迭代器会失效，
        # 直接 for node in _fragment(cleaned).children 会丢标签（实测丢掉 <strong>）
        for node in list(_fragment(cleaned).children):
            tag.append(node)
    save(path, soup)
    return soup, warnings


def plain_text(soup: BeautifulSoup) -> str:
    return soup.get_text("\n", strip=True)
