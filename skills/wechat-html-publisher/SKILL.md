---
name: wechat-html-publisher
description: 将文章撰写为高定语义化 HTML，自动编译为微信内联样式，并通过浏览器自动化直接粘贴并保存到微信公众号草稿箱（无需微信 API 和公网 IP）。当用户要求写公众号文章、进行高定排版或保存到公众号草稿箱时触发。
license: MIT
compatibility: 需要 uv 与 Chromium（playwright install chromium），运行时需图形界面扫码登录
---

# 微信公众号高定 HTML 排版与浏览器自动发布

## 执行流程

1. **生成语义化 HTML**：根据下方"可用组件库"编写正文 HTML，保存为本地文件（如 `draft.html`）。
   - **禁止**输出 `<html>`、`<head>`、`<body>`、`<style>` 或 `<script>` 标签。
   - **禁止**手写 `style="..."`，所有样式统一通过 `templates/theme.css` 预置的 `class` 控制。
   - 正文最外层必须包裹在 `<section class="article-wrap">...</section>` 中。
   - 手机端阅读优化：单段控制在 120 字以内，每段仅对 1 处核心词句使用 `<strong class="hl">...</strong>`。
2. **本地预览（可选）**：运行预览命令生成可直接在浏览器查看的内联 HTML，确认样式无误后再导入。
3. **浏览器自动导入草稿箱**：调用发布脚本启动有头浏览器。若未登录，脚本会等待用户微信扫码；登录后自动打开新建图文页、填入标题与作者、粘贴高定排版内容并保存草稿。

## 可用组件库（对应 `templates/theme.css`）

- **导语卡片**：`<section class="lead-card"><p>核心导语（50字以内）</p></section>`
- **一级小节标题**：`<section class="sec-h2"><span class="sec-num">01</span><span class="sec-text">标题文字</span></section>`
- **二级小节标题**：`<h3 class="sec-h3">子标题文字</h3>`
- **正文段落**：`<p class="body-p">正文内容，重点词用 <strong class="hl">加粗高亮</strong>。</p>`
- **金句引用块**：`<section class="quote-box"><p>金句或核心结论</p></section>`
- **重点提示框**：`<section class="callout"><p class="callout-title">避坑提示</p><p class="callout-body">具体内容</p></section>`
- **要点列表**：`<ul class="custom-list"><li><strong class="hl">关键词：</strong>说明文字</li></ul>`
- **图片容器**：`<section class="img-box"><img src="https://图片外链" /><p class="img-caption">图注说明</p></section>`
- **分割线**：`<section class="divider"></section>`

## 命令行调用

脚本使用 PEP 723 内联依赖，直接通过 `uv run` 执行，无需手动配置虚拟环境。

### 首次使用前安装 Chromium 内核（仅需执行一次）

```bash
uv run --with playwright playwright install chromium
```

### 仅生成本地预览（不启动浏览器）

```bash
uv run scripts/publish.py \
  --html draft.html \
  --preview preview.html
```

### 自动操作浏览器导入公众号草稿箱

```bash
uv run scripts/publish.py \
  --html draft.html \
  --title "文章标题" \
  --author "作者名"
```

可选参数：`--no-save`（仅粘贴到编辑器，不自动点击保存草稿，方便手动微调或选封面后再保存）。

`--profile-dir`：浏览器登录态目录。默认写入用户级缓存（Windows `%LOCALAPPDATA%\wechat-html-publisher\profile`，macOS `~/Library/Caches/...`，Linux `~/.cache/...`），**不要**指向 skill 安装目录 —— 该目录由包管理器管理，可能被重置。登录态含 session cookie，视为凭证，不要提交、不要分享。
