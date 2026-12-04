"""Wrapper-side recorder for IGPBench evaluation packages (Part B of PACKAGE.md).

A wrapper that drives an external model uses :class:`PackageRecorder` to
write ``manifest.json`` and ``transcript.jsonl`` while the model writes
``artifacts/<id>.json`` and ``submission.json``.  The recorder never writes
into ``artifacts/``; it only reads that directory to attribute each call.

Attribution rule (PACKAGE.md, "Attribution"): a call is attributed to the
artifact file in ``artifacts/`` with the largest ``sequence`` whose
``outcome`` is ``null`` at the time of the call, and to ``null`` when no such
file exists.  Files that are unreadable, partially written or otherwise not
JSON objects are ignored.

This module depends only on the standard library so a wrapper can vendor it
without the rest of ``igpbench``; ``igpbench.package.load_package`` is the
validator the produced files must satisfy.

Resource measurement in :meth:`PackageRecorder.run_tool` (POSIX only):

* ``cpu_time`` is user + system CPU of the child process and of every
  descendant the child waited for, from the ``rusage`` returned by
  ``os.wait4`` for that child.  This equals the difference of
  ``resource.getrusage(resource.RUSAGE_CHILDREN)`` before and after the wait
  when no other child of this process is reaped concurrently; unlike the
  delta, it is per child and unaffected by other threads reaping children.
  When ``os.wait4`` is unavailable the delta is used instead.
* ``peak_memory_bytes`` is ``ru_maxrss`` of the same ``rusage``: the
  largest resident set among the child and the descendants it waited for.
  Linux reports ``ru_maxrss`` in KiB and macOS in bytes; the conversion is
  applied by platform.  On other platforms the field is omitted.
"""

from __future__ import annotations

import json
import os
import shlex
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any, Mapping, Sequence

try:  # POSIX only
    import resource
except ImportError:  # pragma: no cover - Windows
    resource = None  # type: ignore[assignment]

SCHEMA_VERSION = 1

TERMINATION_SUCCESS = "success"
TERMINATION_PROCESS_EXIT = "process_exit"
TERMINATION_MALFORMED = "malformed"
TERMINATION_LAUNCH_FAILURE = "launch_failure"
TERMINATION_TIMEOUT = "timeout"

_UNSET: Any = object()
_POLL_INTERVAL = 0.01


@dataclass(frozen=True)
class ToolOutcome:
    """What :meth:`PackageRecorder.run_tool` measured and returned to the caller."""

    seq: int
    artifact: str | None
    command: str
    valid: bool
    termination: str
    exit_status: int | None
    start: float
    end: float
    cpu_time: float
    peak_memory_bytes: int | None
    stdout: str
    stderr: str
    error: str | None = None

    @property
    def wall_time(self) -> float:
        return self.end - self.start

    @property
    def ok(self) -> bool:
        return self.termination == TERMINATION_SUCCESS


def _maxrss_to_bytes(maxrss: int) -> int | None:
    if sys.platform.startswith("linux"):
        return int(maxrss) * 1024
    if sys.platform == "darwin":
        return int(maxrss)
    return None


def _atomic_write_json(path: Path, value: Any) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _read_artifact_file(path: Path) -> Mapping[str, Any] | None:
    """The artifact object in ``path``, or None when the file is not a readable JSON object."""

    try:
        with path.open(encoding="utf-8") as fh:
            item = json.load(fh)
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    return item if isinstance(item, Mapping) else None


def open_artifact(artifacts_dir: str | Path) -> str | None:
    """The id of the artifact open in ``artifacts_dir`` under the attribution rule.

    Returns the file stem (which PACKAGE.md requires to equal ``id``) of the
    JSON object with the largest integer ``sequence`` >= 1 whose ``outcome``
    is null; None when no such file exists.  Ties on ``sequence`` (a package
    error) are broken by the smallest stem for determinism.
    """

    directory = Path(artifacts_dir)
    if not directory.is_dir():
        return None
    best: tuple[int, str] | None = None
    for file in sorted(directory.glob("*.json")):
        item = _read_artifact_file(file)
        if item is None or item.get("outcome") is not None:
            continue
        sequence = item.get("sequence")
        if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 1:
            continue
        if best is None or sequence > best[0]:
            best = (sequence, file.stem)
    return best[1] if best else None


