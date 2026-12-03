"""Linux lifetime guardian, executed by the system Python, not Decky's loader."""

import ctypes
import fcntl
import os
import select
import signal
import stat
import subprocess
import sys
import time

_GRACE = 3.0
_POLL = 0.05
_LOCK = ".micyou-server.lock"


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


def _watch(child):
    # The CLI (including its Ctrl+C cleanup) must be able to print even after
    # the backend and its stdout reader die. Relay with bounded buffering;
    # keep draining locally during shutdown instead of closing the CLI pipe.
    output = child.stdout.fileno()
    os.set_blocking(1, False)
    pending = b""
    deadline = None
    while os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is None:
        delay = _POLL if deadline is None else min(_POLL, deadline - time.monotonic())
        if delay <= 0:
            break
        readers = [] if output is None or pending else [output]
        if deadline is None:
            readers.append(0)
        ready, writable, _ = select.select(readers, [1] if pending else [], [], delay)
        stopping = 0 in ready  # The only legal byte was consumed before launching.
        if not stopping and writable:
            try:
                pending = pending[os.write(1, pending):]
            except BlockingIOError:
                pass
            except BrokenPipeError:
                stopping = True
        if stopping:
            # Only the CLI should receive SIGINT; it needs its helpers to
            # finish its own cleanup. It is still our unreaped direct child.
            os.kill(child.pid, signal.SIGINT)
            deadline = time.monotonic() + _GRACE
            pending = b""
        if output is not None and output in ready:
            data = os.read(output, 4096)
            if not data:
                output = None
            elif deadline is None:
                pending = data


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
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.prctl(36, 1, 0, 0, 0) != 0:  # Linux PR_SET_CHILD_SUBREAPER
            raise OSError(ctypes.get_errno(), "Cannot become MicYou child subreaper")
        child = subprocess.Popen(command, start_new_session=True, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            try:
                os.write(2, f"started {child.pid}\n".encode("ascii"))
            except BrokenPipeError:
                pass  # Backend exited during launch; _watch observes EOF.
            _watch(child)
        finally:
            code = _cleanup(child)
            child.stdout.close()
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
