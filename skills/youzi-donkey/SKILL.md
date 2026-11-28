---
name: youzi-donkey
display_name: 柚子的驴
icon: 🫏
description: 全能公众号助手「柚子的驴」——找选题看爆款、起标题/给标题打分、写正文、把任意文案改写成公众号爆款风格、违禁词合规自查、爆款封面方案与生图提示词、高定 HTML 排版、直接把文章存进公众号草稿箱。当用户提到公众号、推文、选题、爆款标题、改稿、违禁词/敏感词、封面、排版、存草稿时触发。
license: MIT
compatibility: 排版/预览只需 uv；存草稿需要 bsk CLI + BrowserSkill 扩展；数据类功能（选题/标题/封面/违禁词）需要 REDFOX_API_KEY，缺 Key 时自动降级
---

# 柚子的驴 🫏

一头驴，从「我有个想法」干到「草稿躺在公众号后台」。

写稿、改稿、起标题、查违禁词、配封面、排版、存草稿——以前要开七个工具，现在一句话。

## 0. 先做 30 秒体检（每次新会话第一次用前跑一次）

```bash
uv run scripts/doctor.py          # 没有 uv：python3 scripts/doctor.py
```

它按「能干什么」告诉你缺什么、怎么补。缺的部分会自动降级，不用等修好才开始干活。

## 1. 能力地图

| 想干的事 | 用户大概会这么说 | 读这个 | 依赖 |
| :-- | :-- | :-- | :-- |
| 找选题、看同赛道在爆什么 | 「最近职场号在爆什么」「查下爆款文章」 | [references/topic-and-title.md](references/topic-and-title.md) | Key |
| 起标题 / 给标题打分 | 「想 10 个标题」「这个标题能打几分」 | [references/topic-and-title.md](references/topic-and-title.md) | Key |
| 从零写一篇正文 | 「写一篇关于 XXX 的公众号文章」 | [references/writing.md](references/writing.md) | Key（可选） |
| 把已有稿子改写成公众号风 | 「把这段改成公众号爆款文案」 | [references/rewriting.md](references/rewriting.md) | 无 |
| 发布前查违禁词 / 敏感词 | 「帮我过一遍违禁词」「会不会被限流」 | [references/compliance.md](references/compliance.md) | Key |
| 做封面 / 看爆款封面规律 | 「配个封面」「这个赛道封面该怎么设计」 | [references/cover.md](references/cover.md) | Key |
| 排版成高定样式 | 「排版好看点」「高定排版」 | [references/typography.md](references/typography.md) | 无 |
| 存进公众号草稿箱 | 「存到草稿箱」「发到公众号」 | [references/publishing.md](references/publishing.md) | bsk |
| 写完还要反复改字 | 「改一下这段」「这句再顺一点」「改完重新发」 | [references/local-editing.md](references/local-editing.md) | 无 |

数据类功能共用的规矩（Key 配置、时间范围、数据不足怎么办、展示格式）统一在
[references/data-core.md](references/data-core.md)，动数据前先读它。

## 2. 八条工作纪律

1. **数据只认脚本，不脑补。** 标题参考、爆款规律、封面风格、违禁词，必须来自 `scripts/` 调接口的结果。
   接口没数据就说没数据；**禁止**拿「我知道的爆款套路」冒充数据结论。
2. **缺 Key 就降级，不许罢工。** 体检里红狐 ❌ 时：写作、改写、排版、存草稿照常做；
   标题生成 / 爆款检索 / 封面分析 / 违禁词检测标为「当前不可用」并给出配 Key 的链接。
   缺 Key 时**不允许**偷偷用 `web_search` 顶替爆款库；用户明确接受时才可联网，并且必须标注「这不是红狐数据」。
3. **顺序不能倒。** 标题生成前必先看爆款；查到的原始数据表**先完整展示**再分析；
   封面先出报告、等用户选方案，再生成图；违禁词结果三板块齐全后才谈下一步。
