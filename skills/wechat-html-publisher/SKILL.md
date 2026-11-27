---
name: wechat-html-publisher
description: 将文章撰写为高定语义化 HTML，自动编译为微信内联样式，并通过 BrowserSkill(bsk) 驱动用户本机已登录的浏览器，直接把内容存进微信公众号草稿箱（无需微信 API、公网 IP、也不下载 Chromium）。当用户要求写公众号文章、做高定排版、或把文章存到公众号草稿箱时触发。
license: MIT
compatibility: 需要 bsk CLI（BrowserSkill）+ Chrome/Edge 中的 BrowserSkill 扩展 + uv；不需要 Playwright/Chromium
---

# 微信公众号高定 HTML 排版与浏览器发布

浏览器操作全部交给 [BrowserSkill](https://github.com/Tencent/BrowserSkill)（`bsk` CLI），
复用用户本机已登录的真实浏览器，不安装、不下载任何 Chromium。

## 前置检查（首次使用）

```bash
bsk doctor        # “extension connected” 必须是 ok
```

- 装 `bsk`：`irm https://raw.githubusercontent.com/Tencent/BrowserSkill/main/install.ps1 | iex`（Windows）
  或 `curl -fsSL https://raw.githubusercontent.com/Tencent/BrowserSkill/main/install.sh | sh`（macOS/Linux）
- 装扩展：[Chrome](https://chromewebstore.google.com/detail/hhcmgoofomhgciiibhipgmgkgnoenaoi) /
  [Edge](https://microsoftedge.microsoft.com/addons/detail/browserskill/emacgiaaaiojkkpkddmmdfhmokgmnikg)，
  并保持该 profile 的浏览器窗口开着。

## 执行流程

1. **生成语义化 HTML**：按下方组件库写正文，存成 `draft.html`。
   - **禁止** `<html>`/`<head>`/`<body>`/`<style>`/`<script>` 标签。
   - **禁止**手写 `style="..."`，样式只通过 `templates/theme.css` 的 class 控制。
   - 最外层必须是 `<section class="article-wrap">...</section>`。
   - 单段 120 字以内，每段最多 1 处 `<strong class="hl">...</strong>`。
2. **预览**：`--preview` 生成内联样式的本地 HTML，先确认排版。
3. **发布**：脚本调 `bsk` 打开图文页、填标题作者、把内联 HTML 注入编辑器、点保存草稿。

## 可用组件库（对应 `templates/theme.css`）

| 用途 | 写法 |
| --- | --- |
| 导语卡片 | `<section class="lead-card"><p>核心导语（50 字内）</p></section>` |
| 一级小节 | `<section class="sec-h2"><span class="sec-num">01</span><span class="sec-text">标题</span></section>` |
| 二级小节 | `<h3 class="sec-h3">子标题</h3>` |
| 正文段落 | `<p class="body-p">正文，重点词用 <strong class="hl">加粗高亮</strong>。</p>` |
| 金句引用 | `<section class="quote-box"><p>金句</p></section>` |
| 提示框 | `<section class="callout"><p class="callout-title">避坑提示</p><p class="callout-body">内容</p></section>` |
| 要点列表 | `<ul class="custom-list"><li><strong class="hl">关键词：</strong>说明</li></ul>` |
| 图片容器 | `<section class="img-box"><img src="https://外链" /><p class="img-caption">图注</p></section>` |
| 分割线 | `<section class="divider"></section>` |

## 命令行

脚本用 PEP 723 内联依赖，`uv run` 直接执行，无需建虚拟环境。

```bash
# 1) 只生成预览，不碰浏览器
uv run scripts/publish.py --html draft.html --preview preview.html

# 2) 检查 bsk 与浏览器连接
uv run scripts/publish.py --html draft.html --check

# 3) 不接触浏览器，打印将要执行的 bsk 命令与分块情况
uv run scripts/publish.py --html draft.html --dry-run

# 4) 发布到草稿箱
uv run scripts/publish.py --html draft.html --title "标题" --author "作者"
```

参数：`--no-save`（只粘贴不点保存）、`--keep-open`（结束后保留 Agent Window）、
`--login-timeout`（等扫码秒数，默认 180）、`--chunk-chars`（分块字符数，默认 6000）。

## 实现要点

- **内联样式**：`premailer(remove_classes=True)` 把 class 消解进 `style` 属性——微信编辑器会剥掉
  `<style>` 和 class，只有内联样式能活下来。
- **注入方式**：在编辑器页面合成一次 `paste` 事件（带 `DataTransfer` 的 `text/html`），走编辑器
  自己的粘贴处理，样式与图片转存行为跟手工粘贴一致；失败则回退 `execCommand('insertHTML')`，
  再回退 `insertAdjacentHTML`，并报告实际生效的策略。
- **长文不卡命令行**：HTML 分块写进页面全局数组再拼接，单条表达式自适应缩块（上限 20000 字符，
  Windows 硬限 32767）。`--dry-run` 可直接查这个数。
- **写没写进去要验证**：注入后对比编辑器文本长度，不足源文 60% 就**拒绝保存**并打印诊断，
  不做“看起来成功了”的谎报。

## 常见问题

| 现象 | 处理 |
| --- | --- |
| `没有已连接的浏览器` | 扩展未装/未连接；`bsk doctor` 看 `extension connected`，并保持浏览器窗口开着 |
| 扫码超时 | 提高 `--login-timeout`；确认 `bsk request-help` 的浮层已弹出 |
| 正文长度远小于源文 | 微信编辑器结构变了，先用 `--no-save` 手工确认，再调整 `EDITOR_SELECTORS` |
| 图片没转存 | 外链图片需可公网访问；微信转存有延迟，保存后到草稿箱核对 |
