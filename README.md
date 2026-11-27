# my-skills

一组可直接分发的 Agent Skills，按 [Pi 包](https://pi.dev/packages) 规范打包：仓库根有 `package.json`，所有 skill 放在 `skills/` 下。

## 安装

```bash
# 从 GitHub 安装（推荐，跟着 ref 走可复现）
pi install git:github.com/a39908646/my-skills@main

# 从 npm 安装（发布后）
pi install npm:my-skills

# 本地试用，不改 settings
pi -e ./my-skills
```

安装后用 `pi list` 核对，`/skill:<name>` 可直接强制加载。更新：`pi update --extensions`。

手动装（不使用包管理器）时，把 `skills/` 下任意一个目录整个复制到你的 skills 目录即可 —— 目录里含 `SKILL.md` 就会被递归发现：

```text
~/.pi/agent/skills/<skill-name>/SKILL.md
~/.agents/skills/<skill-name>/SKILL.md
```

## 包含的 Skills

| Skill | 说明 | 运行时依赖 |
|---|---|---|
| [`wechat-html-publisher`](skills/wechat-html-publisher/SKILL.md) | 语义化 HTML → 微信内联样式 → Playwright 浏览器自动存草稿箱 | `uv`、Chromium |

## 开发

```text
my-skills/
├── package.json          # pi.skills 指向 ./skills
├── skills/<name>/        # 一个目录一个 skill，装的是这里
│   ├── SKILL.md          # 必需：frontmatter(name/description) + 指令
│   ├── scripts/          # 可选：可执行脚本
│   └── templates/        # 可选：静态资源
└── _template/SKILL.md    # 新建 skill 的模板（不在 skills/ 下，不会被安装）
```

新增 skill：

```bash
cp -r _template skills/<new-skill>
# 改 skills/<new-skill>/SKILL.md 的 name / description
```

约定：

- `name` 与目录名一致，小写连字符（其他 Agent Skills 实现会强制这条）。
- `description` 必须同时写清 **做什么** 和 **什么时候用**，它是唯一的自动路由依据（上限 1024 字符）。
- 脚本用相对 skill 目录的路径引用资源；**不要**往 skill 目录写运行时状态（登录态、缓存、生成的草稿），安装后该目录由包管理器管理，可能被重置或只读。状态放用户缓存目录。
- 敏感数据（cookie / token / 密钥）一律不提交，见 `.gitignore`。

本地验证：

```bash
pi -e .          # 以包形式临时加载本仓库
```

## License

MIT
