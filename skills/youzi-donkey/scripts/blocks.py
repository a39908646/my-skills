# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "beautifulsoup4>=4.12.0",
#     "lxml>=5.0.0",
# ]
# ///
"""块组件双保真渲染：语义源里写一句话，编译期决定「花活」还是「能改」。

为什么要有这一层
----------------
公众号编辑器（ProseMirror）能保存住我们注入的内联样式，但**人在里面编辑**时
会重排节点：回车分新段丢样式、跨段合并取其一、并排的 inline-block 失去支撑。
所以同一份内容需要两种形态：

  rich  花活：div/span + inline-block 并排（好看，但只适合「导入后不再手改」）
  safe  可改：table / ol / blockquote / p（微信公众号编辑器里手改也不塌）

语义源里只写语义标签，例如：

  <section data-block="stat-card">
    <dl><dt>空腹血糖</dt><dd>6.1</dd><dt>餐后两小时</dt><dd>7.8</dd></dl>
  </section>

`expand(soup, fidelity="rich"|"safe", theme="warm")` 把它换成对应形态，
并且保证 **data-eid 集合前后完全一致**（否则本地编辑面就没法按 id 回写了）。
"""

from __future__ import annotations

import re
from typing import Callable

from bs4 import BeautifulSoup, Tag

EID = "data-eid"

# 各主题的取色（从 templates/theme*.css 里读出来的真实值，不是编的）
PALETTE: dict[str, dict[str, str]] = {
    "default": {"accent": "#1a1a1a", "card_bg": "#f7f8fa", "sub": "#777777", "radius": "10px"},
    "magazine": {"accent": "#1f3d33", "card_bg": "#f4f1ea", "sub": "#8a8a8a", "radius": "10px"},
    "minimal": {"accent": "#111111", "card_bg": "#fafafa", "sub": "#999999", "radius": "10px"},
    "tech": {"accent": "#0b6c86", "card_bg": "#f2f7fa", "sub": "#6a7f8f", "radius": "10px"},
    "warm": {"accent": "#e2703a", "card_bg": "#fdf3e7", "sub": "#8a7060", "radius": "10px"},
}

SAFE_CSS = """\
/* 由 scripts/blocks.py 生成：可编辑(safe)形态的块组件。
   只用 table / ol / blockquote / p，节点类型都是公众号编辑器原生支持的。 */
.yz-card {{
  background-color: {card_bg};
  border-radius: {radius};
  padding: 12px 10px;
  text-align: center;
  vertical-align: top;
}}
.yz-num {{
  display: block;
  font-size: 20px;
  font-weight: bold;
  color: {accent};
  line-height: 1.25;
}}
.yz-label {{
  display: block;
  font-size: 12px;
  color: {sub};
  margin-top: 4px;
}}
table.yz-table {{
  width: 100%;
  border-collapse: collapse;
  margin: 18px 0;
  font-size: 13px;
}}
table.yz-table td, table.yz-table th {{
  padding: 10px 8px;
  vertical-align: top;
  text-align: left;
}}
table.yz-table th {{
  color: {accent};
  font-weight: bold;
  border-bottom: 2px solid {accent};
}}
table.yz-table tr + tr td {{
  border-top: 1px solid {card_bg};
}}
ol.yz-steps {{
  margin: 18px 0 22px 0;
  padding-left: 22px;
}}
ol.yz-steps li {{
  margin: 0 0 12px 0;
  font-size: 14px;
  line-height: 1.75;
}}
ol.yz-steps li::marker {{
  color: {accent};
  font-weight: bold;
}}
p.yz-card-p {{
  background-color: {card_bg};
  border-radius: {radius};
  padding: 14px 16px;
  margin: 24px 0;
  font-size: 14px;
  line-height: 1.8;
}}
p.yz-card-p strong {{
  color: {accent};
}}
blockquote.yz-quote {{
  margin: 24px 0;
  padding: 14px 16px;
  background-color: {card_bg};
  border-left: 4px solid {accent};
  border-radius: 0 {radius} {radius} 0;
  font-size: 14px;
  line-height: 1.8;
}}
"""


def safe_css(theme: str) -> str:
    pal = PALETTE.get(theme, PALETTE["default"])
    return SAFE_CSS.format(**pal)


# --------------------------------------------------------------------------- #
# 小工具
# --------------------------------------------------------------------------- #
def _new(soup: BeautifulSoup, name: str, **attrs) -> Tag:
    tag = soup.new_tag(name)
    for key, value in attrs.items():
        if value is not None:
            tag[key.rstrip("_").replace("_", "-")] = value
    return tag


def _eid_of(tag: Tag) -> str | None:
    value = tag.get(EID)
    return str(value) if value else None


