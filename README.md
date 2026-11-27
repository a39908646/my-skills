# my-skills

一组可直接用的 **Agent Skill**（AI 助手的「技能包」）。每个 skill 都是独立文件夹，装进你 AI 工具的
`skills` 目录就能用，装一个算一个，不用拉整个仓库。

目前提供：

| Skill | 它能替你做什么 | 需要先装什么 |
| :-- | :-- | :-- |
| [`wechat-html-publisher`](skills/wechat-html-publisher/SKILL.md) | 把一篇文章排成「高定」样式（导语卡片、编号小节、高亮、引用块），然后自动粘贴进**微信公众号草稿箱**保存 | 见下方「第 2 步」 |

> **什么是 Skill？** 就是一个文件夹，里面放一个 `SKILL.md`。AI 工具启动时会读到它的名字和用途，
> 遇到合适的任务就自动照着做——不用你写代码，也不用你记命令。

---

## 安装：四步走（第 1–2 步装文件，第 3 步装运行时，第 4 步验证）

不需要懂代码，照着做即可。**每一步都给了「点点鼠标」和「复制一条命令」两种方式，任选一种。**

### 第 1 步：找到你 AI 工具的 skills 目录

先看你用的是哪个工具，把下面这行的目录路径复制下来（把 `<你>` 换成你的电脑用户名）：

| 你用的工具 | skills 目录（Windows） | skills 目录（macOS / Linux） |
| :-- | :-- | :-- |
| **WorkBuddy** | `C:\Users\<你>\.workbuddy\skills` | `~/.workbuddy/skills` |
| Claude Code | `C:\Users\<你>\.claude\skills` | `~/.claude/skills` |
| Codex / 其他支持 Agent Skills 的工具 | `C:\Users\<你>\.agents\skills` | `~/.agents/skills` |
| Cursor | `C:\Users\<你>\.cursor\skills` | `~/.cursor/skills` |
| Pi | `C:\Users\<你>\.pi\agent\skills` | `~/.pi/agent/skills` |

> 不确定自己的用户名？Windows 打开「文件资源管理器」，地址栏输入 `%USERPROFILE%` 回车，
> 就是 `C:\Users\你的名字`。找不到 `.workbuddy` 这类以点开头的文件夹，是因为资源管理器默认隐藏
> ——在「查看」里勾上「隐藏的项目」。

### 第 2 步：把这个 skill 放进去

**方式 A：全程点鼠标（推荐给不熟悉命令的人）**

1. 打开 <https://github.com/a39908646/my-skills>
2. 右上角绿色 **`Code`** 按钮 → **`Download ZIP`**
3. 解压下载的压缩包，得到 `my-skills-main` 文件夹
4. 进去找到 `skills\wechat-html-publisher` **这整个文件夹**
5. 把它**复制**到第 1 步查到的那条 skills 目录里
6. 确认路径长这样：`...\skills\wechat-html-publisher\SKILL.md`（`SKILL.md` 必须在文件夹最外层，
   不要多套一层目录）

**方式 B：复制一条命令**

Windows PowerShell（Win 键 → 输入 `PowerShell` → 回车 → 粘贴 → 回车）：

```powershell
curl.exe -sL https://github.com/a39908646/my-skills/archive/refs/heads/main.tar.gz |
  & "$env:SystemRoot\System32\tar.exe" xz -C "$env:USERPROFILE\.workbuddy\skills" --strip-components=2 my-skills-main/skills/wechat-html-publisher
```

macOS / Linux 终端：

```bash
mkdir -p ~/.workbuddy/skills && curl -sL https://github.com/a39908646/my-skills/archive/refs/heads/main.tar.gz \
  | tar xz -C ~/.workbuddy/skills --strip-components=2 my-skills-main/skills/wechat-html-publisher
```

把命令里的 `.workbuddy` 换成第 1 步表格里你那款工具对应的名字即可（比如 `.claude`、`.pi\agent`）。

### 第 3 步：装这个 skill 需要的运行时（只装一次，以后不用管）

`wechat-html-publisher` 需要三样东西：**uv**（跑脚本用）、**bsk**（控制你的浏览器）、
**浏览器扩展**（把 bsk 和你已登录的浏览器连起来）。

**3.1 装 uv**

Windows PowerShell：

```powershell
powershell -c "irm https://astral.sh/uv/install.ps1 | iex"
```

macOS / Linux：

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

装完**关掉并重新打开**终端窗口，输入 `uv --version` 能看到版本号就算成功。

**3.2 装 bsk（BrowserSkill CLI）**

Windows PowerShell：

```powershell
pwsh -c "irm https://raw.githubusercontent.com/Tencent/BrowserSkill/main/install.ps1 | iex"
```

> 没装 PowerShell 7（`pwsh`）的先装它，或者直接改用上面的旧命令试一次：
> `powershell -c "irm https://raw.githubusercontent.com/Tencent/BrowserSkill/main/install.ps1 | iex"`。
> 若报`无法将“Get-FileHash”项识别为 cmdlet`，说明你的 PowerShell 5 组件缺失，装 PowerShell 7 最省事。