def _scan_transcript(path: Path) -> int:
    """Last ``seq`` among the readable lines of ``path``; truncates an unterminated trailing fragment.

    A crash between ``write`` and the trailing newline leaves a fragment that
    ``load_package`` would reject; removing it restores the readable prefix.
    """

    last = 0
    with path.open("rb") as fh:
        data = fh.read()
    if data and not data.endswith(b"\n"):
        cut = data.rfind(b"\n") + 1
        with path.open("r+b") as fh:
            fh.truncate(cut)
        data = data[:cut]
    for raw in data.splitlines():
        if not raw.strip():
            continue
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        seq = line.get("seq") if isinstance(line, Mapping) else None
        if isinstance(seq, int) and not isinstance(seq, bool) and seq > last:
            last = seq
    return last


class PackageRecorder:
    """Writes ``manifest.json`` and ``transcript.jsonl`` of an evaluation package.

    Construction creates ``root/artifacts/`` and writes the manifest with
    ``started_at``; :meth:`close` adds ``ended_at``.  Reopening a root that
    already holds a transcript continues ``seq`` after its last line and keeps
    the earlier ``started_at``.  Lines are flushed one by one, so a crash
    leaves a readable prefix.  Methods are safe to call from several threads.
    """

    def __init__(
        self,
        root: str | Path,
        *,
        system_name: str,
        task: str,
        model: str | None = None,
        version: str | None = None,
        run_id: str | None = None,
    ) -> None:
        if not isinstance(system_name, str) or not system_name.strip():
            raise ValueError("system_name must be a non-empty string")
        if not isinstance(task, str) or not task.strip():
            raise ValueError("task must be a task entry string")
        self.root = Path(root)
        self.artifacts_dir = self.root / "artifacts"
        self.manifest_path = self.root / "manifest.json"
        self.transcript_path = self.root / "transcript.jsonl"
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._closed = False

        started_at = time.time()
        if self.manifest_path.is_file():
            previous = _read_artifact_file(self.manifest_path)
            earlier = previous.get("started_at") if previous else None
            if isinstance(earlier, (int, float)) and not isinstance(earlier, bool):
                started_at = float(earlier)
        system: dict[str, str] = {"name": system_name}
        if model is not None:
            system["model"] = model
        if version is not None:
            system["version"] = version
        self.manifest: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "system": system,
            "task": task,
            "run_id": run_id,
            "started_at": started_at,
        }
        _atomic_write_json(self.manifest_path, self.manifest)

        self._seq = _scan_transcript(self.transcript_path) if self.transcript_path.is_file() else 0
        self._fh: IO[str] = self.transcript_path.open("a", encoding="utf-8")

    # -- lifecycle -----------------------------------------------------------

    @property
    def seq(self) -> int:
        """The ``seq`` of the last line written (0 when none)."""

        return self._seq

    @property
    def closed(self) -> bool:
        return self._closed

    def close(self) -> None:
        """Write ``ended_at`` and close the transcript; idempotent."""

        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._fh.flush()
            self._fh.close()
            self.manifest["ended_at"] = max(time.time(), float(self.manifest["started_at"]))
            _atomic_write_json(self.manifest_path, self.manifest)

    def __enter__(self) -> "PackageRecorder":
        return self

    def __exit__(self, *exc_info: Any) -> None:
        self.close()

    # -- attribution ---------------------------------------------------------

    def current_artifact(self) -> str | None:
        """The open artifact's id under the attribution rule, read from disk now."""

        return open_artifact(self.artifacts_dir)

    # -- recording -----------------------------------------------------------

    def _append(self, line: dict[str, Any]) -> int:
        with self._lock:
            if self._closed:
                raise RuntimeError("PackageRecorder is closed")
            self._seq += 1
            line = {"seq": self._seq, **line}
            self._fh.write(json.dumps(line, sort_keys=False) + "\n")
            self._fh.flush()
            return self._seq

    def _resolve_artifact(self, artifact: Any) -> str | None:
        return self.current_artifact() if artifact is _UNSET else artifact

    def record_model_call(
        self,
        *,
        input_tokens: int,
        output_tokens: int,
        start: float,
        end: float,
        cached_input_tokens: int | None = None,
        model: str | None = None,
        text: str | None = None,
        artifact: str | None = _UNSET,
    ) -> int:
        """Append a ``kind: "model"`` line; returns its ``seq``.

        ``artifact`` defaults to :meth:`current_artifact`; pass ``None`` to
        record the call as unattributed regardless of the open artifact.
        """

        line: dict[str, Any] = {
            "kind": "model",
            "artifact": self._resolve_artifact(artifact),
            "start": float(start),
            "end": float(end),
            "input_tokens": int(input_tokens),
            "output_tokens": int(output_tokens),
        }
        if cached_input_tokens is not None:
            line["cached_input_tokens"] = int(cached_input_tokens)
        if model is not None:
            line["model"] = model
        if text is not None:
            line["text"] = text
        return self._append(line)

    def record_tool_call(
        self,
        *,
        command: str,
        valid: bool,
        termination: str,
        exit_status: int | None,
        cpu_time: float,
        start: float,
        end: float,
        peak_memory_bytes: int | None = None,
        stdout_tail: str | None = None,
        artifact: str | None = _UNSET,
    ) -> int:
        """Append a ``kind: "tool"`` line; returns its ``seq``.  Same ``artifact`` default as model calls."""

        line: dict[str, Any] = {
            "kind": "tool",
            "artifact": self._resolve_artifact(artifact),
            "start": float(start),
            "end": float(end),
            "command": command,
            "valid": bool(valid),
            "termination": termination,
            "exit_status": exit_status,
            "cpu_time": float(cpu_time),
        }
        if peak_memory_bytes is not None:
            line["peak_memory_bytes"] = int(peak_memory_bytes)
        if stdout_tail is not None:
            line["stdout_tail"] = stdout_tail
        return self._append(line)

    # -- running tools -------------------------------------------------------

    def run_tool(
        self,
        command: Sequence[str] | str,
        *,
        timeout: float | None = None,
        cwd: str | Path | None = None,
        env: Mapping[str, str] | None = None,
        stdout_tail_chars: int | None = 2000,
        stdin: str | None = None,
        artifact: str | None = _UNSET,
    ) -> ToolOutcome:
        """Run ``command``, record a tool line, and return what happened.

        A list is executed directly (no shell); a string is executed by
        ``/bin/sh -c``.  The recorded ``command`` is the string, or
        ``shlex.join`` of the list.  The child runs in its own session so a
        timeout kills the whole process group.  ``termination`` is
        ``success`` for exit status 0, ``process_exit`` otherwise, ``timeout``
        when ``timeout`` seconds elapse, ``launch_failure`` when the process
        cannot be started (OSError), and ``malformed`` (with ``valid: false``,
        nothing executed) when ``command`` is empty or neither a list of
        strings nor a string.  ``stdout_tail`` is the last ``stdout_tail_chars``
        characters of stdout; None disables it.  Attribution is resolved
        before the process starts.
        """

        attributed = self._resolve_artifact(artifact)
        recorded, argv, use_shell = _normalize_command(command)
        start = time.time()
        if argv is None:
            end = time.time()
            seq = self.record_tool_call(
                command=recorded, valid=False, termination=TERMINATION_MALFORMED, exit_status=None,
                cpu_time=0.0, start=start, end=end, artifact=attributed,
            )
            return ToolOutcome(seq, attributed, recorded, False, TERMINATION_MALFORMED, None, start, end,
                               0.0, None, "", "", error="malformed command")

        before = resource.getrusage(resource.RUSAGE_CHILDREN) if resource else None
        try:
            proc = subprocess.Popen(
                argv, shell=use_shell, cwd=None if cwd is None else str(cwd), env=None if env is None else dict(env),
                stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
            )
        except OSError as exc:
            end = time.time()
            seq = self.record_tool_call(
                command=recorded, valid=True, termination=TERMINATION_LAUNCH_FAILURE, exit_status=None,
                cpu_time=0.0, start=start, end=end, artifact=attributed,
            )
            return ToolOutcome(seq, attributed, recorded, True, TERMINATION_LAUNCH_FAILURE, None, start, end,
                               0.0, None, "", "", error=f"{type(exc).__name__}: {exc}")

        stdout_bytes, stderr_bytes, exit_status, rusage, timed_out = _drive(proc, stdin, timeout)
        end = time.time()
        cpu_time, peak = _usage(rusage, before)
        stdout = stdout_bytes.decode("utf-8", errors="replace")
        stderr = stderr_bytes.decode("utf-8", errors="replace")
        if timed_out:
            termination = TERMINATION_TIMEOUT
        elif exit_status == 0:
            termination = TERMINATION_SUCCESS
        else:
            termination = TERMINATION_PROCESS_EXIT
        tail = stdout[-stdout_tail_chars:] if stdout_tail_chars else None
        seq = self.record_tool_call(
            command=recorded, valid=True, termination=termination, exit_status=exit_status, cpu_time=cpu_time,
            start=start, end=end, peak_memory_bytes=peak, stdout_tail=tail, artifact=attributed,
        )
        return ToolOutcome(seq, attributed, recorded, True, termination, exit_status, start, end, cpu_time, peak,
                           stdout, stderr, error=f"timeout after {timeout} s" if timed_out else None)