def _clone_children(src: Tag, dst: Tag) -> None:
    """把 src 的行内内容搬到 dst（保留 data-eid 及其它 data-*）。"""
    for node in list(src.children):
        dst.append(node.extract())


def _text_children(src: Tag) -> list:
    return [node.extract() for node in list(src.children)]


def _fill(soup: BeautifulSoup, dst: Tag, nodes: list) -> Tag:
    for node in nodes:
        dst.append(node)
    return dst


def _pairs(dl: Tag) -> list[tuple[Tag, Tag]]:
    """把 <dl> 里的 dt/dd 配对；没有 dl 时按「奇数行标签、偶数行值」退路。"""
    dts = dl.find_all("dt", recursive=False)
    dds = dl.find_all("dd", recursive=False)
    return list(zip(dts, dds))


def _items(block: Tag) -> list[Tag]:
    """取块里的条目：优先 li，其次 dd，最后直接子 p。"""
    for name in ("li", "dd"):
        found = block.find_all(name)
        if found:
            return found
    return block.find_all("p", recursive=False)


# --------------------------------------------------------------------------- #
# stat-card：一排数字卡片
# --------------------------------------------------------------------------- #
def _stat_card_rich(soup: BeautifulSoup, block: Tag) -> list[Tag]:
    dl = block.find("dl")
    pairs = _pairs(dl) if dl else []
    if not pairs:
        # 退路：<p>标签</p><p>值</p> 交替
        ps = block.find_all("p")
        pairs = [(ps[i], ps[i + 1]) for i in range(0, len(ps) - 1, 2)]
    out: list[Tag] = []
    for start in range(0, len(pairs), 3):
        row = _new(soup, "p")
        for dt, dd in pairs[start:start + 3]:
            card = _new(soup, "span", class_="stat-card")
            num = _new(soup, "span", class_="stat-num")
            if _eid_of(dd):
                num[EID] = _eid_of(dd)
            _clone_children(dd, num)
            label = _new(soup, "span", class_="stat-label")
            if _eid_of(dt):
                label[EID] = _eid_of(dt)
            _clone_children(dt, label)
            card.append(num)
            card.append(label)
            row.append(card)
        out.append(row)
    return out


def _stat_card_safe(soup: BeautifulSoup, block: Tag) -> list[Tag]:
    dl = block.find("dl")
    pairs = _pairs(dl) if dl else []
    if not pairs:
        ps = block.find_all("p")
        pairs = [(ps[i], ps[i + 1]) for i in range(0, len(ps) - 1, 2)]
    table = _new(soup, "table", class_="yz-table")
    tbody = _new(soup, "tbody")
    rows: list[Tag] = []
    for start in range(0, len(pairs), 3):
        tr = _new(soup, "tr")
        for dt, dd in pairs[start:start + 3]:
            td = _new(soup, "td", class_="yz-card")
            num = _new(soup, "span", class_="yz-num")
            if _eid_of(dd):
                num[EID] = _eid_of(dd)
            _clone_children(dd, num)
            label = _new(soup, "span", class_="yz-label")
            if _eid_of(dt):
                label[EID] = _eid_of(dt)
            _clone_children(dt, label)
            td.append(num)
            td.append(label)
            tr.append(td)
        rows.append(tr)
    for tr in rows:
        tbody.append(tr)
    table.append(tbody)
    return [table]


# --------------------------------------------------------------------------- #
# step-list：步骤编号列表
# --------------------------------------------------------------------------- #
def _step_list_rich(soup: BeautifulSoup, block: Tag) -> list[Tag]:
    wrap = _new(soup, "div", class_="step-list")
    for i, item in enumerate(_items(block), start=1):
        row = _new(soup, "div", class_="step-item")
        num = _new(soup, "span", class_="step-num")
        num.string = str(i)
        body = _new(soup, "span", class_="step-body")
        if _eid_of(item):
            body[EID] = _eid_of(item)
        _clone_children(item, body)
        row.append(num)
        row.append(body)
        wrap.append(row)
    return [wrap]


def _step_list_safe(soup: BeautifulSoup, block: Tag) -> list[Tag]:
    ol = _new(soup, "ol", class_="yz-steps")
    for item in _items(block):
        li = _new(soup, "li")
        if _eid_of(item):
            li[EID] = _eid_of(item)
        _clone_children(item, li)
        ol.append(li)
    return [ol]