macOS / Linux：

```bash
curl -fsSL https://raw.githubusercontent.com/Tencent/BrowserSkill/main/install.sh | sh
```

装完重新打开终端，输入 `bsk --version` 能看到 `bsk 0.5.0` 之类即可。

**3.3 装浏览器扩展**（必须装在你**平时登录公众号**的那个浏览器里）

- Chrome：<https://chromewebstore.google.com/detail/hhcmgoofomhgciiibhipgmgkgnoenaoi>
- Edge：<https://microsoftedge.microsoft.com/addons/detail/browserskill/emacgiaaaiojkkpkddmmdfhmokgmnikg>

装好后**保持这个浏览器窗口开着**，然后验证：

```bash
bsk doctor
```

列表里 `extension connected` 显示 **ok** 就算全部就绪。如果显示 `FAIL`：确认扩展已启用、
浏览器窗口没关、并且你装扩展的是同一个浏览器用户（Chrome 的多用户 profile 是分开的）。

### 第 4 步：验证

回到你的 AI 工具，新开一个会话，说一句：

> 用 wechat-html-publisher 检查一下环境是否就绪

它应该会跑 `--check` 并告你「正常」。之后就可以正常用了。

---

## 怎么用

直接在对话里说人话就行，例如：

> 帮我写一篇公众号文章《为什么你的排版总是很丑》，按高定风格排版，然后存进公众号草稿箱。

它会：写语义化 HTML → 编译成微信认的内联样式 → 打开你已登录的浏览器 → 填标题作者 →
把正文粘贴进去 → 点「保存为草稿」。**首次需要你扫码登录，之后不用再扫。**

想先看样式再发布：

> 先只生成预览 HTML 给我看，别发布。

**建议第一次用「不自动保存」模式**：让它粘贴完停住，你在浏览器里核对封面图和图片有没有转存，
确认没问题再自己点保存。

---

## 常见问题

| 现象 | 原因 / 怎么解决 |
| :-- | :-- |
| AI 工具里完全看不到这个 skill | 目录套错层了。正确是 `skills\wechat-html-publisher\SKILL.md`，不是 `skills\wechat-html-publisher\skills\...`。改完后**重启 AI 工具或新开会话** |
| `uv: 命令未找到` | 装完 uv 后没有重开终端窗口；或需要把 `~/.local/bin` 加进 PATH |
| `bsk: 命令未找到` | 同上，装完重开终端。临时用：直接写全路径 `C:\Users\<你>\.local\bin\bsk.exe` |
| `bsk doctor` 里 extension 是 FAIL | 扩展没装 / 没启用 / 浏览器窗口关着 / 装到了另一个浏览器用户 |
| 提示「没有已连接的浏览器」 | 就是上面那条；脚本会主动拦住，不会瞎跑 |
| 扫码后没反应、超时 | 默认等 180 秒，可加 `--login-timeout 600`；确认浏览器里弹出了扫码浮层 |
| 粘贴后正文很短 | 微信编辑器结构改版了。先用不保存模式手工确认，再把现象反馈到 Issues |
| 保存后图片显示不出来 | 微信要把外链图片「转存」到自己服务器，需要外链**公网可访问**，且保存后有延迟，去草稿箱刷新看看 |

---

## 可选：Pi 用户装整仓

只有使用 [Pi](https://pi.dev) 并**想一次装下本仓库全部 skill、还要自动更新**时，才需要这一条：

```bash
pi install git:github.com/a39908646/my-skills@main
```

以后 `pi update --extensions` 一起更新。其他工具用上面的四步安装即可，不需要这条。

---

## 给想新增 skill 的人

```text
my-skills/
├── package.json            # 只有 Pi 包安装才用得到
├── skills/<skill-name>/    # 真正会被人安装的只有这里
│   ├── SKILL.md            # 必需：开头 frontmatter 写 name + description
│   ├── scripts/            # 可选：脚本
│   └── templates/          # 可选：模板、样式
└── _template/SKILL.md      # 新 skill 的骨架（不在 skills/ 下，不会被安装）
```

```bash
cp -r _template skills/<new-skill>
```

规矩只有几条：

- 文件夹名 = `SKILL.md` 里的 `name`，小写 + 短横线（`wechat-html-publisher` 这样）。
- `description` 是 AI **唯一**的选用依据：必须写清「做什么」+「什么时候用」，
  最好包含用户可能说的原话（上限 1024 字符）。
- 脚本里引用资源用**相对 skill 目录**的路径。
- **不要**把运行时产物（登录态、缓存、生成的草稿）写进 skill 目录——那是给别人安装用的，
  可能被重置或只读。放到用户缓存目录，见 `wechat-html-publisher` 的写法。
- 别提交密钥 / cookie。

## License

[MIT](LICENSE)
