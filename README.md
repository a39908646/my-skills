# my-skills

给 AI Agent 用的技能包（[Agent Skills](https://agentskills.io) 格式）。每个 skill 独立一个目录，
装一个算一个，不需要拉整个仓库。

| Skill | 作用 | 运行依赖 |
| :-- | :-- | :-- |
| [`wechat-html-publisher`](skills/wechat-html-publisher/SKILL.md) | 文章排成高定样式 → 自动粘贴进**微信公众号草稿箱**并保存 | `uv`、`bsk`、浏览器扩展 |

## 让 Agent 自己装

把下面这句发给你的 AI 助手（WorkBuddy / Claude Code / Cursor / Codex / Pi 都行）：

```text
按 https://raw.githubusercontent.com/a39908646/my-skills/main/AGENT_INSTALL.md
把 wechat-html-publisher 装好
```

它会自己判断该装进哪个 skills 目录、下载文件、检查/安装依赖、跑验收，最后告诉你还缺什么
（通常只剩"你去浏览器装个扩展"这一步，因为商店点击只能人来点）。

`AGENT_INSTALL.md` 就是写给它读的规格：[AGENT_INSTALL.md](AGENT_INSTALL.md)。

## 为什么要装 `bsk`

不需要 Chromium / Playwright。`bsk`（[BrowserSkill](https://github.com/Tencent/BrowserSkill)）
把你**已经登录的** Chrome/Edge 接给 Agent 用，Agent 在你本机的独立窗口里操作，
扫码这类事情会停下来交还给你。

## 手动安装（不推荐，Agent 装不了时才用）

```bash
curl -sL https://github.com/a39908646/my-skills/archive/refs/heads/main.tar.gz \
  | tar xz -C ~/.workbuddy/skills --strip-components=2 my-skills-main/skills/wechat-html-publisher
```

把 `.workbuddy` 换成你的工具（`.claude` / `.cursor` / `.agents` / `.pi/agent`）。
也可以 `Code → Download ZIP` 解压后把 `skills/wechat-html-publisher` 整个文件夹拷进去。

## 新增 skill

```text
skills/<name>/SKILL.md   # frontmatter: name（= 目录名）+ description（何时用）
```

`cp -r _template skills/<name>` 起步。`description` 是 Agent 唯一的选用依据，
要写清「做什么」+「什么时候用」。运行时产物（登录态、缓存）不要写进 skill 目录。

## License

[MIT](LICENSE)
