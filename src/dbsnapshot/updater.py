"""OTA 更新：检查 GitHub Releases 新版本，下载压缩包并在退出后自动替换重启。

仅打包版（PyInstaller exe）支持自动替换；源码运行时提示用 git pull。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from dbsnapshot import __version__

REPO = "ayumilove/OracleSchemaSnapshot"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"


class UpdateError(Exception):
    """OTA 更新失败。"""


@dataclass
class UpdateInfo:
    version: str
    notes: str
    asset_url: str
    asset_name: str
    page_url: str


def parse_version(text: str) -> tuple[int, ...]:
    """'v0.2.0' / '0.2' → (0, 2, 0)，非数字段按 0。"""
    parts = []
    for seg in text.lstrip("v").split("."):
        digits = "".join(ch for ch in seg if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def is_newer(remote: str, current: str = __version__) -> bool:
    """语义化比较：remote 严格大于 current 才算新版本。"""
    a, b = parse_version(remote), parse_version(current)
    # 补齐长度后逐段比较
    size = max(len(a), len(b))
    return a + (0,) * (size - len(a)) > b + (0,) * (size - len(b))


def check_update(timeout: int = 10) -> UpdateInfo | None:
    """查询最新 Release；无新版本或 Release 无 zip 附件时返回 None。"""
    request = urllib.request.Request(
        API_LATEST,
        headers={"User-Agent": f"OracleSchemaSnapshot/{__version__}",
                 "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            data = json.load(resp)
    except OSError as e:
        raise UpdateError(f"查询更新失败（网络或 GitHub 不可达）: {e}") from e
    tag = (data.get("tag_name") or "").lstrip("v")
    if not tag or not is_newer(tag):
        return None
    asset = next((a for a in data.get("assets", [])
                  if (a.get("name") or "").lower().endswith(".zip")), None)
    if asset is None:
        return None
    return UpdateInfo(version=tag, notes=data.get("body") or "",
                      asset_url=asset["browser_download_url"],
                      asset_name=asset["name"],
                      page_url=data.get("html_url") or "")


def download_asset(info: UpdateInfo,
                   progress: Callable[[int, int], None] | None = None) -> Path:
    """下载 Release 附件到临时目录，返回 zip 路径。progress(done, total)。"""
    request = urllib.request.Request(info.asset_url, headers={"User-Agent": "OracleSchemaSnapshot"})
    try:
        with urllib.request.urlopen(request, timeout=30) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            dest = Path(tempfile.gettempdir()) / info.asset_name
            with open(dest, "wb") as out:
                while chunk := resp.read(1 << 16):
                    out.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(done, total)
    except OSError as e:
        raise UpdateError(f"下载更新包失败: {e}") from e
    return dest


def app_dir() -> Path | None:
    """打包版返回 exe 所在目录；源码运行返回 None。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return None


_UPDATE_SCRIPT = """\
param([int]$WaitPid, [string]$Zip, [string]$Dest, [string]$Exe)
try { Wait-Process -Id $WaitPid -Timeout 60 -ErrorAction SilentlyContinue } catch {}
Start-Sleep -Seconds 1
Expand-Archive -LiteralPath $Zip -DestinationPath $Dest -Force
Remove-Item -LiteralPath $Zip -Force -ErrorAction SilentlyContinue
if ($Exe) { Start-Process -FilePath $Exe -WorkingDirectory $Dest }
Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue
"""


def apply_update(zip_path: Path) -> Path:
    """生成退出后替换脚本并分离启动；调用方随后退出程序即完成更新。

    zip 内层目录为 OracleSchemaTool/，解压到 exe 目录的父目录覆盖旧文件。
    返回脚本路径。
    """
    target = app_dir()
    if target is None:
        raise UpdateError("源码运行不支持 OTA 自动替换，请使用 git pull 更新")
    script = target / "_update.ps1"
    script.write_text(_UPDATE_SCRIPT, encoding="utf-8-sig")
    exe = target / "OracleSchemaTool.exe"
    subprocess.Popen(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
         "-WindowStyle", "Hidden", "-File", str(script),
         "-WaitPid", str(os.getpid()), "-Zip", str(zip_path),
         "-Dest", str(target.parent), "-Exe", str(exe)],
        creationflags=subprocess.CREATE_NO_WINDOW,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return script
