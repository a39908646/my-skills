# 存进公众号草稿箱

用 [BrowserSkill](https://github.com/Tencent/BrowserSkill)（`bsk` CLI）驱动**你本机已登录的浏览器**，
把内联好的 HTML 粘进公众号图文编辑器并保存草稿。不需要微信 API、不需要公网 IP、不下载 Chromium。

## 一、前置

```bash
bsk doctor          # 必须看到 extension connected 为 ok
```

- 装 `bsk`：`irm https://raw.githubusercontent.com/Tencent/BrowserSkill/main/install.ps1 | iex`（Windows）
  或 `curl -fsSL https://raw.githubusercontent.com/Tencent/BrowserSkill/main/install.sh | sh`（macOS/Linux）
- 装扩展：[Chrome](https://chromewebstore.google.com/detail/hhcmgoofomhgciiibhipgmgkgnoenaoi) /
  [Edge](https://microsoftedge.microsoft.com/addons/detail/browserskill/emacgiaaaiojkkpkddmmdfhmokgmnikg)，
  并保持该 profile 的浏览器窗口开着（扩展按 profile 生效）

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

# 4) 真正存草稿
uv run scripts/publish.py --html draft.html --theme warm --title "标题" --author "作者"
```

| 参数 | 作用 |
| :-- | :-- |
| `--theme` | 主题名（`default`/`minimal`/`magazine`/`tech`/`warm`） |
| `--css` | 指定自定义 CSS，优先级高于 `--theme` |
| `--list-themes` | 列出可用主题 |
| `--no-save` | 只粘贴不点保存（调试用） |
| `--keep-open` | 结束后不关 Agent Window |
| `--login-timeout` | 等扫码秒数，默认 180 |
| `--insert-timeout` | 正文注入超时，默认 120 |
| `--chunk-chars` | 分块字符数，默认 6000 |
| `--images` | `auto`（默认，本地图自动上传）/ `upload`（必须全本地）/ `remote`（必须全公网外链） |
| `--image-base` | 本地图片的相对路径基准目录，默认 HTML 所在目录 |
| `--image-strategy` | 上传打法：`auto` / `input` / `drop` / `trigger`，默认依次尝试 |
| `--upload-timeout` | 单张图片等上传完成的秒数，默认 90 |
| `--allow-unsafe-images` | 放行 gif/bmp 并把上限放到 10MB；webp/svg 仍然一律拒 |
| `--probe-editor` | 校准用：打开新建图文页，打印页面里的 file input / 图片按钮探测结果 |

脚本流程：打开图文页 → 填标题/作者 → 注入 HTML → 点保存草稿 → 关闭窗口。
需要扫码时它会停下来把窗口交给你，扫完继续。

## 三、图片：本地上传，不要图床

正文图片不再要求公网可访问，直接引用本地文件即可：

```html
<section class="img-box"><img src="./images/step-1.png" /><p class="img-caption">图注</p></section>
```

- **相对路径基准**：默认取 HTML 文件所在目录；图放别处用 `--image-base` 指定。
  路径写错会直接报错并列出缺的文件，不会悄悄生成没图的稿子。
- **`data:image/...;base64` 也支持**：会先落成临时文件再上传，图生成类工具的直接产物可以直接贴。
- **公网 `https` 外链仍然支持**：混用时本地图走上传、外链交给微信自己转存；
  想强制只用其中一种，用 `--images upload`（全本地）或 `--images remote`（全外链）。

发布时会逐张上传（同一路径只传一次，重复引用复用同一个 URL）：

1. 先找页面里现成的 `input[type=file]`，直接把文件塞进去（`--image-strategy input`）
2. 不行就把文件拖进正文（`drop`）
3. 再不行就点编辑器的「图片」入口，等它弹出 file input 或系统选择器（`trigger`）

上传成功后立刻从编辑器里读出新的 `mmbiz.qpic.cn` 地址，替换掉 HTML 里的本地 `src`，
然后**把上传时临时插进正文的占位图删掉**，最后才注入排版好的正文——所以草稿里不会多出重复图。

两点要心里有数：

- 上传的图会留在**该公众号的图片库**里（和手工上传一样），不是临时直链。
- 如果占位图没删掉，脚本会打 `!!! 警告` 并列出 URL，去草稿箱删掉那张重复的即可。

**格式闸门**：上传前逐张按**文件头**判断真实格式（不信扩展名），只放行 png/jpg 且 ≤1MB——
这是微信正文图接口（`media/uploadimg`）的官方口径，规则和出处见 [image-spec.md](image-spec.md)。
不合规会直接报错并给出 `scripts/optimize_image.py` 的转换命令（预览模式只警告，照常生成预览）。

微信编辑器结构变化会让上传打法失效，这时候先校准（见第七节）。

## 四、实现要点（出问题时要懂这些）

- **内联样式**：`premailer(remove_classes=True)`；微信会剥 `<style>` 和 class，只有内联能活。
- **注入方式**：在编辑器里合成一次 `paste` 事件（`DataTransfer` 带 `text/html`），走编辑器自己的粘贴逻辑，
  图片转存行为与手工粘贴一致；失败回退 `execCommand('insertHTML')`，再退 `insertAdjacentHTML`，
  并报告**实际生效的策略**。
- **长文不卡命令行**：HTML 分块写进页面全局数组再拼接，单条表达式自适应缩块（≤20000 字符，
  Windows 硬限 32767）。分块数量用 `--dry-run` 查。
- **写没写进去要验证**：注入后比对编辑器文本长度，不足源文 60% 就**拒绝保存**并打印诊断。
  遇到这种情况绝不能说「看起来成功了」。

## 五、发布后复核（必做）

草稿箱里打开那篇草稿，确认：正文完整（不是只进去一半）、**图片张数和源文一致**、
标题/作者正确、高亮与卡片样式还在。有外链图时微信转存有延迟，几分钟后再看一次。

## 六、排错

| 现象 | 处理 |
| :-- | :-- |
| `没有已连接的浏览器` | 扩展没装/没连；`bsk doctor` 看 `extension connected`，保持浏览器窗口开着 |
| 扫码超时 | 提高 `--login-timeout`；确认 `bsk request-help` 的浮层已弹出 |
| 正文长度远小于源文 | 编辑器结构变了：先 `--no-save` 手工确认，再调整 `EDITOR_SELECTORS` |
| 「这些图片微信不会收」 | 格式/体积不合规（webp、>1MB）：`uv run scripts/optimize_image.py --in <图> --inplace` |
| 本地图片上传失败 | `--probe-editor` 看页面里有没有 file input / 图片按钮，再按输出换 `--image-strategy` |
| 草稿里多出重复图 | 上传占位没删干净，脚本会打警告并列出 URL，手动删掉即可 |
| 图片数量对不上 | 脚本会打印「源文 N 张 / 编辑器 M 张」，差了就先去草稿箱看图缺哪张 |
| 主题报「没有主题 X」 | `--list-themes` 看可用名字 |
| 粘贴成功但样式全丢 | 说明没走内联：确认用的是 `publish.py` 而不是直接粘原始 HTML |

## 七、校准上传打法（编辑器改版时才需要）

```bash
uv run scripts/publish.py --probe-editor --keep-open
```

它会长开一个新建图文页，把页面里的 `input[type=file]`（含 `accept`、是否可见）和可能的
「图片」按钮列成 JSON 打出来，再点一次第一个按钮看有没有新 input 出现。

- 有 `accept` 含 `image` 的 input → `--image-strategy input`
- input 是点按钮后才冒出来的 → `trigger`
- 什么都没有但编辑器接受拖拽 → `drop`

自定义 bsk 路径：`BSK_BIN=/path/to/bsk`（例如装在非 PATH 目录、或想用不同版本时）。

## 八、边界

- 只做**草稿**：不点群发、不点发布，也不碰「原创声明」「付费」「留言」这些开关。
- 不要用脚本批量给多篇历史文章点保存——一次一篇，用户看着。
