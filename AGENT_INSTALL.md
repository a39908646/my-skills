# 安装指南（给 AI Agent 读）

你在读这份文件，说明用户让你安装本仓库的 skill。**按下面顺序执行，不要跳步，每步都有验证。**
把你最终装到哪个目录、装了什么、还缺什么，用一两句话汇报给用户。

被安装的对象：`youzi-donkey`（「柚子的驴」全能公众号助手：选题/标题/正文/改写/违禁词/封面/排版/存草稿）。
仓库：`https://github.com/a39908646/my-skills`，主分支 `main`。

---

## 第 0 步：确定装到哪个 skills 目录

Agent Skills 的约定是「一个目录一个 skill，目录里有 `SKILL.md`」。不同工具读不同目录：

| 你运行在 | 目标目录 |
| :-- | :-- |
| WorkBuddy | `~/.workbuddy/skills/` |
| Claude Code | `~/.claude/skills/` |
| Cursor | `~/.cursor/skills/` |
| Codex / 其他通用 Agent Skills 工具 | `~/.agents/skills/` |
| Pi | `~/.pi/agent/skills/` |

规则：

- **你知道自己是谁，就装进对应那一行**，不要再问用户。
- 只有在你确实判断不出自己属于哪个工具时，才问用户一次（附上这张表），不要猜。
- 如果用户明确说了目标工具（比如「装到 WorkBuddy」），以用户说的为准。
- 目录不存在就创建。

先看一眼现状（POSIX shell，Windows 的 Git Bash 同样适用）：

```bash
ls -d ~/.workbuddy/skills ~/.claude/skills ~/.cursor/skills ~/.agents/skills ~/.pi/agent/skills 2>/dev/null
```

Windows PowerShell：

```powershell
"$env:USERPROFILE\.workbuddy\skills","$env:USERPROFILE\.claude\skills","$env:USERPROFILE\.agents\skills","$env:USERPROFILE\.pi\agent\skills" | ForEach-Object { if (Test-Path $_) { "EXISTS $_" } }
```

> 注意：目录存在 ≠ 那个客户端已安装。前者只是配置文件残留。以你自己是谁为准。

---

## 第 1 步：检查是否已装过

目标路径：`<目标目录>/youzi-donkey/`

```bash
test -f "<目标目录>/youzi-donkey/SKILL.md" && echo "ALREADY INSTALLED" || echo "NOT INSTALLED"
```

- 已存在 → **先问用户**是覆盖还是保留。不要静默覆盖用户可能改过的版本。
- 不存在 → 继续第 2 步。

---

## 第 2 步：下载并解压（不需要 git）

### POSIX（macOS / Linux / Git Bash）

```bash
mkdir -p "<目标目录>" && curl -sL https://github.com/a39908646/my-skills/archive/refs/heads/main.tar.gz \
  | tar xz -C "<目标目录>" --strip-components=2 my-skills-main/skills/youzi-donkey
```

### Windows PowerShell

```powershell
curl.exe -sL https://github.com/a39908646/my-skills/archive/refs/heads/main.tar.gz |
  & "$env:SystemRoot\System32\tar.exe" xz -C "<目标目录>" --strip-components=2 my-skills-main/skills/youzi-donkey
```

> PowerShell 两个必须注意的坑，写错就报错而不是装错：
> 1. 必须写 `curl.exe`，`curl` 是 `Invoke-WebRequest` 的别名，不能那样管道。
> 2. 必须写 `tar.exe` 全路径，否则 PATH 里的 MSYS `tar` 会把 `D:\...` 改写掉。

### 验证（必做）

```bash
find "<目标目录>/youzi-donkey" -type f
```

`SKILL.md` 必须在**最外层**（不要出现 `youzi-donkey/youzi-donkey/`）。完整结构应是：

```
SKILL.md
icon.svg
scripts/    doctor.py  publish.py  optimize_image.py  fetch_gzh_trends.py
            fetch_official_account_trends.py  fetch_explosive_covers.py
            check_sensitive_words.py  rewrite.py
templates/  theme.css  theme-minimal.css  theme-magazine.css  theme-tech.css  theme-warm.css
references/ data-core.md  topic-and-title.md  writing.md  rewriting.md  compliance.md
            cover.md  typography.md  publishing.md  image-spec.md  platform-rules.md
            data-format-articles.md  data-format-covers.md
            cover-report-template.html  cover-report-template.md
```

