# 排版：语义化 HTML + 主题

目标：把一篇稿子变成微信编辑器里**不会掉样式**的高定排版。
做法是写「无样式」的语义化 HTML，再由 `scripts/publish.py` 把 `templates/theme-*.css` 内联进去。

## 一、五条硬规则

1. **禁止** `<html>` / `<head>` / `<body>` / `<style>` / `<script>` 标签——只给片段。
2. **禁止**手写 `style="..."`；样式只来自主题 CSS 的 class。要新样式就改 CSS，别在 HTML 里硬写。
3. 最外层必须是 `<section class="article-wrap">...</section>`。
4. 单段 ≤ 120 字；每段最多 1 处 `<strong class="hl">…</strong>`；短句为主。
5. 图片直接用**本地文件**（`./images/x.png`、`imgs/a.jpg` 都行），发布时脚本会调 bsk
   **在浏览器里本地上传**，换回 mmbiz 地址——不需要图床、不需要公网可访问。
   公网 `https` 外链仍然支持（自动交还给微信转存），但不是必需。必须配图注。
   格式与体积是**硬约束**：只收 png/jpg、≤1MB（见 [image-spec.md](image-spec.md)），
   不合规 `publish.py` 会拒绝上传并给出转换命令。

## 二、组件库（与所有主题的 class 一一对应）

| 用途 | 写法 |
| :-- | :-- |
| 导语卡片 | `<section class="lead-card"><p>核心导语（50 字内）</p></section>` |
| 一级小节 | `<section class="sec-h2"><span class="sec-num">01</span><span class="sec-text">标题</span></section>` |
| 二级小节 | `<h3 class="sec-h3">子标题</h3>` |
| 正文段落 | `<p class="body-p">正文，重点用 <strong class="hl">高亮</strong>。</p>` |
| 金句引用 | `<section class="quote-box"><p>金句</p></section>` |
| 提示框 | `<section class="callout"><p class="callout-title">避坑提示</p><p class="callout-body">内容</p></section>` |
| 要点列表 | `<ul class="custom-list"><li><strong class="hl">关键词：</strong>说明</li></ul>` |
| 图片 | `<section class="img-box"><img src="./images/step-1.png" /><p class="img-caption">图注</p></section>` |
| 分割线 | `<section class="divider"></section>` |

一张稿子的骨架通常是：导语 → 若干 `sec-h2` 小节（内含 `body-p`、`custom-list`、`callout`）→
金句 → 结尾引导。01/02/03 编号顺排，别跳号。

## 三、五个主题怎么选

```bash
uv run scripts/publish.py --list-themes          # 看有哪些
```

| 主题 | 名字 | 气质 | 适合 |
| :-- | :-- | :-- | :-- |
| 默认 | `default`（`theme.css`） | 黑白 + 琥珀黄高亮，稳 | 通用、干货、职场、观点 |
| 留白 | `minimal` | 极简、无背景块、细线与字重 | 深度长文、严肃内容、随笔 |
| 杂志 | `magazine` | 衬线标题 + 墨绿/砖红，字号大 | 人物、品牌稿、文化、深度报道 |
| 科技 | `tech` | 深色标题条 + 青蓝强调 + 等宽数字 | AI、工具、效率、评测、教程 |
| 温暖 | `warm` | 米色底、大圆角、棕橙 | 生活、情感、育儿、美食、陪伴 |

主题决定视觉，不改组件结构——同一份 HTML 换 `--theme` 就换气质，所以**先定结构再挑主题**。
想加新主题：抄一份 `theme-*.css` 改颜色/字体，保持 13 个 class 齐全（`.article-wrap`、`.lead-card`、
`.sec-h2`、`.sec-num`、`.sec-text`、`.sec-h3`、`.body-p`、`.hl`、`.quote-box`、`.callout`、
`.callout-title`、`.callout-body`、`.custom-list`(+`li`)、`.img-box`(+`img`)、`.img-caption`、`.divider`）。

## 四、预览

```bash
uv run scripts/publish.py --html draft.html --theme magazine --preview preview.html
```

`--preview` 只是生成本地 HTML（内联后的最终样式），不碰浏览器。本地图片在预览里会被换成
`file://` URI 直接显示，所以**不联网、不上传也能看到真实排版**。先看预览再发布：
重点看标题层级、留白、高亮是否滥用、图片是否裂。

图片路径基准目录 = HTML 文件所在目录；图片放在别处就加 `--image-base <目录>`。
路径写错会直接报错并列出缺的文件，不会静默生成一篇没图的稿子。

## 五、为什么必须内联

微信编辑器会剥掉 `<style>` 和 class，只有内联 `style` 能活下来。
`publish.py` 用 `premailer(remove_classes=True)` 把 CSS 消解进每个标签的 `style` 属性，
所以预览 HTML 里看不到 class 是正常的。

## 六、自检

- [ ] 外层是 `article-wrap`，没有禁止的标签、没有手写 style
- [ ] 段落 ≤120 字，每段高亮 ≤1 处，没有整段加粗
- [ ] 小节编号连续，层级不乱（`sec-h2` 下有 `sec-h3`）
- [ ] 每张图有 `img-caption`；本地图路径正确（`--preview` 能显示就说明对了）
- [ ] `--preview` 看过，主题与内容气质相符

排版完成 → [publishing.md](publishing.md) 存草稿。
