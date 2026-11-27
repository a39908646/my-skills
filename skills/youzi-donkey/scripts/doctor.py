#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""柚子的驴 · 体检脚本（纯标准库，无需装依赖）

检查这台机器上「柚子的驴」各模块的可用性，并按「能干什么」输出结论：

  排版 / 预览      → 只用 publish.py，无外部依赖（uv 自动装 premailer）
  存草稿箱          → 需要 bsk CLI + 浏览器里的 BrowserSkill 扩展
  爆款数据（选题/标题/封面）→ 内置公开 Key 即可，失效才需自备 REDFOX_API_KEY
  违禁词检测        → 同上 + requests/python-docx/beautifulsoup4

加 --check-api 会真发一次最小请求，验证 Key 现在到底能不能用（默认不联网）。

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
from datetime import date
from pathlib import Path

CONFIG_HINT = "https://redfox.hk/settings/api-keys"

# 与 scripts/fetch_*.py 里保持一致：红狐官方 skill 公开的免费 Key（额度共享）
DEFAULT_REDFOX_API_KEY = "ak_c4fc9018ffb14ce4ae35dafd92f466c3"
API_PROBE_URL = "https://redfox.hk/story/api/cozeSkill/getWxCozeSkillData"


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


def _shell_key() -> str:
    """从 ~/.bashrc / ~/.zshrc 之类里找 export REDFOX_API_KEY=..."""
    for name in (".bashrc", ".zshrc", ".bash_profile", ".profile"):
        cfg = Path.home() / name
        try:
            if not cfg.is_file():
                continue
            for line in cfg.read_text(encoding="utf-8", errors="ignore").splitlines():
                if "REDFOX_API_KEY" in line and "=" in line:
                    value = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if value:
                        return value
        except OSError:
            continue
    return ""


def check_redfox() -> dict:
    key = (os.environ.get("REDFOX_API_KEY") or "").strip()
    if key:
        masked = key[:6] + "…" + key[-4:] if len(key) > 12 else "已设置"
        return {"ok": True, "detail": f"用你自己的 Key（{masked}）", "fix": None,
                "key": key, "source": "env"}
    shell_key = _shell_key()
    if shell_key:
        masked = shell_key[:6] + "…" + shell_key[-4:]
        return {"ok": True, "detail": f"从 shell 配置读到 Key（{masked}）", "fix": None,
                "key": shell_key, "source": "shell"}
    return {
        "ok": True,
        "detail": "未设置，使用内置公开 Key（额度共享，可能已停用）",
        "fix": None,
        "key": DEFAULT_REDFOX_API_KEY,
        "source": "builtin",
        "hint": f"内置 Key 报 3105/额度耗尽时，去 {CONFIG_HINT} 申请自己的并 "
                "export REDFOX_API_KEY=ak_xxx",
    }


def check_api(key: str) -> dict:
    """真发一次最小请求，验证 Key 当前是否可用（3105 就是被停用）。"""
    import urllib.error
    import urllib.parse
    import urllib.request

    params = urllib.parse.urlencode({
        "keyword": "公众号",
        "source": "doctor",
        "startDate": date.today().isoformat(),
    })
    req = urllib.request.Request(
        f"{API_PROBE_URL}?{params}",
        headers={"X-API-Key": key, "User-Agent": "youzi-donkey-doctor"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            payload = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        return {"ok": False, "detail": f"HTTP {exc.code}", "fix": "网络/服务端问题，稍后重试"}
    except Exception as exc:  # noqa: BLE001 - 体检不该崩
        return {"ok": False, "detail": f"请求失败：{exc}", "fix": "检查网络或代理"}

    code = payload.get("code")
    msg = payload.get("msg") or ""
    if code == 2000:
        return {"ok": True, "detail": "Key 可用（code 2000）", "fix": None}
    if code == 3105:
        return {
            "ok": False,
            "detail": f"Key 已禁用：{msg or 'code 3105'}",
            "fix": f"用你自己的 Key：去 {CONFIG_HINT} 申请后 export REDFOX_API_KEY=ak_xxx",
        }
    return {"ok": False, "detail": f"code={code} msg={msg}", "fix": "把这段原样报给用户，别猜"}


def check_py_deps() -> dict:
    wanted = {"requests": "爆款数据脚本", "docx": "违禁词检测读 .docx",
              "bs4": "违禁词检测读网页"}
    missing = {mod: why for mod, why in wanted.items() if not _has_module(mod)}
    detail = "全部就绪" if not missing else "缺少：" + "、".join(f"{m}（{w}）" for m, w in missing.items())
    return {
        "ok": not missing,
        "detail": detail,
        "fix": None if not missing else "用 uv run 执行脚本可自动装依赖；或 pip install requests python-docx beautifulsoup4",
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
    parser.add_argument("--check-api", action="store_true",
                        help="额外真发一次最小请求，验证红狐 Key 当前是否可用（默认不联网）")
    args = parser.parse_args()

    results = {}
    redfox_key = None
    for key, label, fn in CHECKS:
        try:
            item = fn()
        except Exception as exc:  # 体检本身不该崩
            item = {"ok": False, "detail": f"检查异常：{exc}", "fix": None}
        if key == "redfox":
            redfox_key = item.pop("key", None)  # 不把明文 Key 打进输出
        results[key] = {**item, "label": label}

    if args.check_api:
        results["api"] = {
            "label": "Key 实测",
            **check_api(redfox_key or DEFAULT_REDFOX_API_KEY),
        }

    can_typeset = results["python"]["ok"]
    can_publish = can_typeset and results["bsk"]["ok"]
    api_ok = results.get("api", {}).get("ok", True)  # 没测就不拦
    can_data = results["redfox"]["ok"] and results["deps"]["ok"] and api_ok
    can_compliance = can_data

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
    for key, item in results.items():
        mark = "✅" if item["ok"] else "❌"
        print(f"{mark} {item['label']}: {item['detail']}")
        if not item["ok"] and item.get("fix"):
            print(f"   ↳ 修法: {item['fix']}")
        for line in item.get("evidence", []):
            print(f"     | {line}")

    print("\n现在能做什么：")
    for cap, ok in summary.items():
        print(f"  {'✅' if ok else '⛔'} {cap}")
    if not (can_publish and can_data):
        print("\n提示：排版 / 改写 / 发布草稿不依赖红狐 Key。"
              "数据类功能默认走内置公开 Key，失效（3105/额度耗尽）时自己申请："
              f"{CONFIG_HINT}，然后 export REDFOX_API_KEY=ak_xxx")


if __name__ == "__main__":
    main()
