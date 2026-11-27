# 数据底座（红狐数据）· 通用规则

所有「查数据」的功能——爆款文章检索、标题数据、封面数据、违禁词库——都走红狐 API。
本文件是它们共用的规则；各功能的具体玩法看对应文档。

## 1. 接口清单

| 用途 | 接口 | 脚本 |
| :-- | :-- | :-- |
| 爆款文章（选题 / 规律分析） | `POST https://redfox.hk/story/api/gzh/search/hotArticleNew` | `scripts/fetch_gzh_trends.py` |
| 标题数据（生成 / 评分） | `POST https://redfox.hk/story/api/cozeSkill/getWxCozeSkillData` | `scripts/fetch_official_account_trends.py` |
| 爆款封面数据 | `POST https://redfox.hk/story/api/gzh/search/hotArticleNew` | `scripts/fetch_explosive_covers.py` |
| 违禁词检测 | `POST https://redfox.hk/story/api/cozeSkill/sensitiveWordSearch` | `scripts/check_sensitive_words.py` |

字段级格式见 [data-format-articles.md](data-format-articles.md) 与 [data-format-covers.md](data-format-covers.md)。

## 2. Key：默认用内置公开 Key，不用配

脚本里写死了红狐官方 skill 里公开的免费 Key（`DEFAULT_REDFOX_API_KEY`），**开箱即用**。

优先级：

1. 环境变量 `REDFOX_API_KEY`
2. Shell 配置（`~/.bashrc`、`~/.zshrc` 里的 `export`）
3. 内置公开 Key（额度共享，可能被停用或耗尽）

自己申请（额度独立、更稳）：<https://redfox.hk/settings/api-keys>，然后

```bash
export REDFOX_API_KEY=ak_xxxxxxxx          # 当前 shell
```
```powershell
$env:REDFOX_API_KEY = "ak_xxxxxxxx"        # Windows PowerShell
```

**先自检再用**：

```bash
uv run scripts/doctor.py --check-api     # 真发一次最小请求，看内置 Key 现在能不能用
```

- 返回 `ok` → 数据类功能直接可用，不用配任何东西。
- 返回 `3105 API Key已禁用` / 额度耗尽 → 内置 Key 失效了，让用户申请自己的，同上设置即可。
- 其他错误码 → 把 code 和 msg 原样报给用户，别猜。

**不要把任何 Key 写进文章、草稿或提交记录。**

## 3. Key 不可用时的降级规则（强制）

先跑 `uv run scripts/doctor.py --check-api`。红狐 ❌（Key 禁用/额度耗尽/网络不通）时：

| 功能 | 降级后 |
| :-- | :-- |
| 找选题 / 爆款检索 | 不可用 → 告知「内置 Key 报 XXXX」+ 给申请链接；若用户坚持，可用 `web_search` 但**必须标注「非红狐数据」** |
| 标题生成 / 评分 | 不可用 → 可以把「标题结构常识」当经验建议给出，但**不许假装有数据支撑**，也不给匹配指数这类需要数据的分值 |
| 封面分析 / 方案 | 不可用 → 只能做纯美学建议，不出「爆款规律」结论 |
| 违禁词检测 | 不可用 → 提醒用户发布前务必自查，绝不臆造「无违禁词」的结论 |
| 写正文 / 改写 / 排版 / 存草稿 | **照常可用** |

## 4. 时间范围

- 库内数据只覆盖**昨天到 30 天前**；今天的数据尚未入库。
- 默认查近 7 天（`startDate = 今天 - 6 天`）；用户说「近 N 天」就是 `今天 - (N-1) 天`，最大 30 天。
- 用户要「今天/今日」→ 回「今天的数据暂未更新，已展示最近可用数据」。
- 用户要超过 30 天 → 回「仅支持最近 30 天的数据，已展示最接近数据」。

## 5. 数据不足怎么办

按顺序自动扩展：近 1 天 → 近 3 天 → 近 7 天 → 近 30 天。每次扩展要说明一句：
「该关键词近 X 天数据不足 5 条，已自动扩展至近 Y 天」。

- **禁止**因为数据不足就换关键词、推荐别的词（除非用户同意）。
- 扩到 30 天仍不足 → 如实展示拿到的全部数据 + 明确说「数据不足」。
- 结果为 0 条 → 可提示做泛化词拓展，但**必须等用户回复**后再执行。

## 6. 展示要求（很容易被跳过，务必执行）

拿到数据后，**先把原始数据完整列成表格给用户看**，再谈分析结论：

```markdown
## 📊 获取到的爆款数据

| 排名 | 标题 | 公众号 | 阅读数 | 在看 | 点赞 | 链接 |
|------|------|--------|--------|------|------|------|
| 1 | [标题](链接) | 公众号名 | 19530 | 128 | 96 | 链接 |
```

> 数据来源：红狐数据 API，统计截止 [日期]

禁止只发一句「已获取 10 条数据」或只给文件路径。展示完再进入分析步骤。

## 7. 用词规范

- ❌ 爬取 / 抓取 / 扒取 → ✅ **获取 / 查询**
- ❌ 爆炸封面、爆炸数据 → ✅ **爆款封面、爆款数据**
- 引用数据时标注来源与截止日期，不要暗示是实时数据。
