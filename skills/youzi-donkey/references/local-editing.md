# 本地改稿：改字不动样式

> 这一篇解决的是工作流问题，不是排版问题。
> 先说结论：**写完之后不要在微信公众号编辑器里改字**。那不是排版工具，它只对「导入进去的内联样式」负责，
> 不对「你的编辑动作」负责。

## 1. 为什么在公众号编辑器里改会乱

公众号正文是 ProseMirror。我们靠 `__mpBodyChecktextView.pasteHTML()` 把内联样式的 HTML 塞进去，
它会把每个块的内联 `style` 存进节点属性里 —— 所以**注入完是好的**（实测：保存后 123 个 style 节点、
22 个 inline-block、1 个 table 都还在）。

坏的是**你开始打字之后**：

| 你的动作 | 编辑器的行为 | 结果 |
| :-- | :-- | :-- |
| 回车分段 | 新段落拿 schema 默认属性 | 那一段样式全丢 |
| 跨段删除 / 合并 | 两个节点的属性合并取其一 | 半张卡片变形 |
| 删卡片内部节点 | `inline-block` 并排失去宽度支撑 | 布局塌 |
| 粘贴带格式的内容 | 按它自己的 schema 规范化 | 标签层级被拍平 |

这是 ProseMirror 的设计，不是我们注入方式选错了。任何往 mp 编辑器塞外部 HTML 的人都会遇到。

所以正确分工是：**公众号编辑器 = 预览 + 发布终端**，**编辑发生在本地**。

## 2. 语义源：内容只写标签和文字

语义源就是一个 HTML 片段，但**不写任何样式**（不写 class、不写 style）：

```html
<h1>戒糖没用，真正稳血糖的是这 3 个开关</h1>
<p>甜食全戒了，血糖还是坐过山车？问题可能不在「甜」，而在一个字：<strong>快</strong>。</p>

<section data-block="stat-card">
  <dl><dt>空腹血糖</dt><dd>6.1</dd><dt>餐后两小时</dt><dd>7.8</dd></dl>
</section>

<h2>01　为什么戒糖常常白忙</h2>
<p>很多人第一反应是把蛋糕、奶茶、甜点全部拉黑。</p>
<ul><li>精制淀粉：白米饭、白粥、白面包</li></ul>

<section data-block="step-list">
  <ol><li>吃饭顺序：先菜，再肉，最后主食。</li><li>把白粥换成杂豆饭。</li></ol>
</section>
```

样式全部来自 `templates/theme*.css`，在编译时内联。**这样"改字"永远碰不到样式。**

第一次打开本地编辑面时，脚本会给每个文字块补一个 `data-eid="eN"` 并写回文件。
**不要手改这些 id**：编辑面靠它定位。增删段落没问题，id 不会串号。

### 支持的 `data-block`

| 值 | 语义源里怎么写 | 花活形态（rich） | 可改形态（safe） |
| :-- | :-- | :-- | :-- |
| `stat-card` | `<dl><dt>标签</dt><dd>值</dd>…</dl>` | 一排 `inline-block` 数字卡（每行 3 个） | 一行 `table`，每格一张卡 |
| `step-list` | `<ol><li>…</li></ol>` | 圆序号 + 正文 | 原生 `<ol>` 编号 |
| `compare` | `<table><tr><th>别再</th><th>改成</th></tr><tr><td>…</td><td>…</td></tr></table>` | 两张 47% 并排卡片 | 带表头的 `table` |
| `toc` | `<ol><li>…</li></ol>`（可选 `<h4>本篇导航</h4>`） | 左边框目录卡 | 卡片里的 `<ol>` |
| `callout` | `<h4>标题</h4><p>正文</p>` | 绿底提示块 | `<blockquote>` + 加粗标题 |
| `end-card` | `<p>…</p>` | 居中收尾卡 | 带卡片样式的 `<p>` |
| `quote-box` | `<p>…</p>` | 虚线边框金句框 | 同上，`<p>` |
| `data-table` | 直接写 `<table data-block="data-table">` | 数据表 | 同一个 `table` |

**两种形态的取舍**（`--fidelity`）：

