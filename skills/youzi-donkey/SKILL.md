---
name: youzi-donkey
display_name: 柚子的驴
icon: 🫏
description: 全能公众号助手「柚子的驴」——找选题看爆款、起标题/给标题打分、写正文、把任意文案改写成公众号爆款风格、违禁词合规自查、爆款封面方案与生图提示词、高定 HTML 排版、直接把文章存进公众号草稿箱。当用户提到公众号、推文、选题、爆款标题、改稿、违禁词/敏感词、封面、排版、存草稿时触发。
license: MIT
compatibility: 排版/预览只需 uv；存草稿需要 bsk CLI + BrowserSkill 扩展；数据类功能（选题/标题/封面/违禁词）默认用内置公开红狐 Key，失效时可自备 REDFOX_API_KEY
---

# 柚子的驴 🫏

一头驴，从「我有个想法」干到「草稿躺在公众号后台」。

写稿、改稿、起标题、查违禁词、配封面、排版、存草稿——以前要开七个工具，现在一句话。

## 0. 先做 30 秒体检（每次新会话第一次用前跑一次）

```bash
uv run scripts/doctor.py              # 没有 uv：python3 scripts/doctor.py
uv run scripts/doctor.py --check-api  # 顺手验一下红狐 Key 现在还能不能用
```

它按「能干什么」告诉你缺什么、怎么补。缺的部分会自动降级，不用等修好才开始干活。

数据类功能**默认就能用**：脚本内置了红狐公开的免费 Key（额度共享）。只有它被停用／额度耗尽时，
才需要用户自己去 <https://redfox.hk/settings/api-keys> 申请并 `export REDFOX_API_KEY=...`。

## 1. 能力地图

| 想干的事 | 用户大概会这么说 | 读这个 | 依赖 |
| :-- | :-- | :-- | :-- |
| 找选题、看同赛道在爆什么 | 「最近职场号在爆什么」「查下爆款文章」 | [references/topic-and-title.md](references/topic-and-title.md) | 内置 Key |
| 起标题 / 给标题打分 | 「想 10 个标题」「这个标题能打几分」 | [references/topic-and-title.md](references/topic-and-title.md) | 内置 Key |
| 从零写一篇正文 | 「写一篇关于 XXX 的公众号文章」 | [references/writing.md](references/writing.md) | 内置 Key（可选） |
| 把已有稿子改写成公众号风 | 「把这段改成公众号爆款文案」 | [references/rewriting.md](references/rewriting.md) | 无 |
| 发布前查违禁词 / 敏感词 | 「帮我过一遍违禁词」「会不会被限流」 | [references/compliance.md](references/compliance.md) | 内置 Key |
| 做封面 / 看爆款封面规律 | 「配个封面」「这个赛道封面该怎么设计」 | [references/cover.md](references/cover.md) | 内置 Key |
| 排版成高定样式 | 「排版好看点」「高定排版」 | [references/typography.md](references/typography.md) | 无 |
| 存进公众号草稿箱 | 「存到草稿箱」「发到公众号」 | [references/publishing.md](references/publishing.md) | bsk |

数据类功能共用的规矩（Key 配置、时间范围、数据不足怎么办、展示格式）统一在
[references/data-core.md](references/data-core.md)，动数据前先读它。

## 2. 五条工作纪律

1. **数据只认脚本，不脑补。** 标题参考、爆款规律、封面风格、违禁词，必须来自 `scripts/` 调接口的结果。
   接口没数据就说没数据；**禁止**拿「我知道的爆款套路」冒充数据结论。
2. **数据不可用就降级，不许罢工、更不许编。** 默认走内置公开 Key；`doctor.py --check-api`
   报 `3105 / 额度耗尽 / 网络不通` 时：写作、改写、排版、存草稿照常做；
   标题生成 / 爆款检索 / 封面分析 / 违禁词检测标为「当前不可用」，把 Key 状态和申请链接给用户。
   **不允许**偷偷用 `web_search` 顶替爆款库；用户明确接受时才可联网，并且必须标注「这不是红狐数据」。
3. **顺序不能倒。** 标题生成前必先看爆款；查到的原始数据表**先完整展示**再分析；
   封面先出报告、等用户选方案，再生成图；违禁词结果三板块齐全后才谈下一步。
4. **别谎报成功。** 草稿存完要按 [references/publishing.md](references/publishing.md) 复核正文长度；
   注入不足源文 60% 就明说失败，不许说「看起来成功了」。
5. **生图前先定规格，别拿 token 试错。** 要进公众号的图只用 **png/jpg、≤1MB**，
   封面 **900×383（2.35:1）**。提示词里就写死，别接受 webp/svg 产物。
   拿到不合规的图**不要重新生成**，用 `scripts/optimize_image.py` 本地转
   （规则见 [references/image-spec.md](references/image-spec.md)，`publish.py` 会按文件头拦）。