数一下：`find "<目标目录>/youzi-donkey" -type f | wc -l` 应为 **29**；
少了 `references/` 里的文件不影响排版发布，但选题/封面/合规这几个功能会缺规程。

再确认 frontmatter 能被解析：

```bash
head -5 "<目标目录>/youzi-donkey/SKILL.md"
```

应看到 `name: youzi-donkey` 和一行非空的 `description:`。

---

## 第 3 步：运行时依赖

发布文章时需要两样东西，**都装一次即可**（红狐 Key 见 3.3，默认内置、通常不用配）：

| 依赖 | 作用 | 检查 |
| :-- | :-- | :-- |
| `uv` | 运行 `scripts/publish.py`（自动装 Python 依赖） | `uv --version` |
| `bsk` | BrowserSkill CLI，控制用户的真实浏览器（**不需要 Chromium/Playwright**） | `bsk --version` |

另外**浏览器扩展只能由人装**（应用商店点击），你无法代劳。

### 3.1 装 uv

先检查：`uv --version`。

缺了之后**先问用户**是否允许安装（这会写 PATH），得到同意再执行：

macOS / Linux：

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Windows PowerShell：

```powershell
powershell -c "irm https://astral.sh/uv/install.ps1 | iex"
```

装完让用户**重开终端**（或你在当前会话里补 PATH：`export PATH="$HOME/.local/bin:$PATH"`），再验证 `uv --version`。

### 3.2 装 bsk

先检查：`bsk --version`。缺了同样先问用户，同意后：

macOS / Linux：

```bash
curl -fsSL https://raw.githubusercontent.com/Tencent/BrowserSkill/main/install.sh | sh
```

Windows（用 PowerShell 7 的 `pwsh`，旧的 `powershell` 在本机可能缺 `Get-FileHash` 而失败）：

```powershell
pwsh -c "irm https://raw.githubusercontent.com/Tencent/BrowserSkill/main/install.ps1 | iex"
```

默认装到 `~/.local/bin`，装完同样需要重开终端或补 PATH。

### 3.3 红狐数据 Key（默认不用配）

数据类功能（选题/标题/封面/违禁词）**默认走脚本内置的公开免费 Key**，装完即可用。
你只需要做一件事：验一下它当前还能不能用。

```bash
uv run scripts/doctor.py --check-api
#    ✅ Key 实测: Key 可用（code 2000）        → 到此为止，不用找用户
#    ❌ Key 实测: Key 已禁用：API Key已禁用    → 内置 Key 失效，去第 3.4 步让用户配
```

内置 Key 失效时，**请用户自己申请**（这是他的账号，你无法代劳，也不要猜/编 Key）：

```bash
export REDFOX_API_KEY=ak_xxxxxxxx      # PowerShell: $env:REDFOX_API_KEY = "ak_xxxxxxxx"
```

申请地址 <https://redfox.hk/settings/api-keys>。**不要把 Key 写进 skill 目录、仓库或聊天记录。**

### 3.4 浏览器扩展（交给用户）

只有一个动作是 agent 做不到的，明确交给用户：

> 请在**你平时登录公众号的那个浏览器**里安装 BrowserSkill 扩展，并保持窗口开着：
> - Chrome: https://chromewebstore.google.com/detail/hhcmgoofomhgciiibhipgmgkgnoenaoi
> - Edge: https://microsoftedge.microsoft.com/addons/detail/browserskill/emacgiaaaiojkkpkddmmdfhmokgmnikg
> 装好后告诉我，我来验证。

---

## 第 4 步：验收（缺一不可）

按顺序跑，全绿才算装完：

