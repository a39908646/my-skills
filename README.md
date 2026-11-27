# my-skills

一组按 **Agent Skills** 规范写的 skill，每个 skill 都能**单独安装**，不必拉整个仓库。

## 安装单个 skill（推荐）

`skills/<skill>` 换成下表里的名字，目标是你的 skills 目录：Pi 用 `~/.pi/agent/skills`，
通用 Agent Skills 用 `~/.agents/skills`。

**Git Bash / macOS / Linux**

```bash
mkdir -p ~/.pi/agent/skills && curl -sL https://github.com/a39908646/my-skills/archive/refs/heads/main.tar.gz \
  | tar xz -C ~/.pi/agent/skills --strip-components=2 my-skills-main/skills/<skill>
```

**Windows PowerShell**（`curl` 在 PowerShell 里是 `Invoke-WebRequest` 的别名，必须写 `curl.exe`）

```powershell
curl.exe -sL https://github.com/a39908646/my-skills/archive/refs/heads/main.tar.gz |
  & "$env:SystemRoot\System32\tar.exe" xz -C "$env:USERPROFILE\.pi\agent\skills" --strip-components=2 my-skills-main/skills/<skill>
```

**只想要一次、不装进 skills 目录**：把 `-C` 指向任意目录即可，`SKILL.md` 里的相对路径照常工作。

## 安装全部 skill（Pi 包）

仓库根有 `package.json`，可作为 Pi 包整体安装，之后用 `pi update --extensions` 统一更新：

```bash
pi install git:github.com/a39908646/my-skills@main   # git 源
pi install npm:my-skills                             # 发布到 npm 后
pi list                                              # 核对
```

只想试用不改配置：`pi -e <source>`。

## Skills

| Skill | 说明 | 运行时依赖 |
| --- | --- | --- |
| [`wechat-html-publisher`](skills/wechat-html-publisher/SKILL.md) | 语义化 HTML → 微信内联样式 → 经 BrowserSkill 存入公众号草稿箱 | `bsk` + 浏览器扩展 + `uv`（无需 Chromium/Playwright） |

## 更新

- 单 skill 安装：重跑上面的安装命令覆盖即可。
- Pi 包安装：`pi update --extensions`。
- 装了之后改代码没生效：`/reload`（或重启会话）。

## 本仓库的约定

```text
my-skills/
├── package.json          # pi.skills 指向 ./skills
├── skills/<skill-name>/       # 真正被安装的只有这里
│   ├── SKILL.md          # 必需：frontmatter(name/description) + 指令
│   ├── scripts/          # 可选：可执行脚本
│   └── templates/        # 可选：静态资源
└── _template/SKILL.md    # 新建 skill 的模板（不在 s/ 下，不会被安装）
```

- `name` 与目录名一致，小写连字符 —— 其他 Agent Skills 实现会强制这条。
- `description` 是唯一的自动路由依据：必须写清**做什么**和**什么时候用**（上限 1024 字符）。
- 资源用相对 skill 目录的路径引用。
- **不要**往 skill 目录写运行时状态（登录态、缓存、生成物）：安装目录由包管理器管理，
  可能被重置或只读。状态放用户缓存目录。
- 敏感数据（cookie / token / 密钥）不提交，见 `.gitignore`。

新增 skill：

```bash
cp -r _template skills/<new-skill>
# 改 skills/<new-skill>/SKILL.md 的 name / description
```

## License

MIT
