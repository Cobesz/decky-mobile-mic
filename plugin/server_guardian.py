"""Linux lifetime guardian, executed by the system Python, not Decky's loader."""

import contextlib
import ctypes
import fcntl
import os
import select
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

_GRACE = 3.0
_POLL = 0.05
_LOCK = ".micyou-server.lock"

# These are the exact virtual-mic arguments in MicYou v2.2.3's pipewire.rs.
# In particular, its optional speaker-monitor loopback must pass through unchanged.
_CAPTURE = '--capture-props={"node.target": "MicYouVirtualSink", "media.class": "Stream/Input/Audio", "stream.capture.sink": true}'
_PLAYBACK = '--playback-props={"node.name": "MicYouVirtualMic", "node.description": "MicYouVirtualMic", "media.class": "Audio/Source"}'
# Describe this source consistently to clients that show a nickname or media
# name. Keep the node.name used by MicYou for selection and cleanup.
_LABELED = _PLAYBACK.replace('"node.description": "MicYouVirtualMic"',
                             '"node.description": "Decky Mobile Mic", '
                             '"node.nick": "Decky Mobile Mic", "media.name": "Decky Mobile Mic"')


@contextlib.contextmanager
def _audio_label_environment(runtime, env):
    # Apply PipeWire's playback properties at creation, in this child tree only.
    # Do not replace client.conf, apply a global rule, or look up/mutate a node.
    path = env.get("PATH", os.defpath)
    real = shutil.which("pw-loopback", path=path)
    with contextlib.ExitStack() as stack:
        try:
            if (real and os.pathsep not in runtime and
                    not os.statvfs(runtime).f_flag & getattr(os, "ST_NOEXEC", 0)):
                directory = stack.enter_context(tempfile.TemporaryDirectory(prefix=".audio-label-", dir=runtime))
                helper = Path(directory) / "pw-loopback"
                quote = shlex.quote
                helper.write_text(
                    '#!/bin/sh\n'
                    f'if [ "$#" -eq 2 ] && [ "$1" = {quote(_CAPTURE)} ] && [ "$2" = {quote(_PLAYBACK)} ]; then\n'
                    f'    set -- "$1" {quote(_LABELED)}\n'
                    'fi\n'
                    f'exec {quote(os.path.abspath(real))} "$@"\n', encoding="utf-8",
                )
                helper.chmod(0o700)
                env = {**env, "PATH": directory + os.pathsep + path}
        except OSError:
            pass  # The display label is optional; preserve upstream audio startup.
        yield env


def _take_lock(runtime, device, inode):
    directory = os.open(runtime, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(directory)
        if (info.st_uid != os.getuid() or (info.st_dev, info.st_ino) != (device, inode)
                or info.st_mode & 0o022):
            raise PermissionError("Unsafe MicYou runtime directory")
        fd = os.open(_LOCK, os.O_RDONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
                     0o600, dir_fd=directory)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1):
                raise PermissionError("Unsafe MicYou server lock")
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BaseException:
            os.close(fd)
            raise
        return fd
    finally:
        os.close(directory)


def _watch(child, drain_fd):
    # The CLI's stdout is the backend's pipe, so this guardian can die without
    # breaking it. Keep a duplicate read end and consume it only while
    # stopping: that lets MicYou print its cleanup path if the backend dies.
    if drain_fd is not None:
        os.set_blocking(drain_fd, False)
    deadline = None
    while os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is None:
        delay = _POLL if deadline is None else min(_POLL, deadline - time.monotonic())
        if delay <= 0:
            break
        readers = []
        if deadline is None:
            readers.append(0)
        elif drain_fd is not None:
            readers.append(drain_fd)
        ready, _, _ = select.select(readers, [], [], delay)
        if drain_fd is not None and drain_fd in ready:
            try:
                while True:
                    chunk = os.read(drain_fd, 4096)
                    if not chunk:
                        drain_fd = None  # EOF must not stay select-ready.
                        break
            except BlockingIOError:
                pass
        if deadline is None and 0 in ready:  # The only legal byte was consumed before launching.
            # Only the CLI should receive SIGINT; it needs its helpers to
            # finish its own cleanup. It is still our unreaped direct child.
            os.kill(child.pid, signal.SIGINT)
            deadline = time.monotonic() + _GRACE


def _cleanup(child):
    # Keep the session/group leader unreaped until after the last group
    # signal, so its PGID cannot be recycled into an unrelated group.
    try:
        os.killpg(child.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    code = child.wait()
    # As a subreaper we adopt the group's orphans. Retain the lock until
    # the group has actually exited (not just until SIGKILL was sent).
    while True:
        try:
            os.waitpid(-child.pid, 0)
        except ChildProcessError:
            break
    return code if code >= 0 else 128 - code


def _run(runtime, device, inode, command):
    # The CLOEXEC runtime lock is never inherited by the CLI and is never
    # unlinked: already-open waiters must continue to refer to the same inode.
    try:
        lock = _take_lock(runtime, device, inode)
    except BlockingIOError:
        os.write(2, b"busy\n")
        return 1
    try:
        if os.read(0, 1) != b"S" or select.select([0], [], [], 0)[0]:
            return 1  # Closed/cancelled before launch.
        write_fd = int(os.environ.pop("DECKY_MICYOU_STDOUT_FD", "-1"))
        drain_fd = int(os.environ.pop("DECKY_MICYOU_DRAIN_FD", "-1"))
        try:
            output = write_fd if write_fd >= 0 and os.fstat(write_fd).st_mode else subprocess.DEVNULL
        except OSError:
            output = subprocess.DEVNULL
        try:
            drain = drain_fd if drain_fd >= 0 and os.fstat(drain_fd).st_mode else None
        except OSError:
            drain = None
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.prctl(36, 1, 0, 0, 0) != 0:  # Linux PR_SET_CHILD_SUBREAPER
            raise OSError(ctypes.get_errno(), "Cannot become MicYou child subreaper")
        parent = os.getpid()

        def _follow_parent():
            # PR_SET_PDEATHSIG is inherited across exec. SIGINT lets MicYou
            # restore audio and remove its sink; the backend reaps helpers
            # that outlive a guardian killed before that cleanup completes.
            if (libc.prctl(1, signal.SIGINT, 0, 0, 0) != 0  # PR_SET_PDEATHSIG
                    or os.getppid() != parent):
                os._exit(1)

        with _audio_label_environment(runtime, os.environ) as env:
            child = subprocess.Popen(command, start_new_session=True, stdin=subprocess.DEVNULL,
                                     stdout=output, stderr=subprocess.DEVNULL, env=env,
                                     preexec_fn=_follow_parent)
            if output is not subprocess.DEVNULL and write_fd >= 0:
                os.close(write_fd)
            try:
                try:
                    os.write(2, f"started {child.pid}\n".encode("ascii"))
                except BrokenPipeError:
                    pass  # Backend exited during launch; _watch observes EOF.
                _watch(child, drain)
            finally:
                code = _cleanup(child)
                if drain is not None and drain_fd >= 0:
                    os.close(drain_fd)
        return code
    finally:
        os.close(lock)


if __name__ == "__main__":
    try:
        sys.exit(_run(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4:]))
    except OSError:
        # stderr is a private startup protocol; don't emit path details or
        # imply CLI success on guardian setup/exec failures.
        try:
            os.write(2, b"failed\n")
        except BrokenPipeError:
            pass
        sys.exit(1)