```bash
cd "<目标目录>/youzi-donkey"

# 0) 一体体检（推荐先跑这个）
uv run scripts/doctor.py
#    预期：一行一项 ✅/❌，末尾列出“现在能做什么”
#    数据类功能 ⛔ → 多半是内置红狐 Key 失效，跑 doctor.py --check-api 确认；这不是安装失败

# 1) bsk 与浏览器连接
uv run scripts/publish.py --check
#    预期：输出“bsk 与浏览器连接正常”，exit 0
#    若报“没有已连接的浏览器”：扩展没装或浏览器没开，回到 3.4

# 2) 用一个最小样例验证 CSS 内联链路（不需要浏览器）
cat > /tmp/skill-smoke.html <<'EOF'
<section class="article-wrap"><p class="body-p">冒烟测试 <strong class="hl">高亮</strong></p></section>
EOF
uv run scripts/publish.py --html /tmp/skill-smoke.html --preview /tmp/skill-smoke-preview.html
#    预期：打印“预览文件已生成”，且文件里 style= 出现次数 > 0、class= 出现 0 次

# 3) 主题库齐全
uv run scripts/publish.py --list-themes
#    预期列出：default / minimal / magazine / tech / warm

# 4) 本地图片在预览里能显示（不上传、不联网）
mkdir -p /tmp/skill-smoke-imgs && cp <任意 png> /tmp/skill-smoke-imgs/a.png
cat > /tmp/skill-smoke-img.html <<'EOF'
<section class="article-wrap"><section class="img-box"><img src="skill-smoke-imgs/a.png" /><p class="img-caption">图注</p></section></section>
EOF
uv run scripts/publish.py --html /tmp/skill-smoke-img.html --preview /tmp/skill-smoke-img-preview.html
#    预期：打印“本地图片 1 张，以 file:// 直接引用”，预览里能看到图

# 5) 图片格式闸门（确认微信不收的东西会被拦下）
uv run scripts/optimize_image.py --check /tmp/skill-smoke-imgs/a.png
#    预期：✅ a.png: png, XXKB（拿一张 webp 去 check 应该是 ❌ 并提示只收 png/jpg）
```

以上都不需要登录态。**图片真机上传**（本地文件 → 公众号图片库）只能在用户已登录的浏览器里验证：
第一篇真实草稿存完后，让他确认草稿里图片张数与源文一致即可。

Windows 下 `/tmp` 换成 `$env:TEMP` 下的真实路径。

`--check` 会因为扩展未装而失败——这属于**正常的未完成状态**，如实汇报给用户，不要伪造通过。

---

## 第 5 步：汇报

给用户三行以内：

1. 装到了哪个目录（完整路径）。
2. 状态：`uv run scripts/doctor.py` 的结论（哪些 ✅、哪些 ⛔），`bsk doctor` 的 `extension connected` 是否 ok，
   以及 `doctor.py --check-api` 的红狐 Key 实测结论（缺 Key 不算失败，但要说清）。
3. 还缺什么、下一步要人做什么（通常是装扩展，然后跑一次 `--check`）。

---

## 边界（不要越界）

- **不要**为了装这个 skill 去改用户的 shell 配置文件、不要 `sudo`、不要装 Chromium/Playwright。
- **不要**把运行时产物（登录态、缓存、预览文件）写进 skill 目录——那里是给人安装/更新的。
- **不要**覆盖已有安装而不告知；**不要**在用户没同意时装系统级工具（`uv`、`bsk`）。
- 网络失败就如实报错并给出原始命令，不要换来源、不要凭记忆拼别的 URL。

---

## 附录：用户坚持要自己动手时

```bash
# 单一个 skill，装到当前目录下的 skills/
curl -sL https://github.com/a39908646/my-skills/archive/refs/heads/main.tar.gz \
  | tar xz -C ./skills --strip-components=2 my-skills-main/skills/youzi-donkey
```

或者：打开 https://github.com/a39908646/my-skills → `Code` → `Download ZIP` → 解压 →
把 `skills/youzi-donkey` 整个文件夹复制进目标 skills 目录。

## 卸载

```bash
rm -rf "<目标目录>/youzi-donkey"
```

依赖（`uv`/`bsk`）通常还有别的用途，除非用户明确要求，否则不要顺手删。