def _normalize_command(command: Any) -> tuple[str, list[str] | str | None, bool]:
    """(recorded string, argv or None when malformed, shell flag)."""

    if isinstance(command, str):
        return command, (command if command.strip() else None), True
    if isinstance(command, (list, tuple)) and command and all(isinstance(part, str) for part in command):
        argv = list(command)
        return shlex.join(argv), argv, False
    if isinstance(command, (list, tuple)):
        return shlex.join(str(part) for part in command), None, False
    return repr(command), None, False


def _pump(stream: IO[bytes], chunks: list[bytes]) -> None:
    try:
        while True:
            chunk = stream.read(65536)
            if not chunk:
                break
            chunks.append(chunk)
    except (OSError, ValueError):
        pass
    finally:
        try:
            stream.close()
        except OSError:
            pass


def _drive(proc: subprocess.Popen, stdin: str | None, timeout: float | None) -> tuple[bytes, bytes, int | None, Any, bool]:
    """Feed stdin, collect output, reap the child with ``os.wait4``; kill the group on timeout.

    Returns (stdout, stderr, exit status, rusage or None, timed_out).  A
    child killed by a signal gets the negative signal number as its exit
    status, as ``subprocess`` reports it.
    """

    out: list[bytes] = []
    err: list[bytes] = []
    readers = [threading.Thread(target=_pump, args=(proc.stdout, out), daemon=True),
               threading.Thread(target=_pump, args=(proc.stderr, err), daemon=True)]
    for reader in readers:
        reader.start()
    if proc.stdin is not None:
        try:
            proc.stdin.write((stdin or "").encode("utf-8"))
        except (BrokenPipeError, OSError):
            pass
        finally:
            try:
                proc.stdin.close()
            except OSError:
                pass

    timed_out = False
    deadline = None if timeout is None else time.monotonic() + timeout
    status, rusage = _reap(proc, blocking=False)
    while status is None:
        if deadline is not None and time.monotonic() >= deadline:
            timed_out = True
            _kill_group(proc)
            status, rusage = _reap(proc, blocking=True)
            break
        time.sleep(_POLL_INTERVAL)
        status, rusage = _reap(proc, blocking=False)
    proc.returncode = status  # keep Popen from re-waiting or warning about an unreaped child
    for reader in readers:
        reader.join(timeout=5.0)
    return b"".join(out), b"".join(err), status, rusage, timed_out