# --------------------------------------------------------------------------- #
# compare：对照卡（别再 / 改成）
# --------------------------------------------------------------------------- #
def _compare_rich(soup: BeautifulSoup, block: Tag) -> list[Tag]:
    table = block.find("table")
    if table is None:
        # 没有 table 就不猜「哪边是别再、哪边是改成」，原样保留（否则会吞掉子块的 data-eid）
        return []
    heads: list[str] = []
    head_eids: list[str | None] = []
    body: list[list[Tag]] = []
    if table:
        head_cells = table.find_all("th")
        heads = [cell.get_text(" ", strip=True) for cell in head_cells[:2]]
        head_eids = [_eid_of(cell) for cell in head_cells[:2]]
        for tr in table.find_all("tr"):
            tds = tr.find_all("td")
            if len(tds) >= 2:
                body.append(tds[:2])
    if not heads:
        heads = ["别再", "改成"]
    cards: list[Tag] = []
    for idx in range(2):
        # 主题里 .compare-card 是 width:47% + margin-right:2%，两张并排会因
        # inline-block 之间的空白字符推到 102% 而竖排（实测 480px 下必现）。
        # 这里直接给行内宽度：47% × 2 + 1% 边距 × 2 = 96%，再留 4% 给
        # inline-block 之间那个空格（实测 16px 字号下 4~5px 也会把 48%+48% 挤到换行）。
        card = _new(soup, "div", class_="compare-card",
                    style="width:47%;margin:0 1% 10px 0;")
        head = _new(soup, "div", class_="compare-head")
        if idx < len(head_eids) and head_eids[idx]:
            head[EID] = head_eids[idx]
        head.string = heads[idx] if idx < len(heads) else ""
        bodybox = _new(soup, "div", class_="compare-body")
        rows: list[Tag] = []
        for pair in body:
            cell = pair[idx]
            p = _new(soup, "p", class_="compare-row")
            if _eid_of(cell):
                p[EID] = _eid_of(cell)
            _clone_children(cell, p)
            rows.append(p)
        card.append(head)
        for row in rows:
            bodybox.append(row)
        card.append(bodybox)
        cards.append(card)
    return cards


def _compare_safe(soup: BeautifulSoup, block: Tag) -> list[Tag]:
    table = block.find("table")
    if table is None:
        return []            # 没有 table 就原样保留块外壳，别在这里二次替换
    table["class"] = "yz-table data-table"
    return [table.extract()]


# --------------------------------------------------------------------------- #
# toc：本篇导航
# --------------------------------------------------------------------------- #
def _toc_title(block: Tag) -> tuple[str, str | None]:
    """取导航标题（并把它从块里摘掉）。返回 (文字, 原标题的 data-eid)。"""
    head = block.find(["h2", "h3", "h4", "p"])
    if head is not None and ("导" in head.get_text() or "目录" in head.get_text()):
        text = head.get_text(" ", strip=True)
        eid = _eid_of(head)
        head.decompose()
        return text, eid
    return "本篇导航", None


def _toc_rich(soup: BeautifulSoup, block: Tag) -> list[Tag]:
    title, title_eid = _toc_title(block)
    wrap = _new(soup, "div", class_="toc")
    head = _new(soup, "div", class_="toc-title")
    if title_eid:
        head[EID] = title_eid
    head.string = title
    wrap.append(head)
    for i, item in enumerate(_items(block), start=1):
        row = _new(soup, "div", class_="toc-item")
        if _eid_of(item):
            row[EID] = _eid_of(item)
        text = item.get_text(" ", strip=True)
        text = re.sub(r"^\s*(\d{1,2})[\.、\s]+", "", text)
        row.string = f"{i:02d}　{text}"
        wrap.append(row)
    return [wrap]


def _toc_safe(soup: BeautifulSoup, block: Tag) -> list[Tag]:
    title, title_eid = _toc_title(block)
    wrap = _new(soup, "div", class_="yz-card-p")
    head = _new(soup, "p")
    if title_eid:
        head[EID] = title_eid
    strong = _new(soup, "strong")
    strong.string = title
    head.append(strong)
    wrap.append(head)
    ol = _new(soup, "ol", class_="yz-steps")
    for item in _items(block):
        li = _new(soup, "li")
        if _eid_of(item):
            li[EID] = _eid_of(item)
        _clone_children(item, li)
        ol.append(li)
    wrap.append(ol)
    return [wrap]


# --------------------------------------------------------------------------- #
# callout / end-card / quote-box：整块提示框
# --------------------------------------------------------------------------- #
def _card_rich(cls: str) -> Callable[[BeautifulSoup, Tag], list[Tag]]:
    def render(soup: BeautifulSoup, block: Tag) -> list[Tag]:
        wrap = _new(soup, "div", class_=cls)
        for node in block.find_all(["h2", "h3", "h4", "h5", "p", "blockquote"], recursive=False) or []:
            wrap.append(node.extract())
        if not wrap.contents:
            _clone_children(block, wrap)
        return [wrap]
    return render


