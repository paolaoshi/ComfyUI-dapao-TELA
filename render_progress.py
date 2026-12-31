"""Read only the current TELA render's timing lines. A missing log must never block a render."""
from contextlib import contextmanager
import json
import logging
import math
from pathlib import Path
import re
import shutil
import sys
import threading
import time

LOG = logging.getLogger("dapao-TELA")
HEADER = re.compile(r"\[MAGI2-LAB\] (\d+)x(\d+) fps=([\d.]+) .*?steps=(\d+) seed=(\d+)(?: |$)")
STEP = re.compile(r"\[MAGI2-LAB\] step (\d+)/(\d+)\s+(\d+(?:\.\d+)?) s\b")


def _receiver(node_id):
    # Keep the original client, node and prompt together even if another tab connects.
    if node_id is not None:
        try:
            from server import PromptServer
            server = PromptServer.instance
            client, prompt = server.client_id, getattr(server, "last_prompt_id", None)
            if client:
                return lambda data: server.send_sync("dapao.tela.sampling",
                    dict(data, node=str(node_id), prompt_id=prompt), client)
        except (ImportError, AttributeError):
            pass
    return lambda data: None


def _progress_stream():
    # Manager forwards tqdm-style stderr even though its isatty() returns False.
    stream = sys.stderr
    try:
        if stream and (hasattr(stream, "on_flush") or hasattr(stream, "sync_write") or stream.isatty()):
            return stream
    except (OSError, AttributeError, ValueError):
        pass
    return None


class Sampling:
    def __init__(self, job, node_id=None):
        self.expect = (job["width"], job["height"], job["source_fps"], job["steps"], job["seed"])
        self.total = job["steps"]
        self.send = _receiver(node_id)
        self.matched = self.started = False
        self.seconds = []
        self.start = time.monotonic()
        self.previous = None
        self.stream = _progress_stream()
        self.row_width = 0

    def end_row(self):
        if self.row_width:
            self.row_width = 0
            try:
                self.stream.write("\n")
                self.stream.flush()
            except Exception:
                self.stream = None

    def progress(self):
        i, n = len(self.seconds), self.total
        if not self.stream and not i:
            return
        elapsed = sum(self.seconds)
        compact = shutil.get_terminal_size((100, 24)).columns < 99
        width = 10 if compact else 16
        done = width * i // n
        bar = "█"*done + "░"*(width-done)
        detail = "等待首步"
        if i:
            last, left = self.seconds[-1], elapsed / i * (n-i)
            if compact:
                detail = f"本步 {last:.2f}s  累计 {elapsed:.2f}s  余 {left:.0f}s"
            else:
                detail = f"本步 {last:.2f} 秒 · 累计 {elapsed:.2f} 秒 · 剩余约 {left:.0f} 秒"
        label = "采样" if compact else "[dapao-TELA] 采样"
        text = f"{label} {i/n:4.0%}|{bar}| {i}/{n} 步 [{detail}]"
        if self.stream:
            try:
                # ComfyUI's LogInterceptor replaces the previous unfinished line on CR.
                self.stream.write("\r" + text.ljust(self.row_width) + ("\n" if i == n else ""))
                self.row_width = 0 if i == n else len(text)
                self.stream.flush()
                return
            except Exception:
                self.stream = None
                self.row_width = 0
        if i:
            LOG.info("%s", text)

    def event(self, phase):
        index = len(self.seconds)
        if (phase, index) == self.previous:
            return
        self.previous = phase, index
        try:
            self.send(dict(phase=phase, completed=index, total=self.total,
                           last=self.seconds[-1] if index else None, elapsed=round(sum(self.seconds), 3)))
        except Exception:
            LOG.debug("无法发送采样进度。", exc_info=True)

    def line(self, text):
        header = HEADER.search(text)
        if header:
            # A second job in a shared log may never extend this one's timings.
            self.matched = not self.started and tuple(map(float, header.groups())) == self.expect
            self.started = True
            return
        if not self.matched:
            return
        if "[MAGI2-LAB] forward " in text and len(self.seconds) < self.total:
            if self.previous is None:
                LOG.info("[dapao-TELA] 模型加载与采样准备 %.2f 秒 · 开始采样，共 %d 步。", time.monotonic()-self.start, self.total)
                self.progress()
            self.event("sample")
            return
        match = STEP.search(text)
        if match:
            i, n, seconds = int(match[1]), int(match[2]), float(match[3])
            if n != self.total or i != len(self.seconds) + 1 or i > n or not math.isfinite(seconds):
                return
            self.seconds.append(seconds)
            self.progress()
            self.event("sample" if i < n else "decode")
        elif "[MAGI2-LAB] video-decode" in text:
            self.end_row()
            LOG.info("[dapao-TELA] 正在解码视频。")
            self.event("decode")
        elif "[MAGI2-LAB] audio-decode" in text:
            self.end_row()
            LOG.info("[dapao-TELA] 正在解码声音。")
            self.event("audio")

    @contextmanager
    def watch(self, path, *, new_file=False):
        # Read only bytes written after the current request starts, including a final partial read.
        try:
            pos = 0 if new_file else path.stat().st_size
        except (OSError, AttributeError):
            yield
            return
        stop = threading.Event()
        def follow():
            nonlocal pos
            tail = b""
            while True:
                last = stop.wait(0.35)
                try:
                    with path.open("rb") as src:
                        src.seek(pos)
                        while part := src.read(65536):
                            pos = src.tell()
                            lines = (tail + part).split(b"\n")
                            tail = lines.pop()[-4096:]
                            for raw in lines:
                                if b"[MAGI2-LAB]" in raw:
                                    self.line(raw.decode("utf-8", "replace"))
                    if last and tail:
                        self.line(tail.decode("utf-8", "replace"))
                except OSError:
                    pass
                except Exception:
                    LOG.debug("未识别引擎计时，保留原进度条。", exc_info=True)
                    return
                if last:
                    return
        thread = threading.Thread(target=follow, daemon=True, name="dapao-TELA-timing")
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join(timeout=2)
            self.end_row()


def managed_log(home, state):
    """Only the launcher-owned log for the exact process selected by ensure()."""
    try:
        info = json.loads((home / "service.json").read_bytes())
        path = Path(info["log"]).resolve()
        if (info["pid"] == state["pid"] and path.parent == (home/"logs").resolve()
                and path.name.startswith("tela_8912_") and path.suffix == ".log" and path.is_file()):
            return path
    except (OSError, TypeError, ValueError, KeyError, RuntimeError):
        pass
    return None