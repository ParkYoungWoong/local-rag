"""Run one long command (index, install, offline packing) at a time; running it again attaches to the job in progress.

AI tools often return before a long command finishes, while the command keeps running in the background.
If the AI runs the same command again, the job does not run twice; the new run shows the progress and result.
If the earlier job stopped partway (the AI tool was closed, for example), the new run continues it.

Standard library only (shared by the installer kit.py and cli.py).
"""
import json
import os
import signal
import sys
import threading
import time
from pathlib import Path

from i18n import tr

IS_WINDOWS = os.name == "nt"
if IS_WINDOWS:
    import msvcrt
else:
    import fcntl

# Fixed markers that AI tools look for. Never translated.
START_MARK = "[job start]"
END_MARK = "[job end]"
HEARTBEAT_SECONDS = 30
TAIL_LINES = 30


def _try_lock(fd):
    try:
        if IS_WINDOWS:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _unlock(fd):
    try:
        if IS_WINDOWS:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            fcntl.flock(fd, fcntl.LOCK_UN)
    except OSError:
        pass


def _paths(folder, key):
    folder = Path(folder)
    return folder / f"{key}.lock", folder / f"{key}.json", folder / f"{key}.log"


def _read_json(path):
    for _ in range(10):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            time.sleep(0.05)
    return None


def _write_json(path, data):
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    for _ in range(40):
        try:
            os.replace(temporary, path)
            return
        except PermissionError:
            # Windows cannot replace a file another process is reading. Retry shortly.
            time.sleep(0.05)
    temporary.unlink(missing_ok=True)


def is_running(folder, key):
    """Whether the job for this key is running now (some process holds the lock)."""
    lock_path = _paths(folder, key)[0]
    if not lock_path.exists():
        return False
    try:
        fd = os.open(lock_path, os.O_RDWR)
    except OSError:
        return False
    try:
        if _try_lock(fd):
            _unlock(fd)
            return False
        return True
    finally:
        os.close(fd)


def duration(seconds):
    seconds = int(max(seconds, 0))
    if seconds < 60:
        return tr("{seconds}s", seconds=seconds)
    minutes, seconds = divmod(seconds, 60)
    if minutes < 60:
        return tr("{minutes}m {seconds}s", minutes=minutes, seconds=seconds)
    hours, minutes = divmod(minutes, 60)
    return tr("{hours}h {minutes}m", hours=hours, minutes=minutes)


class _Tee:
    """Write output to both the original stream and the job log. Keep working even if the stream closes (the AI tool returned early)."""

    def __init__(self, stream, log, lock, touch):
        self._stream, self._log, self._lock, self._touch = stream, log, lock, touch

    def write(self, text):
        with self._lock:
            try:
                self._stream.write(text)
            except (OSError, ValueError):
                pass
            try:
                self._log.write(text.replace("\r", "\n"))
                self._log.flush()
            except (OSError, ValueError):
                pass
            self._touch()
        return len(text)

    def flush(self):
        try:
            self._stream.flush()
        except (OSError, ValueError):
            pass

    def isatty(self):
        try:
            return self._stream.isatty()
        except (OSError, ValueError):
            return False

    def __getattr__(self, name):
        return getattr(self._stream, name)


def _say(text):
    try:
        print(text, flush=True)
    except (OSError, ValueError):
        pass


def _follow(paths, state):
    """Follow the job log until the lock is released. Return whether the log had the end marker."""
    lock_path, _, log_path = paths
    started = float(state.get("started") or time.time())
    try:
        data = log_path.read_bytes()
    except OSError:
        data = b""
    lines = data.decode("utf-8", errors="replace").splitlines()
    if len(lines) > TAIL_LINES:
        _say("  " + tr("(skipped the first {count} lines)", count=len(lines) - TAIL_LINES))
    for line in lines[-TAIL_LINES:]:
        _say(line)
    ended = any(line.startswith(END_MARK) for line in lines)
    position, pending, quiet_since = len(data), b"", time.time()
    while True:
        finished = not is_running(lock_path.parent, lock_path.stem)
        try:
            with open(log_path, "rb") as file:
                file.seek(position)
                chunk = file.read()
        except OSError:
            chunk = b""
        if chunk:
            position += len(chunk)
            pending += chunk
            *complete, pending = pending.split(b"\n")
            for raw in complete:
                line = raw.decode("utf-8", errors="replace")
                ended = ended or line.startswith(END_MARK)
                _say(line)
            quiet_since = time.time()
        if finished:
            if pending:
                line = pending.decode("utf-8", errors="replace")
                ended = ended or line.startswith(END_MARK)
                _say(line)
            return ended
        if time.time() - quiet_since >= HEARTBEAT_SECONDS:
            _say("  ..." + tr("still running ({elapsed} elapsed)", elapsed=duration(time.time() - started)))
            quiet_since = time.time()
        time.sleep(1)


