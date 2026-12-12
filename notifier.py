"""
macOS 桌面原生弹窗通知模块
- 在 Tradt.app 内运行时：写入原生通知队列，由 Tradt.app 通过 UNUserNotificationCenter 发送（显示 Tradt 自身图标与应用名）
- 在终端独立运行时：回退到系统 osascript
"""

import json
import os
import platform
import subprocess
import time


def _escape_applescript(text: str) -> str:
    return str(text or "").replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def _enqueue_native_notification(title: str, message: str, subtitle: str = "", sound: str = "Glass") -> bool:
    data_dir = os.environ.get("TRADT_DATA_DIR") or os.path.expanduser("~/Library/Application Support/Tradt")
    try:
        os.makedirs(data_dir, exist_ok=True)
        qpath = os.path.join(data_dir, "notify_queue.jsonl")
        payload = json.dumps({
            "title": str(title or "Tradt"),
            "subtitle": str(subtitle or ""),
            "message": str(message or ""),
            "sound": str(sound or "Glass"),
            "ts": time.time(),
        }, ensure_ascii=False)
        with open(qpath, "a", encoding="utf-8") as f:
            f.write(payload + "\n")
        return True
    except Exception as e:
        print(f"[notifier] native enqueue failed: {e}")
        return False


def send_mac_notification(title: str, message: str, subtitle: str = "", sound: str = "Glass") -> bool:
    """发送 macOS 系统右上角桌面弹窗通知"""
    if platform.system() != "Darwin":
        print(f"[notifier] {title} | {subtitle} | {message}")
        return False

    # 优先走 Tradt.app 原生 UNUserNotificationCenter（彻底告别“脚本编辑器”）
    if os.environ.get("TRADT_NATIVE_NOTIFY") == "1":
        if _enqueue_native_notification(title, message, subtitle, sound):
            return True

    t = _escape_applescript(title)
    m = _escape_applescript(message)
    s = _escape_applescript(subtitle)

    parts = [f'display notification "{m}" with title "{t}"']
    if s:
        parts.append(f'subtitle "{s}"')
    if sound:
        parts.append(f'sound name "{_escape_applescript(sound)}"')

    script = " ".join(parts)
    try:
        res = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=5,
        )
        return res.returncode == 0
    except Exception as e:
        print(f"[notifier] osascript failed: {e}")
        return False
