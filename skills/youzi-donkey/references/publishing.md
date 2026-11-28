# 存进公众号草稿箱

用 [BrowserSkill](https://github.com/Tencent/BrowserSkill)（`bsk` CLI）驱动**你本机已登录的浏览器**，
把内联好的 HTML 注入公众号图文编辑器并保存草稿。不需要微信 API、不需要公网 IP、不下载 Chromium。

本文所有结构与阈值都是 **2026-11-28 在真实编辑器上实测**的结果，不是推测。
编辑器改版后就地重测（见第七节），别靠猜。

## 一、前置：装 bsk → 配对扩展 → 才谈调用

**这三步没走完，后面每个动作都会被 `permission_denied` 挡回来**——
旧版脚本只查了一句 `browsers connected`，而扩展「装了但没配对」时它照样显示已连接，
于是表现成「装完就开始疯狂调用、权限不全」。现在 `--check` 会把整条链逐项查出来。

```bash
# 1) 装 bsk（带 daemon）
irw https://raw.githubusercontent.com/Tencent/BrowserSkill/main/install.ps1 | iex   # Windows PowerShell
#   macOS/Linux: curl -fsSL https://raw.githubusercontent.com/Tencent/BrowserSkill/main/install.sh | sh

# 2) 装扩展并配对（配对是人工点确认的一步，不能跳）
#    Chrome: https://chromewebstore.google.com/detail/hhcmgoofomhgciiibhipgmgkgnoenaoi
#    Edge:   https://microsoftedge.microsoft.com/addons/detail/browserskill/emacgiaaaiojkkpkddmmdfhmokgmnikg
bsk daemon pair              # 给出配对链接；在要用的浏览器里打开它，扩展弹窗点确认

# 3) 验收：五项全 ✅ 且「已激活的配对设备」≥ 1
uv run scripts/publish.py --check
```

`--check` 的实际输出（2026-11-28 本机）：

```
  ✅ daemon running — pid 3728 at ws://127.0.0.1:52800
  ✅ extension connected — 1 browser(s) connected
  ✅ local connection verification — local pairing verification is available
  ✅ browser protocol compatible — all 1 online browser(s) are compatible with the daemon
  ✅ feature availability — daemon and connected browsers support the catalogued features
  ✅ 已激活的配对设备：1 个
bsk 与浏览器连接正常，且已配对。
```

它查的是 `bsk doctor` 的这五项 + `bsk daemon devices` 里有没有 `status=active` 的本地设备。
任何一项不过就停在该项并给出对应修法，**不会带着半套权限继续往后跑**。

### 浏览器那边的「自动化授权」

`bsk session start` 会把扩展当前的授权策略一并返回，脚本会打到屏幕上：

- `borrow_confirmation: always` —— 借用**你自己打开的标签页**需要你每次确认。
  本脚本用自己的 Agent Window，不受影响；只有复用户已开标签页时才会弹确认框。
- `request_help: enabled` —— 扫码登录那一步能把窗口交给你。**这一项被关掉时脚本会警告**：
  它没法叫你，只会干等到超时。去扩展设置里打开。

### 一个反直觉但实测成立的细节

刚 `bsk session start` 出来的 Agent Window 是空白的（`about:`），这时 `bsk sync` 会失败：
`frame_unobservable: 0 (about:)`。而空白页上的**第一次** `open <url>` 不需要 observation。
脚本按这个顺序处理：先不带 observation `open`；报 observation 相关错误（已有页面）才换成
带新鲜 observation 的 `act()`。自己写 bsk 命令踩到这步时，别以为是权限问题。

## 二、命令

```bash
# 0) 体检（含 bsk 状态）
uv run scripts/doctor.py

# 1) 只编译预览，不碰浏览器
uv run scripts/publish.py --html draft.html --theme tech --preview preview.html

# 2) 只检查 bsk 与浏览器连接
uv run scripts/publish.py --check

# 3) 干跑：打印将要执行的 bsk 命令与分块情况
uv run scripts/publish.py --html draft.html --dry-run

# 4) 注入正文，停在编辑页（默认，不保存）
uv run scripts/publish.py --html draft.html --theme warm --title "标题" --author "作者"

# 5) 确认样式没问题后，才存成草稿
uv run scripts/publish.py --html draft.html --theme warm --title "标题" --author "作者" --save --yes

# 6) 更新同一篇草稿（不新建）：知道 appmsgid 就直接覆盖
uv run scripts/publish.py --html draft.html --theme warm --title "标题"   --draft-id 100000027 --save --yes

# 7) 不知道 appmsgid：按标题在草稿箱里找，找到就更新
uv run scripts/publish.py --html draft.html --theme warm --title "标题"   --update --save --yes
```

| 参数 | 作用 |
| :-- | :-- |
| `--theme` | 主题名（`default`/`minimal`/`magazine`/`tech`/`warm`） |
| `--css` | 指定自定义 CSS，优先级高于 `--theme` |
| `--list-themes` | 列出可用主题 |
| `--save` | **真的存成草稿**。不加就只注入、停在编辑页 |
| `--yes` | 配合 `--save` 跳过交互确认（给脚本/自动化用） |
| `--no-save` | 已废弃（默认就不保存），留着只为兼容旧命令 |
| `--keep-open` | 结束后不关 Agent Window |
| `--login-timeout` | 等扫码秒数，默认 180 |
| `--insert-timeout` | 正文注入/读回超时，默认 120 |
| `--chunk-chars` | 分块字符数，默认 6000 |
| `--images` | `auto`（默认，本地图自动上传）/ `upload`（必须全本地）/ `remote`（必须全公网外链） |
| `--image-base` | 本地图片的相对路径基准目录，默认 HTML 所在目录 |
| `--upload-timeout` | 单张图片等上传完成的秒数，默认 90 |
| `--allow-unsafe-images` | 放行 gif/bmp 并把上限放到 10MB；webp/svg 仍然一律拒 |
| `--fidelity` | `rich`（默认，花活卡片）/ `safe`（table/ol/blockquote，公众号里手改也不塌） |
| `--draft-id` | 要更新的草稿 appmsgid：`isNew=0` 覆盖同一篇，不再新建 |
| `--update` | 不给 `--draft-id` 时，按 `--title` 在草稿箱里找同名草稿并更新 |
| `--probe-editor` | 校准用：打开新建图文页，打印实测到的选择器/句柄/图片入口 |
| `--image-strategy` | 已废弃（上传只有一条路），保留仅为兼容旧命令 |

脚本流程：开会话 → 等登录 → 打开新建图文页 → 填标题/作者 → 上传本地图 → 注入正文 →
**读回校验** → （仅 `--save`）点「保存为草稿」→ 关窗口。需要扫码时会停下来把窗口交给你。

## 二·五、更新同一篇草稿，而不是每次新建

原来入口 URL 写死 `isNew=1`，所以「改一版导一次」会在草稿箱里堆一篇新的。
现在实测通了更新入口（2026-11-29，账号「爱笑不乐」）：

| 环节 | 实测读数 |
| :-- | :-- |
| 草稿箱列表 | `…/cgi-bin/appmsg?begin=0&count=10&type=77&action=list_card&token=…`，卡片祖先 `div` 带 `data-appid` |
| 更新入口 | `t=media/appmsg_edit_v2&action=edit&isNew=0&type=77&appmsgid=<id>&token=…&lang=zh_CN` |
| 打开结果 | 标题、正文都是那一篇，`#ueditor_0 .ProseMirror` 正常加载 |
| 推第 1 次（没命中） | 按新建处理：草稿箱 1 → 2 篇 |
| 推第 2 次（命中） | `appmsgid=100000027` 不变，草稿箱仍是 2 篇 |
| 重开验收 | 正文是新版本，旧文字不在，9 个带样式节点仍在 |

`--update` 的匹配方式是**按标题在草稿箱列表里找**（列表卡片 innerText 包含标题即命中）。
所以标题要稳定；改标题就等于改成了另一篇。

> 想在浏览器里改字又不想样式崩，用 [local-editing.md](local-editing.md) 的本地编辑面，
> 那里保存后会自动走这里的幂等推送。

## 三、正文是怎么进去的（这是关键）

公众号编辑器就是 **ProseMirror**，而且：

| 事实 | 实测值 |
| :-- | :-- |
| `.ProseMirror` 全页命中 | **2 个**（标题在前，正文在后） |
| 正文选择器 | `#ueditor_0 .ProseMirror`（唯一） |
| 标题选择器 | `.title-editor__input .ProseMirror`（唯一） |
| `#ueditor_0` | **假 iframe**（`div.mock-iframe` 套 `div.mock-iframe-body` 模拟的，不是真 `<iframe>`） |
| 正文编辑器句柄 | `window.__mpBodyChecktextView`（EditorView 实例，有 `state`/`pasteHTML`/`updateState`） |
| 标题编辑器句柄 | `window.__mpTitleEditor`（Vue 实例，有 `getContent`/`setContent`） |

所以注入用的是编辑器自己的粘贴入口：

```js
window.__mpBodyChecktextView.focus();
window.__mpBodyChecktextView.pasteHTML(inlined_html);
```

为什么这样能保住样式：这个 schema 里的 `para` 节点带 `tagName` + `attributes` 两个属性，
**块级标签的原始 `style` 是原样存进 `para.attributes.style` 的**，保存时再原样吐出来。
实测 `<section style="background:linear-gradient(...);border-radius:18px">`、`<h2 style="color:#c00">`、
`<blockquote style="border-left:...">`、`<ul style="list-style:disc">`、`<table style>` 全部逐字保留；
微信只额外包一层 `<span leaf="">`、给图加 `rich_pages wxw-img`、给表格加 `.tableWrapper`。
这些都不影响观感。

**不要**做的事：

- 不要合成 `ClipboardEvent` 去模拟粘贴——那不是可信输入，PM 内部 state 不同步，保存后必丢。
- 不要直接改 `innerHTML`——同上。
- 不要用宽选择器 `.ProseMirror` 找正文——第一个命中的是标题框，正文会整段灌进标题。
- 不要构造 `textstyle` 标记（它只认 `span[textstyle]` 这种 JSON 属性）；样式交给原始 `style` 属性。

标题用 `bsk fill` 打进去（实测会同时同步 `__mpTitleEditor`、DOM 覆盖层和隐藏的 `#title` textarea 三处）。

## 四、图片：本地文件直接引用

正文图片不要求公网可访问：

```html
<p style="text-align:center"><img src="./images/step-1.png" style="width:80%"></p>
```

- **相对路径基准**：默认取 HTML 文件所在目录；图放别处用 `--image-base` 指定。
  路径写错会直接报错并列出缺的文件，不会悄悄生成没图的稿子。
- **`data:image/...;base64` 也支持**：会先落成临时文件再上传。
- **公网 `https` 外链仍然支持**：混用时本地图走上传、外链交给微信自己转存。

上传流程（实测可用）：

1. 把图片字节 base64 分块塞进页面，在页面里 `new File(...)` 造出文件对象；
2. 写进编辑器图片菜单里的那个 file input（`#js_editor_insertimage input[type=file]`），派发 `change`；
3. 微信自己上传，正文末尾出现一张 `mmbiz.qpic.cn` 的图，同时带回
   `data-s`（宽,高）、`data-type`、`data-imgfileid`、`data-upload` 元数据；
4. 读出这些元数据，**把这张临时图从文档里删掉**；
5. 把 mmbiz URL 和元数据一起写回 `inlined_html` 的 `<img>`，再整体注入正文。

为什么不用 `bsk upload`：本机实测 `bsk upload`（input 与 drop 两种模式）都会失败——
CDP 返回 `Not allowed`（`DOM.setFileInputFiles` / 拖拽注入被拒），在普通测试页上同样复现，
不是公众号的问题。所以走页面内 File 注入这条等价路径。

两个副作用要知道：

- 上传的图会留在**该公众号的图片库**里（和手工上传一样），不是临时直链。
- 只给 `src` 不给元数据的话，图仍能显示，但比例信息丢失、长图容易压扁——所以脚本会一起写回。

### 多图与重复引用（2026-11-28 实测）

一篇三张本地图（其中一张被引用两次）的稿子，结果：

| 项 | 实测 |
|---|---|
| 上传次数 | **3 次**（按文件去重，不是按 `<img>` 个数） |
| 草稿里图节点 | **4 个**（重复引用的那个共享同一张图） |
| 图片身份 | `data-imgfileid` 依次是 `…019 / …020 / …021 / …021` |
| 位置顺序 | 与源文一致（`data-index` 递增） |
| 尺寸 | `data-ratio` 是微信自己算的真实比例（不是我们写的 `data-s`） |
| 卡片内图片 | 放在 `.compare-card` 里的图被约束到卡片宽度（196px），没撑破布局 |
| 图注 | `.img-caption` 在草稿里保留 |

**在草稿预览页验图时要注意**：未滚到视口的图，`src` 是微信的懒加载占位
（`data:image/svg+xml,...`，`class` 里多 `js_img_placeholder`）。真地址在 **`data-src`**。
同一个图被引用两次时，两个 `data-src` 只差末尾的 `#imgIndex=2` / `#imgIndex=3`，
**比较时把锚点去掉**。脚本自己的校验发生在保存前的编辑器 state 里，不受这个影响。

**格式闸门**：上传前逐张按**文件头**判断真实格式（不信扩展名），只放行 png/jpg 且 ≤1MB——
这是微信正文图接口（`media/uploadimg`）的官方口径，规则和出处见 [image-spec.md](image-spec.md)。
不合规会直接报错并给出 `scripts/optimize_image.py` 的转换命令（预览模式只警告，照常生成预览）。

## 五、写没写进去：读回校验

注入完由编辑器自己读回，报告里三个数字都来自 `__mpBodyChecktextView`，不是「我以为写进去了」：

| 指标 | 判据 |
| :-- | :-- |
| 文字 | 去空白字符数 ≥ 源文 95% |
| 图片 | 数量必须**等于**源文（计数排除 PM 自动插的 `img.ProseMirror-separator`） |
| 带样式节点 | ≥ 源文 `style="..."` 出现次数的 80%，否则标 `degraded` |

任何一项不过就抛错、**不保存**，并打印具体差值。反过来，只有三项全过才会继续走到保存。

## 六、发布后复核（必做）

存完草稿**关掉再打开那条草稿**，确认：正文完整、图片张数和源文一致、标题/作者正确、
渐变卡片/徽章/高亮都还在。

只在编辑页看着对不算通过——编辑页看到的是 DOM，能进草稿的才是编辑器 state 里真正存下的东西。
（草稿列表里点标题会打开该草稿的预览页 `mp.weixin.qq.com/s?...`，那是最接近读者视角的检查点。）

## 七、排错

| 现象 | 处理 |
| :-- | :-- |
| `没有已连接的浏览器` / `extension connected` 不是 ok | 扩展没装或浏览器窗口没开；先看 `--check` 的逐项输出 |
| `local connection verification` 不是 ok，或「已激活的配对设备：0 个」 | **没配对**：`bsk daemon pair` → 浏览器里打开配对链接 → 扩展弹窗确认 → 再 `--check` |
| `browser protocol compatible` / `feature availability` 不是 ok | 扩展与 bsk 版本不一致：`bsk update`，然后重启浏览器 |
| `session start` 后报 `frame_unobservable: 0 (about:)` | 空白页不能 sync；先对空页做一次 `open <url>`（不需要 observation）再同步 |
| `permission_denied … observation` | `bsk 0.5+` 每个动作都要新鲜 observation；用脚本，别手搓 bsk 命令 |
| 扫码超时 | 提高 `--login-timeout`；确认扩展设置里 `request_help` 是 enabled |
| 报「找不到 window.__mpBodyChecktextView」 | 编辑器改版：跑 `--probe-editor` 看现场，按实测改选择器/句柄，**别猜** |
| 报「正文没有完整落进编辑器」 | 看打印的三个数字：文字差→注入被截断；图片差→上传没换到 URL；样式差→CSS 没内联 |
| 「这些图片微信不会收」 | 格式/体积不合规（webp、>1MB）：`uv run scripts/optimize_image.py --in <图> --inplace` |
| 图片上传超时 | `--probe-editor` 看 `#js_editor_insertimage input[type=file]` 是否还在；可能改版 |
| 草稿里多出重复图 | 说明第 4 步删临时图失败，脚本会打警告；去草稿箱删掉那张 |
| 标题没写进去 | 脚本会读回标题并比对，报错说明标题选择器变了 |
| 主题报「没有主题 X」 | `--list-themes` 看可用名字 |

## 八、校准（编辑器改版时才需要）

```bash
uv run scripts/publish.py --probe-editor --keep-open
```

它打开新建图文页，把实测到的东西打成 JSON：

- 各选择器的命中数（`.ProseMirror` / `#ueditor_0 .ProseMirror` / 标题 / `#author` / `#js_submit`）
- 全局句柄类型（`__mpBodyChecktextView` / `__mpTitleEditor`）
- 图片入口 `#js_editor_insertimage input[type=file]` 的 `accept` / `multiple`

输出末尾会附 2026-11-28 的对照基准，差在哪一目了然。

自定义 bsk 路径：`BSK_BIN=/path/to/bsk`。

## 九、边界

- 只做**草稿**：不点群发、不点发布，也不碰「原创声明」「付费」「留言」这些开关。
- 默认不保存。带 `--save` 且用户明确同意后才点保存；**不要**用 `--yes` 替用户做这个决定。
- 不要用脚本批量给多篇历史文章点保存——一次一篇，用户看着。