def _hold(paths, signature, title, work):
    _, state_path, log_path = paths
    started = time.time()
    _write_json(state_path, {"pid": os.getpid(), "title": title, "signature": signature,
                             "started": started, "status": "running"})
    log = open(log_path, "w", encoding="utf-8", errors="replace")
    lock = threading.RLock()
    last = [time.time()]
    stop = threading.Event()

    def touch():
        last[0] = time.time()

    originals = sys.stdout, sys.stderr
    sys.stdout = _Tee(originals[0], log, lock, touch)
    sys.stderr = _Tee(originals[1], log, lock, touch)
    hangup = None
    if hasattr(signal, "SIGHUP"):
        try:
            # Finish the job even if the terminal closes (running again shows the result).
            hangup = signal.signal(signal.SIGHUP, signal.SIG_IGN)
        except (ValueError, OSError):
            hangup = None

    def heartbeat():
        while not stop.wait(5):
            if time.time() - last[0] >= HEARTBEAT_SECONDS:
                _say("  ..." + tr("still running ({elapsed} elapsed)", elapsed=duration(time.time() - started)))

    beat = threading.Thread(target=heartbeat, daemon=True)
    beat.start()
    code = 1
    try:
        _say(f"{START_MARK} " + tr("{title}. If the AI tool returns before this ends, run the same command again: "
                                   "it shows the job if it is still running, or continues it if it stopped.", title=title))
        result = work()
        code = 0 if result is None else int(result)
    except KeyboardInterrupt:
        code = 130
        raise
    except SystemExit as error:
        code = error.code if isinstance(error.code, int) else 1
        raise
    except Exception as error:  # Log errors too, so an attached run can see them.
        _say(f"error: {error}")
        code = 1
    finally:
        stop.set()
        _say(f"{END_MARK} " + ("ok" if code == 0 else f"failed (exit code {code})") + ": "
             + tr("{title}, took {elapsed}", title=title, elapsed=duration(time.time() - started)))
        _write_json(state_path, {"pid": os.getpid(), "title": title, "signature": signature, "started": started,
                                 "status": "done", "code": code, "ended": time.time()})
        sys.stdout, sys.stderr = originals
        if hangup is not None:
            try:
                signal.signal(signal.SIGHUP, hangup)
            except (ValueError, OSError):
                pass
        log.close()
    return code


def run(folder, key, signature, title, work, reuse_seconds=0, reuse_ok=None):
    """Run work() for this key, one at a time, and return its exit code.

    - If the same job (same signature) is running, attach to it and show its progress and result.
    - If a different job is running, wait until it ends, then start this one.
    - If the earlier job stopped partway, continue with this one (jobs are built to resume when run again).
    - With reuse_seconds, if the same job succeeded within that time and reuse_ok() is true (nothing was removed
      or changed since), show that result instead of running again.
    """
    folder = Path(folder)
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        return work() or 0
    paths = _paths(folder, key)
    while True:
        try:
            fd = os.open(paths[0], os.O_RDWR | os.O_CREAT, 0o644)
        except OSError:
            return work() or 0  # Where the lock file cannot be created, just run it.
        if _try_lock(fd):
            try:
                state = _read_json(paths[1]) or {}
                if (reuse_seconds and state.get("status") == "done" and state.get("code") == 0
                        and state.get("signature") == signature
                        and time.time() - float(state.get("ended") or 0) < reuse_seconds
                        and (reuse_ok is None or reuse_ok())):
                    _say(tr("The same job ({title}) finished successfully {ago} ago. "
                            "Showing that result instead of running it again.",
                            title=state.get("title", title), ago=duration(time.time() - float(state["ended"]))))
                    try:
                        lines = paths[2].read_text(encoding="utf-8", errors="replace").splitlines()
                    except OSError:
                        lines = [f"{END_MARK} ok: {title}"]
                    for line in lines[-TAIL_LINES:]:
                        _say(line)
                    return 0
                return _hold(paths, signature, title, work)
            finally:
                _unlock(fd)
                os.close(fd)
        os.close(fd)
        state = _read_json(paths[1]) or {}
        same = state.get("signature") == signature
        since = duration(time.time() - float(state.get("started") or time.time()))
        if same:
            _say(tr("The same job ({title}) has been running for {since}. "
                    "Not starting a new one; showing its progress and result.",
                    title=state.get("title", title), since=since))
        else:
            _say(tr("Another job ({other}) has been running for {since}. "
                    "This job ({title}) will start when it ends.",
                    other=state.get("title", tr("unknown")), since=since, title=title))
        ended = _follow(paths, state)
        state = _read_json(paths[1]) or {}
        if same and ended and state.get("status") == "done":
            return int(state.get("code") or 0)
        if not ended:
            _say(tr("The previous job stopped partway. Continuing it."))