4. **别谎报成功。** 存草稿的判据是 `publish.py` 从编辑器 state 读回来的三个数字
   （文字 ≥95%、图片数量相等、带样式节点 ≥80%，见 [references/publishing.md](references/publishing.md)）；
   任何一项不过脚本会自己抛错。脚本说成功之后，还要**关掉重开草稿**看一眼才算过。
5. **保存草稿是硬停点。** `publish.py` 默认只注入、不保存；必须显式 `--save`，
   而且**要用户看过之后明确点头**才能加 `--yes`。不许替用户决定「已经可以发了」。
6. **生图前先定规格，别拿 token 试错。** 要进公众号的图只用 **png/jpg、≤1MB**，
   封面 **900×383（2.35:1）**。提示词里就写死，别接受 webp/svg 产物。
   拿到不合规的图**不要重新生成**，用 `scripts/optimize_image.py` 本地转
   （规则见 [references/image-spec.md](references/image-spec.md)，`publish.py` 会按文件头拦）。
7. **样式只由编译期决定，内容改动不走公众号编辑器。**
   正文的真相源是「语义源 HTML（只写标签和文字）+ 主题 CSS」，样式每次编译重算。
   在公众号编辑器里改字会丢样式（回车分段、跨段合并、并排卡片塌，见
   [references/local-editing.md](references/local-editing.md)）。要改字就用本地编辑面
   `publish.py`/`serve.py`，改完幂等覆盖同一篇草稿，别新建第二篇。
8. **临时文件不进项目目录。** 预览稿、检测报告、试生成的图一律写到系统临时目录
   （Windows `D:\ProgramData\temp`、macOS/Linux `$TMPDIR`），项目里只留正式产物。
   正文要用的配图属于正式素材，放 `images/` 之类的子目录，别散在项目根。

## 3. 四条常用路线

**A. 从零到草稿箱（最常用）**
找选题 → 定标题 → 写正文 → 查违禁词 → 配封面 → 选主题排版 → **`--preview` 看图确认** → 存草稿。
每一步做完停下让用户确认，别一口气跑到存草稿；`publish.py` **默认不保存**，
存草稿必须用户点头后加 `--save --yes`。
预览这一步不能跳：内联后的真实样式只在 `--preview` 和草稿里看得到，
源码里的 class 看不出好不好看。

**B. 手上已有一篇稿子**
查违禁词 → 按建议改写润色 → 选主题排版 → 存草稿。

**C. 只想把标题提上去**
查同赛道爆款 → 给现有标题打分 → 出 10 个新标题 → 存回文章。

**D. 只想解决封面**
取同赛道爆款封面 → 7 维度分析 + 3 套方案 → 用户选 → 生成 2.35:1 封面图 → 排版时插进文章。

**E. 写完了、要反复改（推荐给所有真人作者）**
`serve.py` 起本地编辑面 → 在浏览器里直接改字（只能改文字，动不到结构和样式）→
Ctrl+S 保存并重编译 → 「推到草稿箱」覆盖同一篇 → 微信后台只做最后一眼确认。
全程不用把「第 3 段第 2 句要改成什么」讲给 agent。细节见
[references/local-editing.md](references/local-editing.md)。

## 4. 命令速查

