"""Download only pinned runtime assets, never models. No credentials required."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

LIMIT = 2 * 1024**3
ALLOWED = frozenset(("github.com", "api.github.com", "release-assets.githubusercontent.com",
                     "objects.githubusercontent.com", "github-releases.githubusercontent.com",
                     "files.pythonhosted.org", "pypi.org"))


def verify_url(value: str):
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != "https" or parsed.hostname not in ALLOWED or parsed.port not in (None, 443)
            or parsed.username is not None or parsed.password is not None):
        raise RuntimeError("下载地址必须为固定的 HTTPS 发布站点。")


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        verify_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _download(asset, partial, system_proxy):
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler(None if system_proxy else {}), SafeRedirect())
    start = partial.stat().st_size if partial.exists() else 0
    if start > LIMIT or partial.is_symlink():
        raise RuntimeError("不安全的断点文件。")
    headers = {"User-Agent": "ComfyUI-dapao-TELA/1", "Accept-Encoding": "identity",
               "Accept": "application/octet-stream"}
    if start:
        headers["Range"] = f"bytes={start}-"
    req = urllib.request.Request(asset, headers=headers)
    with opener.open(req, timeout=35 if system_proxy else 10) as response:
        verify_url(response.geturl())
        if response.status == 206:
            hit = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", response.headers.get("Content-Range", ""))
            if not hit or int(hit[1]) != start or int(hit[2]) + 1 != int(hit[3]):
                raise RuntimeError("断点响应范围异常。")
            total = int(hit[3])
        elif response.status == 200:
            start = 0
            total = int(response.headers.get("Content-Length", 0))
        else:
            raise RuntimeError(f"服务器返回 {response.status}")
        if total > LIMIT:
            raise RuntimeError("运行包超出大小限制。")
        if total and shutil.disk_usage(partial.parent).free < total-start+64*1024**2:
            raise RuntimeError("磁盘剩余空间不足。")
        pos = start
        sample, base = time.monotonic(), start
        with partial.open("ab" if start else "wb") as out:
            while block := response.read1(256*1024):
                pos += len(block)
                if pos > LIMIT or (total and pos > total):
                    raise RuntimeError("下载文件长度异常。")
                out.write(block)
                delta = time.monotonic()-sample
                if delta > (50 if system_proxy else 10):
                    if (pos-base)/delta < (8192 if system_proxy else 65536):
                        raise TimeoutError("下载速度过低，切换网络连接并断点续传。")
                    sample, base = time.monotonic(), pos
                if pos // (64*1024**2) != (pos-len(block)) // (64*1024**2):
                    print(f"[dapao-TELA] {partial.stem}  {pos//1024**2} MiB", file=sys.stderr, flush=True)
        if total and pos != total:
            raise OSError("下载中断，可重试续传。")


def fetch(url: str, digest: str, dst: Path, offline: bool = False) -> Path:
    verify_url(url)
    if not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise ValueError("缺少可用的 SHA-256。")
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    for candidate in [dst, Path(os.environ.get("DAPAO_TELA_ARCHIVES") or dst.parent) / dst.name]:
        if candidate.is_file():
            if sha(candidate) != digest:
                raise RuntimeError(f"离线包 SHA-256 不符，已保留原文件，请核对 {candidate}")
            return candidate
    part = dst.with_suffix(dst.suffix + ".part")
    if part.is_symlink():
        raise RuntimeError("缓存路径异常。")
    if part.is_file() and sha(part) == digest:
        part.rename(dst)
        return dst
    if offline or os.environ.get("DAPAO_TELA_OFFLINE") == "1":
        raise FileNotFoundError(f"离线模式下缺少 {dst.name}，请放入 {dst.parent}")
    print(f"[dapao-TELA] 下载 {dst.name}，不下载模型。", file=sys.stderr, flush=True)
    err = ""
    for system_proxy in (False, True, True):
        try:
            _download(url, part, system_proxy)
            if sha(part) != digest:
                part.unlink(missing_ok=True)
                raise RuntimeError("SHA-256 校验未通过。")
            part.rename(dst)
            return dst
        except urllib.error.HTTPError as e:
            err = f"HTTP {e.code}"
            if e.code == 416:
                part.unlink(missing_ok=True)
        except (OSError, RuntimeError) as exc:
            err = str(exc).split("https://")[0][:180]
        print(f"[dapao-TELA] 下载异常，已保留有效的断点信息。{err}", file=sys.stderr, flush=True)
    raise RuntimeError(f"{dst.name} 下载失败（{err}）。请从 {url} 手动下载到 {dst.parent} 后重试。")