6. **临时文件不进项目目录。** 预览稿、检测报告、试生成的图一律写到系统临时目录
   （Windows `D:\ProgramData\temp`、macOS/Linux `$TMPDIR`），项目里只留正式产物。
   正文要用的配图属于正式素材，放 `images/` 之类的子目录，别散在项目根。

## 3. 四条常用路线

**A. 从零到草稿箱（最常用）**
找选题 → 定标题 → 写正文 → 查违禁词 → 配封面 → 选主题排版 → 存草稿。
每一步做完停下让用户确认，别一口气跑到存草稿。

**B. 手上已有一篇稿子**
查违禁词 → 按建议改写润色 → 选主题排版 → 存草稿。

**C. 只想把标题提上去**
查同赛道爆款 → 给现有标题打分 → 出 10 个新标题 → 存回文章。

**D. 只想解决封面**
取同赛道爆款封面 → 7 维度分析 + 3 套方案 → 用户选 → 生成 2.35:1 封面图 → 排版时插进文章。

## 4. 命令速查

```bash
# 体检
uv run scripts/doctor.py

# 选题 / 爆款检索（近 7 天，最多 5 个关键词）
uv run scripts/fetch_gzh_trends.py --keyword "职场,跳槽" --max-items 10

# 标题生成 / 评分用的数据
uv run scripts/fetch_official_account_trends.py --keyword "职场" --days 7

# 爆款封面数据
uv run scripts/fetch_explosive_covers.py --keyword "护肤,美白"

# 违禁词检测
uv run scripts/check_sensitive_words.py --content="待检测文案"
uv run scripts/check_sensitive_words.py --url="https://mp.weixin.qq.com/s/xxx"

# 排版预览（不碰浏览器；本地图片用 file:// 直接显示）
uv run scripts/publish.py --html draft.html --theme magazine --preview preview.html
uv run scripts/publish.py --list-themes

# 存进草稿箱（正文里的本地图片会自动上传，不需要图床）
uv run scripts/publish.py --html draft.html --theme warm --title "标题" --author "作者"

# 编辑器改版、图片传不上去时校准
uv run scripts/publish.py --probe-editor --keep-open

# 图片不合规（webp / 太大）→ 本地转，不要重新生图
uv run scripts/optimize_image.py --in cover.webp --inplace
uv run scripts/optimize_image.py --check images/*.png
```

## 5. 目录结构

```
youzi-donkey/
├── SKILL.md                  # 你正在读的路由表
├── icon.svg                  # 驴图标 🫏
├── scripts/
│   ├── doctor.py             # 体检（纯标准库）
│   ├── publish.py            # 排版编译 + bsk 存草稿
│   ├── fetch_gzh_trends.py   # 爆款文章检索
│   ├── fetch_official_account_trends.py  # 标题数据
│   ├── fetch_explosive_covers.py         # 封面数据
│   ├── check_sensitive_words.py          # 违禁词
│   ├── optimize_image.py     # 图片转 png/jpg + 压到 1MB
│   └── rewrite.py            # 改写规则 prompt / 使用记录
├── templates/                # 排版主题（一份 CSS = 一套风格）
│   ├── theme.css             # 雅致（默认）
│   ├── theme-minimal.css     # 留白
│   ├── theme-magazine.css    # 杂志
│   ├── theme-tech.css        # 科技
│   └── theme-warm.css        # 温暖
└── references/               # 各模块详细玩法、数据格式、模板
    └── image-spec.md         # 图片格式/体积/尺寸硬约束（生图前必看）
```

## 6. 排错速查

| 现象 | 先看 |
| :-- | :-- |
| 数据脚本报 `3105 API Key已禁用` | 内置 Key 失效：`doctor.py --check-api` 确认，再让用户配自己的 Key（见 [references/data-core.md](references/data-core.md)） |
| 数据为空 / 不足 5 条 | 扩展时间范围（近 1→3→7→30 天），仍空就如实说 |
| `没有已连接的浏览器` | [references/publishing.md](references/publishing.md) |
| 草稿里正文变短 / 样式丢失 | 同上，先 `--no-save` 手工确认 |
| 主题名不认识 | `uv run scripts/publish.py --list-themes` |
| 提示「微信不会收这些图片」 | 格式/体积不合规：`scripts/optimize_image.py --in <图> --inplace` |
| 本地图片传不上去 | `--probe-editor` 校准打法，再按输出选 `--image-strategy input/drop/trigger` |
| 草稿里图片多出来 | 上传占位没清干净，脚本会打警告并给 URL，手动删重复图 |

## 7. 数据与致谢

数据能力（爆款检索、标题数据、封面数据、违禁词库）来自 [红狐数据](https://redfox.hk)，
接口与脚本源自其官方 Skill（`wechat-title` / `wechat-write` / `wechat-rewrite` /
`wechat-prohibited-word` / `wechat-cover`），本仓库做的是把它们与排版发布合并成一头驴。
需要 Key 的功能请自备 Key，本仓库不内置任何凭证。
