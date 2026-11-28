#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""柚子的驴 · 体检脚本（纯标准库，无需装依赖）

检查这台机器上「柚子的驴」各模块的可用性，并按「能干什么」输出结论：

  排版 / 预览      → 只用 publish.py，无外部依赖（uv 自动装 premailer）
  存草稿箱          → 需要 bsk CLI + 浏览器里的 BrowserSkill 扩展
  爆款数据（选题/标题/封面）→ 需要 REDFOX_API_KEY
  违禁词检测        → 需要 REDFOX_API_KEY + requests/python-docx/beautifulsoup4

用法：
  python3 scripts/doctor.py          # 人类可读
  python3 scripts/doctor.py --json   # 机读，便于上层脚本判断
"""

import argparse
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

CONFIG_HINT = "https://redfox.hk/settings/api-keys"


def _has_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def check_python() -> dict:
    version = "%s.%s.%s" % sys.version_info[:3]
    ok = sys.version_info >= (3, 9)
    return {
        "ok": ok,
        "detail": f"Python {version}（{platform.system()} {platform.machine()}）",
        "fix": None if ok else "安装 Python 3.9+：https://www.python.org/downloads/",
    }


def check_uv() -> dict:
    path = shutil.which("uv")
    return {
        "ok": bool(path),
        "detail": path or "未安装",
        "fix": None if path else "装 uv 才能让脚本自动装依赖：https://docs.astral.sh/uv/#installation"
                                 "（没有 uv 也可 pip install 后直接用 python 跑）",
    }


def check_redfox() -> dict:
    key = os.environ.get("REDFOX_API_KEY", "").strip()
    if key:
        masked = key[:6] + "…" + key[-4:] if len(key) > 12 else "已设置"
        return {"ok": True, "detail": f"REDFOX_API_KEY 已设置（{masked}）", "fix": None}
    # 常见配置文件里可能有（不写入日志）
    for cfg in (Path.home() / ".openclaw" / "openclaw.json",):
        try:
            if cfg.is_file() and "REDFOX_API_KEY" in cfg.read_text(encoding="utf-8", errors="ignore"):
                return {
                    "ok": False,
                    "detail": f"当前 shell 没有 REDFOX_API_KEY，但 {cfg} 里配置过",
                    "fix": "让脚本能读到即可：export REDFOX_API_KEY=ak_xxx（或把该变量注入运行环境）",
                }
        except OSError:
            pass
    return {
        "ok": False,
        "detail": "未设置",
        "fix": f"去 {CONFIG_HINT} 申请，然后 export REDFOX_API_KEY=ak_xxx"
               "（Windows PowerShell: $env:REDFOX_API_KEY=\"ak_xxx\"）",
    }


def check_py_deps() -> dict:
    wanted = {"requests": "爆款数据脚本", "docx": "违禁词检测读 .docx",
              "bs4": "违禁词检测读网页"}
    missing = {mod: why for mod, why in wanted.items() if not _has_module(mod)}
    detail = ("本解释器已装齐" if not missing else
              "本解释器缺：" + "、".join(f"{m}（{w}）" for m, w in missing.items())
              + "；但用 uv run 跑脚本会自动装，不影响使用")
    return {
        "ok": not missing,
        "advisory": True,
        "detail": detail,
        "fix": None if not missing else "只有直接 `python scripts/xxx.py` 才需要 pip install requests python-docx beautifulsoup4",
    }


def check_bsk() -> dict:
    exe = shutil.which("bsk")
    if not exe:
        return {
            "ok": False,
            "detail": "bsk 未安装",
            "fix": "Windows: irm https://raw.githubusercontent.com/Tencent/BrowserSkill/main/install.ps1 | iex"
                   " ；macOS/Linux: curl -fsSL https://raw.githubusercontent.com/Tencent/BrowserSkill/main/install.sh | sh",
        }
    try:
        proc = subprocess.run(
            [exe, "doctor"], capture_output=True, text=True, timeout=30, encoding="utf-8", errors="ignore"
        )
        out = (proc.stdout or "") + (proc.stderr or "")
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "detail": f"bsk 存在但 doctor 执行失败：{exc}", "fix": "手动跑一次 `bsk doctor` 看看"}
    # 只认 `extension connected` 那一行是 ok；单独看 "ok" 会误判（auto-update 等行也带 ok）
    conn_line = next((l for l in out.splitlines() if "extension connected" in l.lower()), "")
    connected = conn_line.lower().lstrip().startswith("ok")
    evidence = []
    if conn_line:
        evidence.append(conn_line.strip()[:220])
    return {
        "ok": connected,
        "detail": "扩展已连接" if connected else "bsk 已装，但扩展未连接",
        "fix": None if connected else "在 Chrome/Edge 装 BrowserSkill 扩展并保持窗口开着（扩展按 profile 生效），再跑 `bsk doctor`",
        "evidence": evidence,
    }


CHECKS = [
    ("python", "运行环境", check_python),
    ("uv", "uv", check_uv),
    ("redfox", "红狐数据 Key", check_redfox),
    ("deps", "数据脚本依赖", check_py_deps),
    ("bsk", "bsk 浏览器", check_bsk),
]


def main() -> None:
    parser = argparse.ArgumentParser(description="柚子的驴 · 环境体检")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args()

    results = {}
    for key, label, fn in CHECKS:
        try:
            results[key] = {**fn(), "label": label}
        except Exception as exc:  # 体检本身不该崩
            results[key] = {"ok": False, "label": label, "detail": f"检查异常：{exc}", "fix": None}

    can_typeset = results["python"]["ok"]
    can_publish = can_typeset and results["bsk"]["ok"]
    # 数据/合规脚本都自带 PEP 723 依赖，`uv run` 会自己装；
    # 用本解释器里装没装 requests 来卡它们，只会把可用功能误报成不可用。
    can_data = results["redfox"]["ok"]
    can_compliance = results["redfox"]["ok"]

    summary = {
        "排版 / 本地预览": can_typeset,
        "存进公众号草稿箱": can_publish,
        "选题 / 标题 / 爆款检索 / 封面数据": can_data,
        "违禁词合规检测": can_compliance,
    }

    if args.json:
        print(json.dumps({"checks": results, "capabilities": summary}, ensure_ascii=False, indent=2))
        return

    print("🫏 柚子的驴 · 环境体检\n")
    for key, _, _ in CHECKS:
        item = results[key]
        # advisory：只作提醒，不影响能力判定（例如本解释器没装 requests，
        # 但脚本走 uv run 自带依赖），不要拿 ❌ 吓人
        if item.get("advisory") and not item["ok"]:
            mark = "⚠️"
        else:
            mark = "✅" if item["ok"] else "❌"
        print(f"{mark} {item['label']}: {item['detail']}")
        if not item["ok"] and item.get("fix") and not item.get("advisory"):
            print(f"   ↳ 修法: {item['fix']}")
        for line in item.get("evidence", []):
            print(f"     | {line}")

    print("\n现在能做什么：")
    for cap, ok in summary.items():
        print(f"  {'✅' if ok else '⛔'} {cap}")
    if not (can_publish and can_data):
        print("\n提示：缺的部分会自动降级——排版、改写、发布草稿不依赖红狐 Key；"
              "数据类功能（标题生成/爆款检索/封面分析）才需要 REDFOX_API_KEY。")


if __name__ == "__main__":
    main()