- `rich`（默认）：好看，`div` + `inline-block` 并排。适合**导入后不再手改**的稿子。
- `safe`：`table` / `ol` / `blockquote` / `p`，都是编辑器原生节点。适合**你还想进公众号里改两笔**的稿子。

两份形态的 `data-eid` 集合完全一致（`scripts/blocks.py` 里有断言），所以随时可以来回切。

## 3. 命令：本地改稿 + 一键推草稿

```bash
# 起本地编辑面（默认端口 8765）
uv run scripts/serve.py --html draft.html --theme warm

# 想让它自己开浏览器
uv run scripts/serve.py --html draft.html --theme warm --open

# 直接用可改形态
uv run scripts/serve.py --html draft.html --theme warm --fidelity safe

# 已经知道要覆盖哪一篇草稿
uv run scripts/serve.py --html draft.html --draft-id 100000027
```

打开它打印的地址：

- 文章按**最终排版**渲染（和草稿里看到的一样，样式是编译期内联出来的）；
- 每个文字块可以直接编辑，但**只能改文字**——结构、卡片、样式在编译层，动不到；
- `Ctrl+S`（或右上角「保存」）：只把改过的那几个块的文字按 `data-eid` 写回语义源，然后重新编译；
- 右上角「推到草稿箱」：调 `publish.py`，**覆盖同一篇草稿**，不是新建；
- 左上角可以切主题（雅致 / warm / magazine / minimal / tech）和切排版保真度。

### 保存时的三道保护

1. **白名单清洗**：只允许 `strong/em/b/i/u/s/br/a/code/span/small/sub/sup` 等行内标签；
   `<script>`/`<style>`/`<iframe>` 直接删掉，`<div>`/`<p>` 等块级标签拆壳保文字。
2. **改动只落在那个块里**：按 `data-eid` 定位，`tag` 名不符就跳过（源稿被改过）。
3. **原文快照校验**：页面打开时记下每块原文，提交时对不上就跳过并告警，不会把文字写错到别的块。

## 4. 幂等推送：不再「改一版多一篇」

`publish.py` 原来写死 `action=edit&isNew=1`，每次导入都是一篇新草稿。现在支持更新同一篇：

```bash
# 知道 appmsgid：直接覆盖
uv run scripts/publish.py --html draft.html --theme warm --title "标题" \
  --draft-id 100000027 --save --yes

# 不知道 appmsgid：按标题在草稿箱里找
uv run scripts/publish.py --html draft.html --theme warm --title "标题" \
  --update --save --yes
```

实测（2026-11-29，账号「爱笑不乐」）：

| 步骤 | 读数 |
| :-- | :-- |
| 草稿箱列表卡片 | 祖先 `div` 上带 `data-appid="100000027"` |
| 更新入口 URL | `t=media/appmsg_edit_v2&action=edit&isNew=0&type=77&appmsgid=100000027&token=…` |
| 第 1 次推（`--update`，没找到） | 按新建处理，草稿箱 1 → 2 篇 |
| 第 2 次推（`--update`，命中） | `appmsgid=100000027` 不变，草稿箱仍是 2 篇 |
| 重开草稿验收 | 正文是新版本（`第二版`），旧文字不在，9 个带样式节点仍在 |

要删测试草稿属于破坏性操作，按纪律先列清单、删后另法复核，且要用户点头。

## 5. 排错

| 现象 | 原因 / 修法 |
| :-- | :-- |
| `A page frame is not responding: 0 (…/cgi-bin/appmsg)` | 同时开着多个 bsk 会话抢同一个浏览器。先 `bsk session list`，把不用的 `bsk close --session <id>` 关掉再推 |
| 保存提示「原文已变（浏览器快照与源稿不一致）」 | 语义源在你改的时候被别的程序改过。刷新页面重来，这一块不会写进去 |
| 保存提示「源稿里是 `<h2>`，编辑器以为是 `<p>`」 | 同上，块结构变了；刷新后重试 |
| 页面样式全丢、只剩文字 | 主题文件路径不对，或 `--theme` 写错（会直接报可用主题列表） |
| 首屏 404 / 端口占用 | `--port 8766` 换一个端口 |
| 改完没生效 | 看顶部状态：`未保存 · N 处` 说明还没按 Ctrl+S；`已保存 HH:MM:SS` 才是落盘了 |
