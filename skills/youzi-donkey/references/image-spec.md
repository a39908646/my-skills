# 图片规格：唯一硬约束（生图前必看）

微信对图片的限制**按上传路径不同而不同**，三份官方/客服材料给的是三套数字。
本文件把它们列清楚，然后给出我们要遵守的**交集**——按交集来，任何路径都不会被卡，
也不会白烧生图 token。

## 一、官方口径（原文）

| 路径 | 格式 | 体积 | 出处 |
| :-- | :-- | :-- | :-- |
| **编辑器上传**（人工在后台传正文图/封面） | `bmp` `png` `jpeg` `jpg` `gif` | 封面 ≤5M；正文 ≤5M | 腾讯客服 [图文消息编辑方法](https://kf.qq.com/faq/161220AVNfeI161220AVvAr6.html)：<br>「封面和正文图片，支持上传bmp、png、jpeg、jpg、gif格式」「封面图片大小在5M以内，正文图片大小不能超过5M」 |
| **素材库 / 永久素材**（含封面候选图） | `bmp` `png` `jpeg` `jpg` `gif` | 图片 10M；缩略图 64KB 且仅 JPG | 开放文档 [上传永久素材](https://developers.weixin.qq.com/doc/subscription/api/material/permanent/api_addmaterial.html)：<br>「图片（image）: 10M，支持bmp/png/jpeg/jpg/gif格式」「缩略图（thumb）：64KB，支持JPG格式」 |
| **正文图接口**（`media/uploadimg`，编辑器内部也在用） | **仅 `jpg` / `png`** | **< 1MB** | 开放文档 [上传发表内容中的图片](https://developers.weixin.qq.com/doc/subscription/api/material/permanent/api_uploadimage.html)：<br>「图片仅支持jpg/png格式，大小必须在1MB以下」 |

为什么三套不一样：编辑器是「上传到素材库再引用」，松弛；而正文里的图最终要走
`media/uploadimg` 换成 `mmbiz.qpic.cn` 地址，走这条路就必须是 jpg/png 且 <1MB。
所以**编辑器那 5M 的额度并不能保证正文图一定成功**。

## 二、我们的硬约束（取交集，违反就拦）

| 用途 | 格式（硬） | 体积（硬） | 尺寸（建议） |
| :-- | :-- | :-- | :-- |
| 正文配图 | `png` / `jpg`(`jpeg`) | **≤ 1 MB** | 宽 ≤1080px，按原始比例，不拉伸 |
| 封面 / 首图 | `png` / `jpg`(`jpeg`) | **≤ 1 MB** | **900×383（2.35:1）** |
| 分享卡小图（如需要） | `jpg` | ≤ 64 KB | 200×200（1:1） |

**默认拒收**：`webp` `svg` `avif` `heic` `tiff` `bmp` `gif`。
其中 `webp/svg` 是**平台不收**（常见"上传成功但图裂"就是它），`bmp/gif` 只是能过编辑器、
过不了正文图接口，所以除非你确认要动图，否则一律转成 png。

需要动图时显式放开：`--allow-unsafe-images`（上限放到 10MB，仅编辑器路径能过）。

> 封面尺寸说明：客服文档另提「大图片建议 900×500」，但公众号首图实际按 **2.35:1** 展示
> （上传后自动压到宽 640）。按 900×383 生成，展示时不会被裁掉关键内容。

## 三、生图时怎么用（省 token 的关键）

**生成任何要进公众号的图之前，先把这行写进提示词**：

```text
输出 png 格式，尺寸 900x383（2.35:1），体积控制在 1MB 以内，无边框无二维码。
```

- 不要接受 `webp` 产物（大多数模型默认给 webp/带透明通道的 png 大文件）。
- 尺寸一次到位，别生成 2048px 再缩——缩放不花 token，但**重新生成才花**。
- 需要多张（正文配图）时，一次说清数量与用途，避免反复试。

## 四、拿到不合规的图怎么办

**不要重新生图**，本地转一下就合规：

```bash
# webp/bmp/tiff → png，顺带压到 1MB 以内、宽度 ≤1080
uv run scripts/optimize_image.py --in cover.webp --out cover.png

# 原地替换（会先备份为 cover.webp.bak）
uv run scripts/optimize_image.py --in cover.webp --inplace

# 只是太大
uv run scripts/optimize_image.py --in big.png --out big.png --max-bytes 1048576 --max-width 1080
```

`publish.py` 在真发之前会逐张校验（按**文件头**判断真实格式，不信扩展名），
不合规直接报错并给出上面这条命令，不会把坏图传上去。

## 五、自检清单

- [ ] 每张图是 png 或 jpg（扩展名和文件头一致）
- [ ] 每张 ≤1MB
- [ ] 封面 900×383、2.35:1
- [ ] 没有 webp/svg 混进来（`file <图片>` 或 `optimize_image.py` 自检都会说）
