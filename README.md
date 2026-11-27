# 1. my-skills

给 AI Agent 用的技能包（[Agent Skills](https://agentskills.io) 格式）。每个 skill 独立一个目录，
装一个算一个，不需要拉整个仓库。

| Skill | 作用 | 运行依赖 |
| :-- | :-- | :-- |
| [`youzi-donkey`](skills/youzi-donkey/SKILL.md) 🫏 | **柚子的驴**：全能公众号助手——找选题/看爆款、起标题与标题打分、写正文、把任意文案改写成爆款风、违禁词合规自查、爆款封面方案、高定 HTML 排版（5 套主题，配图本地直接传、不用图床），最后一键存进**公众号草稿箱** | `uv`、`bsk`、浏览器扩展（数据类功能内置公开 Key，失效才需自备 `REDFOX_API_KEY`） |

## 1.1 让 Agent 自己装

把下面这句发给你的 AI 助手（WorkBuddy / Claude Code / Cursor / Codex / Pi 都行）：

```text
按 https://raw.githubusercontent.com/a39908646/my-skills/main/AGENT_INSTALL.md
把 youzi-donkey（柚子的驴）装好
```

它会自己判断该装进哪个 skills 目录、下载文件、检查/安装依赖、跑验收，最后告诉你还缺什么
（通常只剩"你去浏览器装个扩展"这一步，因为商店点击只能人来点）。

`AGENT_INSTALL.md` 就是写给它读的规格：[AGENT_INSTALL.md](AGENT_INSTALL.md)。

## 1.2 为什么要装 `bsk`

不需要 Chromium / Playwright。`bsk`（[BrowserSkill](https://github.com/Tencent/BrowserSkill)）
把你**已经登录的** Chrome/Edge 接给 Agent 用，Agent 在你本机的独立窗口里操作，
扫码这类事情会停下来交还给你。

## 1.3 手动安装（不推荐，Agent 装不了时才用）

```bash
curl -sL https://github.com/a39908646/my-skills/archive/refs/heads/main.tar.gz \
  | tar xz -C ~/.workbuddy/skills --strip-components=2 my-skills-main/skills/youzi-donkey
```

把 `.workbuddy` 换成你的工具（`.claude` / `.cursor` / `.agents` / `.pi/agent`）。
也可以 `Code → Download ZIP` 解压后把 `skills/youzi-donkey` 整个文件夹拷进去。

## 1.4 柚子的驴能干什么

一句话：从「我有个想法」到「草稿躺在公众号后台」。

| 想干的事 | 依赖 |
| :-- | :-- |
| 找选题 / 查同赛道爆款文章 | 内置公开 Key |
| 起 10 个爆款标题 / 给现有标题打 100 分 | 内置公开 Key |
| 从零写一篇约 1500 字的正文 | 内置公开 Key（可选） |
| 把已有文案改写成公众号风格 | 无 |
| 发布前查违禁词 / 敏感词，出替换建议 | 内置公开 Key |
| 分析同赛道爆款封面 → 3 套方案 + 生图提示词 | 内置公开 Key |
| 高定 HTML 排版（5 套主题：雅致/留白/杂志/科技/温暖） | `uv` |
| 正文配图 / 封面图直接放本地文件，发布时自动上传 | `uv` + `bsk` |
| 图片规格硬约束（png/jpg、≤1MB、封面 900×383），不合规本地转换，不重新生图 | `uv` |
| 存进公众号草稿箱 | `uv` + `bsk` + 浏览器扩展 |

数据类功能**开箱即用**：脚本内置了红狐公开的免费 Key（额度共享）。它被停用／额度耗尽时，
用 `uv run scripts/doctor.py --check-api` 能立刻看出来，再自己申请一个覆盖即可；
排版、改写、存草稿从来不看这个 Key。体检：`uv run scripts/doctor.py`。

## 1.5 新增 skill

```text
skills/<name>/SKILL.md   # frontmatter: name（= 目录名）+ description（何时用）
```

`cp -r _template skills/<name>` 起步。`description` 是 Agent 唯一的选用依据，
要写清「做什么」+「什么时候用」。运行时产物（登录态、缓存）不要写进 skill 目录。

## 1.6 License

[MIT](LICENSE)
