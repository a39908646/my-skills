#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = [
#     "pillow>=10.0.0",
# ]
# ///
"""把任何图片转成公众号能吃的形态：png/jpg + 体积达标 + 宽度不超标。

微信正文图只收 jpg/png 且 <1MB（见 references/image-spec.md），
生图工具给的 webp/超大 png 直接上传会失败——先用这个转，别重新生成。

用法：
  uv run scripts/optimize_image.py --in cover.webp --out cover.png
  uv run scripts/optimize_image.py --in big.png --inplace
  uv run scripts/optimize_image.py --in a.webp --out a.png --max-bytes 1048576 --max-width 1080
  uv run scripts/optimize_image.py --check a.png b.webp      # 只检查，不改文件
"""

import argparse
import shutil
import sys
from pathlib import Path

from PIL import Image

SAFE_FORMATS = {"png", "jpg"}
# 体积上限：正文图接口官方口径 <1MB（见 image-spec.md）
DEFAULT_MAX_BYTES = 1024 * 1024
DEFAULT_MAX_WIDTH = 1080


def sniff(path: Path) -> str:
    """按文件头判断真实格式，别信扩展名。"""
    head = path.open("rb").read(32)
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if head.startswith(b"BM"):
        return "bmp"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[4:8] == b"ftyp" and head[8:12] in (b"avif", b"avis"):
        return "avif"
    if head[4:8] == b"ftyp" and head[8:12] in (b"heic", b"heix", b"mif1"):
        return "heic"
    if head.startswith(b"II*\x00") or head.startswith(b"MM\x00*"):
        return "tiff"
    text = head.lstrip()[:16].lower()
    if text.startswith(b"<svg") or text.startswith(b"<?xml"):
        return "svg"
    return "unknown"


def verify(path: Path, max_bytes: int = DEFAULT_MAX_BYTES) -> list[str]:
    problems = []
    if not path.is_file():
        return [f"文件不存在：{path}"]
    kind = sniff(path)
    size = path.stat().st_size
    if kind not in SAFE_FORMATS:
        problems.append(f"格式是 {kind}，公众号正文只收 png/jpg")
    if size > max_bytes:
        problems.append(f"体积 {size / 1024 / 1024:.2f}MB 超过 {max_bytes / 1024 / 1024:.1f}MB")
    try:
        with Image.open(path) as img:
            w, h = img.size
        if w < 10 or h < 10:
            problems.append(f"尺寸只有 {w}x{h}，太小")
    except Exception as exc:  # 坏图
        problems.append(f"打不开（{exc}）")
    return problems


def optimize(src: Path, dst: Path, max_bytes: int, max_width: int, keep_alpha: bool) -> str:
    kind = sniff(src)
    if kind == "svg":
        raise SystemExit(
            "svg 是矢量图，Pillow 转不了。要么让生图工具重新给 png，"
            "要么用浏览器截图/ inkscape 转成 png 再来。"
        )

    with Image.open(src) as im:
        im.load()
        if getattr(im, "is_animated", False):  # 动图只留第一帧，正文里放 webp/gif 会被接口拒
            im.seek(0)
        has_alpha = im.mode in ("RGBA", "LA", "P") and keep_alpha

    # 输出格式跟着扩展名走：给 .png 就写 png，绝不写“jpeg 内容 + png 后缀”
    suffix = dst.suffix.lower()
    if suffix == ".png":
        target = "PNG"
    elif suffix in (".jpg", ".jpeg"):
        target = "JPEG"
    else:
        target = "PNG" if has_alpha else "JPEG"
        dst = dst.with_suffix(".png" if target == "PNG" else ".jpg")

    with Image.open(src) as raw:
        raw.load()
        if getattr(raw, "is_animated", False):
            raw.seek(0)
        im = raw
        if max_width and im.width > max_width:
            ratio = max_width / im.width
            im = im.resize((max_width, max(1, round(im.height * ratio))), Image.LANCZOS)

        quality = 88
        switched = False
        while True:
            if target == "PNG":
                work = im if im.mode in ("RGBA", "RGB", "L", "P") else im.convert("RGBA")
                work.save(dst, "PNG", optimize=True)
            else:
                work = im if im.mode in ("RGB", "L") else im.convert("RGB")
                work.save(dst, "JPEG", quality=quality, optimize=True, progressive=True)

            size = dst.stat().st_size
            if size <= max_bytes:
                note = "，png 压不下 1MB 已改写为 jpg" if switched else ""
                return f"{dst.name}（{target}, {im.width}x{im.height}, {size / 1024:.0f}KB{note}）"

            if target == "PNG":
                # png 压照片基本压不动：退成 jpg（连文件名一起改，保持“文件头=扩展名”）
                try:
                    dst.unlink()  # 别留一个超标的 png 混淆后续检查
                except OSError:
                    pass
                target = "JPEG"
                dst = dst.with_suffix(".jpg")
                switched = True
                im = im.convert("RGB")
                continue
            if quality > 62:
                quality -= 8
                continue
            if im.width > 480:
                ratio = 0.85
                im = im.resize((max(480, round(im.width * ratio)), max(1, round(im.height * ratio))), Image.LANCZOS)
                quality = 82
                continue
            raise SystemExit(
                f"压不到 {max_bytes} 字节以内（最后 {size} 字节）。图太大了，先缩小尺寸或换个来源。"
            )


def main() -> None:
    ap = argparse.ArgumentParser(description="把图片转成公众号能吃的 png/jpg（含体积、宽度约束）")
    ap.add_argument("--in", dest="src", help="输入图片")
    ap.add_argument("--out", dest="dst", help="输出路径，默认同名 .png")
    ap.add_argument("--inplace", action="store_true", help="原地替换（原文件备份为 *.bak）")
    ap.add_argument("--max-bytes", type=int, default=DEFAULT_MAX_BYTES, help="体积上限，默认 1MB")
    ap.add_argument("--max-width", type=int, default=DEFAULT_MAX_WIDTH, help="宽度上限，默认 1080（0=不缩）")
    ap.add_argument("--keep-alpha", action="store_true", help="保留透明通道（输出 png，体积会更大）")
    ap.add_argument("--check", nargs="+", metavar="FILE", help="只检查格式/体积，不改文件")
    args = ap.parse_args()

    if args.check:
        bad = 0
        for name in args.check:
            path = Path(name)
            problems = verify(path, args.max_bytes)
            if problems:
                bad += 1
                print(f"❌ {path.name}: {'；'.join(problems)}")
            else:
                kind = sniff(path)
                print(f"✅ {path.name}: {kind}, {path.stat().st_size / 1024:.0f}KB")
        sys.exit(1 if bad else 0)

    if not args.src:
        ap.error("需要 --in（或用 --check 检查已有文件）")
    src = Path(args.src).expanduser()
    if not src.is_file():
        ap.error(f"找不到 {src}")

    if args.inplace:
        dst = src.with_suffix(".png")
        if dst == src:
            dst = src.with_name(f"{src.stem}-optimized.png")
        shutil.copy2(src, src.with_name(src.name + ".bak"))
        print(f"原文件已备份：{src.name}.bak")
    else:
        dst = Path(args.dst).expanduser() if args.dst else src.with_suffix(".png")

    before = {p: verify(src, args.max_bytes) for p in [src]}
    info = optimize(src, dst, args.max_bytes, args.max_width, args.keep_alpha)
    print(f"✅ {info}")
    print(f"   原图问题：{'；'.join(before[src]) or '无'}")


if __name__ == "__main__":
    main()