def _card_safe(cls: str) -> Callable[[BeautifulSoup, Tag], list[Tag]]:
    def render(soup: BeautifulSoup, block: Tag) -> list[Tag]:
        p = _new(soup, "p", class_=cls)
        for node in block.find_all(["h2", "h3", "h4", "h5", "p", "blockquote"], recursive=False) or []:
            if _eid_of(node):
                p[EID] = _eid_of(node)
                break
        _clone_children(block, p)
        return [p]
    return render


def _callout_rich(soup: BeautifulSoup, block: Tag) -> list[Tag]:
    wrap = _new(soup, "div", class_="callout")
    head = block.find(["h2", "h3", "h4", "h5"])
    if head is not None:
        title = _new(soup, "div", class_="callout-title")
        if _eid_of(head):
            title[EID] = _eid_of(head)
        _clone_children(head, title)
        wrap.append(title)
    body = _new(soup, "div", class_="callout-body")
    for node in block.find_all(["p", "blockquote"], recursive=False):
        body.append(node.extract())
    wrap.append(body)
    return [wrap]


def _callout_safe(soup: BeautifulSoup, block: Tag) -> list[Tag]:
    quote = _new(soup, "blockquote", class_="yz-quote callout")
    head = block.find(["h2", "h3", "h4", "h5"])
    if head is not None:
        p = _new(soup, "p")
        strong = _new(soup, "strong")
        if _eid_of(head):
            p[EID] = _eid_of(head)
        _clone_children(head, strong)
        p.append(strong)
        quote.append(p)
    for node in block.find_all(["p", "blockquote"], recursive=False):
        quote.append(node.extract())
    return [quote]


# --------------------------------------------------------------------------- #
# data-table：数据表（rich/safe 同形态，表格本来就抗编辑）
# --------------------------------------------------------------------------- #
def _data_table_safe(soup: BeautifulSoup, block: Tag) -> list[Tag]:
    table = block if block.name == "table" else block.find("table")
    if table is None:
        return []
    classes = set((table.get("class") or []) + ["yz-table", "data-table"])
    table["class"] = " ".join(sorted(classes))
    if block is not table:
        block.replace_with(table.extract())
    return [table]


RENDERERS: dict[str, tuple[Callable, Callable]] = {
    "stat-card": (_stat_card_rich, _stat_card_safe),
    "step-list": (_step_list_rich, _step_list_safe),
    "compare": (_compare_rich, _compare_safe),
    "toc": (_toc_rich, _toc_safe),
    "callout": (_callout_rich, _callout_safe),
    "end-card": (_card_rich("end-card"), _card_safe("yz-card-p end-card")),
    "quote-box": (_card_rich("quote-box"), _card_safe("yz-quote quote-box")),
    "data-table": (_data_table_safe, _data_table_safe),
}


def expand(soup: BeautifulSoup, fidelity: str = "rich") -> list[str]:
    """就地展开所有 data-block。返回出现过的块名（给日志用）。

    不变式：展开前后 `data-eid` 集合必须完全一致 —— 不一致直接抛错，
    因为那意味着文字块在渲染过程中被吞掉或复制了，编辑面会串号。
    """
    before = {_eid_of(tag) for tag in soup.find_all(attrs={EID: True})}
    before.discard(None)

    seen: list[str] = []
    for block in list(soup.find_all(attrs={"data-block": True})):
        name = str(block.get("data-block")).strip()
        if name not in RENDERERS:
            continue
        seen.append(name)
        rich_fn, safe_fn = RENDERERS[name]
        fn = rich_fn if fidelity == "rich" else safe_fn
        replacements = fn(soup, block) or []
        if not replacements:
            continue
        first = replacements[0]
        # data-table 那种「块本身就是 table」的情况：第一个返回节点可能就是 block 自己
        if first is not block:
            block.replace_with(first)
        anchor = first
        for extra in replacements[1:]:
            anchor.insert_after(extra)
            anchor = extra
        # 块外壳上的 data-block 使命完成（首个节点可能复用原 tag，要清掉）
        for node in replacements:
            if node.get("data-block"):
                del node["data-block"]

    after = {_eid_of(tag) for tag in soup.find_all(attrs={EID: True})}
    after.discard(None)
    lost = before - after
    if lost:
        raise RuntimeError(
            f"块组件渲染吞掉了 {len(lost)} 个可编辑块（{sorted(lost)[:8]}）。"
            f"这是 bug，不是用法问题：组件必须原样搬走子节点的 data-eid。"
        )
    return seen