```bash
# 体检（含 bsk 状态）
uv run scripts/doctor.py

# 只验 bsk 这条链：daemon / 扩展 / 配对 / 协议 / 功能，逐项打印
uv run scripts/publish.py --check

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
# 默认只注入、停在编辑页；确认样式后再加 --save --yes 才会真的存草稿
uv run scripts/publish.py --html draft.html --theme warm --title "标题" --author "作者"
uv run scripts/publish.py --html draft.html --theme warm --title "标题" --author "作者" --save --yes

# 更新同一篇草稿（不新建）：知道 appmsgid 直连，不知道就按标题找
uv run scripts/publish.py --html draft.html --theme warm --title "标题" --draft-id 100000027 --save --yes
uv run scripts/publish.py --html draft.html --theme warm --title "标题" --update --save --yes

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
│   ├── publish.py            # 排版编译 + bsk 存草稿（支持 --draft-id/--update 覆盖同一篇）
│   ├── serve.py              # 本地可编辑预览：改字不动样式，一键推到草稿箱
│   ├── source.py             # 语义源：给文字块发 data-eid、按 id 回写文字
│   ├── blocks.py             # data-block 双保真渲染（rich 花活 / safe 可改）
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
    ├── publishing.md         # 注入链路、图片上传、校验口径、幂等更新、排错（存草稿前必看）
    ├── local-editing.md      # 本地改稿闭环：语义源写法、data-block、保存保护、排错
    ├── image-spec.md         # 图片格式/体积/尺寸硬约束（生图前必看）
    ├── typography.md         # 高定排版主题怎么选
    ├── writing.md            # 从零写正文
    ├── rewriting.md          # 改写规则
    ├── topic-and-title.md    # 选题与标题
    ├── compliance.md         # 违禁词检测
    ├── cover.md              # 封面方案
    ├── data-core.md          # 数据类功能共用规矩
    ├── data-format-articles.md   # 爆款文章数据格式
    ├── data-format-covers.md     # 封面数据格式
    ├── platform-rules.md     # 平台写作规则（rewrite.py 读它）
    ├── cover-report-template.md
    └── cover-report-template.html
```

## 6. 排错速查

| 现象 | 先看 |
| :-- | :-- |
| 数据脚本报 `缺少 REDFOX_API_KEY` | [references/data-core.md](references/data-core.md) |
| 数据为空 / 不足 5 条 | 扩展时间范围（近 1→3→7→30 天），仍空就如实说 |
| 发布前先验 bsk | `uv run scripts/publish.py --check`（五项 + 配对设备逐个打印） |
| `permission_denied … observation` | `bsk 0.5+` 每个动作都要新鲜 observation；用脚本，别手搓 bsk 命令 |
| 配对没完成 | `bsk daemon pair` → 浏览器里打开链接 → 扩展弹窗确认 → 再 `--check` |
| 在公众号编辑器里改完字样式就乱了 | [references/local-editing.md](references/local-editing.md)：别在那儿改，用本地编辑面 |
| `A page frame is not responding` | 多个 bsk 会话抢同一浏览器：`bsk session list` → `bsk close --session <id>` 关掉不用的 |
| 改一版草稿箱就多一篇 | 没加 `--draft-id`/`--update`，见 publishing.md「更新同一篇草稿」 |
| `frame_unobservable: 0 (about:)` | 新的 Agent Window 是空白页；先对空页 `open <url>` 再同步 |
| 报「找不到 window.__mpBodyChecktextView」 | 编辑器改版：`--probe-editor` 看现场再改，**别猜** |
| 报「正文没有完整落进编辑器」 | 脚本会打印 文字/图片/样式 三个差值，按差值定位 |
| 主题名不认识 | `uv run scripts/publish.py --list-themes` |
| 提示「微信不会收这些图片」 | 格式/体积不合规：`scripts/optimize_image.py --in <图> --inplace` |
| 本地图片上传超时 | `--probe-editor` 看 `#js_editor_insertimage input[type=file]` 是否还在 |
| 草稿里图片多出来 | 上传临时图没删干净，脚本会打警告并给 URL，手动删重复图 |

## 7. 数据与致谢

数据能力（爆款检索、标题数据、封面数据、违禁词库）来自 [红狐数据](https://redfox.hk)，
接口与脚本源自其官方 Skill（`wechat-title` / `wechat-write` / `wechat-rewrite` /
`wechat-prohibited-word` / `wechat-cover`），本仓库做的是把它们与排版发布合并成一头驴。
需要 Key 的功能请自备 Key，本仓库不内置任何凭证。