def _kill_group(proc: subprocess.Popen) -> None:
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.kill()
        except OSError:
            pass


def _reap(proc: subprocess.Popen, *, blocking: bool) -> tuple[int | None, Any]:
    """(exit status, rusage) once the child has exited, else (None, None)."""

    if hasattr(os, "wait4"):
        pid, status, rusage = os.wait4(proc.pid, 0 if blocking else os.WNOHANG)
        if pid == 0:
            return None, None
        return os.waitstatus_to_exitcode(status), rusage
    code = proc.wait() if blocking else proc.poll()  # pragma: no cover - non-POSIX
    return code, None


def _usage(rusage: Any, before: Any) -> tuple[float, int | None]:
    """(cpu seconds, peak bytes or None) from the child's rusage, or from the RUSAGE_CHILDREN delta."""

    if rusage is not None:
        return float(rusage.ru_utime + rusage.ru_stime), _maxrss_to_bytes(rusage.ru_maxrss)
    if resource is not None and before is not None:  # pragma: no cover - no wait4
        after = resource.getrusage(resource.RUSAGE_CHILDREN)
        cpu = (after.ru_utime - before.ru_utime) + (after.ru_stime - before.ru_stime)
        return max(0.0, float(cpu)), _maxrss_to_bytes(after.ru_maxrss)
    return 0.0, None  # pragma: no cover - Windows


__all__ = [
    "PackageRecorder",
    "SCHEMA_VERSION",
    "TERMINATION_LAUNCH_FAILURE",
    "TERMINATION_MALFORMED",
    "TERMINATION_PROCESS_EXIT",
    "TERMINATION_SUCCESS",
    "TERMINATION_TIMEOUT",
    "ToolOutcome",
    "open_artifact",
]
