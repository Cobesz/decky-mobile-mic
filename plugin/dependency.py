"""Provision the pinned MicYou CLI from an official AppImage, without running it.

Only the verified AppImage runtime is executed, with --appimage-extract. This
is not an OS sandbox, and the digest is a release pin, not a publisher signature.
"""

import contextlib
import fcntl
import hashlib
import hmac
import json
import os
import platform
import re
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit


_RELEASE = "https://github.com/MicYou-Dev/MicYou/releases/download/"
_ASSET_HOSTS = {"release-assets.githubusercontent.com", "objects.githubusercontent.com"}
_RELEASE_URL = re.compile(re.escape(_RELEASE) + r"v([0-9]+\.[0-9]+\.[0-9]+)/MicYou-Linux-\1\.AppImage")
_SHA = re.compile(r"[a-f0-9]{64}")
_SUFFIX = re.compile(r"[a-f0-9]{32}")
_GENERATION = re.compile(r"install-[a-f0-9]{64}-[a-f0-9]{32}")
_MAX_GENERATIONS = 8
_ASSET_PATH = re.compile(r"/github-production-release-asset(?:-[a-f0-9]+)?/[a-zA-Z0-9/-]+")
_PATTERNS = ("usr/bin/micyou-cli", "usr/lib/micyou/resources/*")
_FILES = (
    "usr/bin/micyou-cli",
    "usr/lib/micyou/resources/LICENSE-PureVox.txt",
    "usr/lib/micyou/resources/LICENSE-AEC7.txt",
    "usr/lib/micyou/resources/LICENSE-SteamAudio.txt",
    "usr/lib/micyou/resources/alsa/micyou-pipewire.conf",
)
_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_READ = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
_NEW = os.O_WRONLY | os.O_NOFOLLOW | os.O_CREAT | os.O_EXCL
_CHUNK = 256 * 1024
_ARTIFACT_LIMIT = 256 * 1024**2
_FILE_LIMIT = 64 * 1024**2
_RESERVE = 32 * 1024**2
_IMAGE = "upstream.AppImage"
_DOWNLOAD_TIMEOUT = 240
_EXTRACT_TIMEOUT = 60
_LOCK_TIMEOUT = _DOWNLOAD_TIMEOUT + 2 * _EXTRACT_TIMEOUT + 30
_ENV = {"LANG": "C", "LC_ALL": "C", "HOME": ".", "TMPDIR": "."}
_SYSTEM_PYTHON = "/usr/bin/python3"
_ELF_LOADER = "/lib64/ld-linux-x86-64.so.2"  # PT_INTERP of the pinned CLI
_NEEDED_LIBRARIES = (b"libasound.so.2", b"libgcc_s.so.1", b"libm.so.6", b"libc.so.6")
_PROBE_TIMEOUT = 2  # Per probe; cancellation is checked between probes.


class DependencyError(RuntimeError):
    def __init__(self, message, *, retryable=True):
        super().__init__(message)
        self.retryable = retryable


class _CorruptIndex(DependencyError):
    pass


def _cancel(cancelled):
    if cancelled is not None and cancelled.is_set():
        raise DependencyError("MicYou setup was cancelled.")


def _unsupported(message):
    return DependencyError(message, retryable=False)


def _check_host():
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        raise _unsupported("MicYou requires x86-64 Linux.")
    if os.getuid() == 0 or os.getuid() != os.geteuid() or os.getgid() != os.getegid():
        raise _unsupported("MicYou setup must run as the unprivileged Decky plugin user, never as root.")
    try:
        libc = os.confstr("CS_GNU_LIBC_VERSION") or ""
    except (OSError, ValueError):
        libc = ""
    match = re.fullmatch(r"glibc ([0-9]+)\.([0-9]+)(?:\.[0-9]+)?", libc)
    if not match or tuple(map(int, match.groups())) < (2, 43):
        raise _unsupported("MicYou needs glibc 2.43 or newer. Update SteamOS/Bazzite before retrying.")
    if sys.version_info < (3, 11):
        raise _unsupported("MicYou setup needs Decky Loader with Python 3.11 or newer. Update Decky Loader.")


def native_loader_environment(inherited):
    """Use the same library search path for preflight and the server."""
    env = dict(inherited)
    original = env.get("LD_LIBRARY_PATH_ORIG")
    path = original if getattr(sys, "frozen", False) else env.get("LD_LIBRARY_PATH")
    # Do not let loader debugging, preloads or audit hooks change what is
    # checked (or run code when the loader is only asked to list libraries).
    for key in tuple(env):
        if key.startswith("LD_") or key == "GLIBC_TUNABLES":
            del env[key]
    if path:
        env["LD_LIBRARY_PATH"] = path
    env.setdefault("HOME", str(Path.home()))
    return env


def pipewire_child_environment(inherited, uid, runtime_root="/run/user"):
    """Return an environment with a validated per-user PipeWire runtime dir."""
    env = dict(inherited)
    path = Path(env.get("XDG_RUNTIME_DIR") or Path(runtime_root) / str(uid))
    if not path.is_absolute():
        raise RuntimeError("Invalid XDG_RUNTIME_DIR: path must be absolute")
    try:
        info = path.stat()
    except OSError as exc:
        raise RuntimeError("PipeWire runtime directory unavailable") from exc
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != uid or stat.S_IMODE(info.st_mode) != 0o700:
        raise RuntimeError(f"Invalid PipeWire runtime directory: expected directory owned by UID {uid} with mode 0700")
    env["XDG_RUNTIME_DIR"] = str(path)
    return env


def _probe(argv, env, cancelled, error):
    _cancel(cancelled)
    try:
        result = subprocess.run(argv, env={**env, "LC_ALL": "C"}, timeout=_PROBE_TIMEOUT,
                                stdin=subprocess.DEVNULL, capture_output=True, check=False)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        _cancel(cancelled)
        raise error from exc
    _cancel(cancelled)
    return result


def _check_native_runtime(root, cancelled=None):
    env = native_loader_environment(os.environ)
    installation = DependencyError("The pinned MicYou CLI could not be loaded from its verified installation. Retry setup.")
    if not os.access(_ELF_LOADER, os.X_OK):
        raise _unsupported("The host lacks the x86-64 glibc loader required by MicYou.")
    # --list maps the verified ELF and resolves DT_NEEDED / symbol versions;
    # unlike running the CLI (even --version), it does not enter MicYou code.
    result = _probe([_ELF_LOADER, "--list", str(root / "bin/micyou-cli")], env, cancelled, installation)
    diagnostics = result.stderr + result.stdout
    if re.search(rb"version [^\n]*GLIBC_[^\n]*not found", diagnostics):
        raise _unsupported("The host glibc loader cannot satisfy the pinned MicYou CLI's GLIBC symbol versions.")
    missing = re.search(rb"(?:error while loading shared libraries: ([\w.+-]+):|"
                        rb"^\s*([\w.+-]+)\s+=>\s+not found\s*$)", diagnostics, re.M)
    missing_name = (missing[1] or missing[2]) if missing else b""
    if b".so" in missing_name:
        soname = missing_name.decode("ascii")
        raise DependencyError(f"Required MicYou runtime library is unavailable: {soname}. Check the host runtime and retry.")
    if re.search(rb"version [^\n]*not found|undefined symbol:", diagnostics):
        raise DependencyError("A required MicYou runtime library has an incompatible ABI. Check the host runtime and retry.")
    # --list can return zero even on a version error; require a clean,
    # recognizable listing, not just success status.
    loaded = set(re.findall(rb"^\s*([^\s]+)\s+=>\s+/", result.stdout, re.M))
    if result.returncode or result.stderr.strip() or not set(_NEEDED_LIBRARIES).issubset(loaded):
        raise installation

    alsa = DependencyError("The ALSA PipeWire runtime modules (PCM and control) could not be loaded. Check the host runtime and retry.")
    result = _probe([_SYSTEM_PYTHON, "-I", "-S", "-B", str(Path(__file__).resolve()), "probe-alsa"], env, cancelled, alsa)
    if result.returncode:
        raise alsa

    tools = {}
    for name in ("pw-cli", "pw-loopback"):
        unavailable = DependencyError(f"Required PipeWire runtime tool is unavailable: {name}. Check the host runtime and retry.")
        path = shutil.which(name, path=env.get("PATH", os.defpath))
        if not path or _probe([path, "--version"], env, cancelled, unavailable).returncode:
            raise unavailable
        tools[name] = path

    session = DependencyError("The Decky user cannot reach its PipeWire session. Return to the SteamOS/Bazzite user session and retry.")
    try:
        env = pipewire_child_environment(env, os.getuid())
    except RuntimeError as exc:
        raise session from exc
    # pw-cli reserves "internal" for its own local instance, not the user daemon.
    if env.get("PIPEWIRE_REMOTE") == "internal":
        raise session
    # Read only: query the remote Core, without creating nodes, streams or
    # loopbacks. Exit status alone need not mean the requested object exists.
    result = _probe([tools["pw-cli"], "info", "0"], env, cancelled, session)
    if result.returncode or not re.search(rb"^\s*type: PipeWire:Interface:Core/[0-9]+\s*$", result.stdout, re.M):
        raise session


def _probe_alsa_modules():
    # The system libasound resolves its compiled-in module directory (or
    # ALSA_PLUGIN_DIR) itself. Load/resolve modules, never open a PCM or mixer.
    import ctypes

    alsa = ctypes.CDLL("libasound.so.2")
    alsa.snd_dlopen.argtypes = ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t
    alsa.snd_dlopen.restype = ctypes.c_void_p
    alsa.snd_dlsym.argtypes = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p
    alsa.snd_dlsym.restype = ctypes.c_void_p
    alsa.snd_dlclose.argtypes = (ctypes.c_void_p,)
    for kind, version in ((b"pcm", b"_dlsym_pcm_001"), (b"ctl", b"_dlsym_control_001")):
        handle = alsa.snd_dlopen(b"libasound_module_" + kind + b"_pipewire.so", os.RTLD_NOW, None, 0)
        if not handle:
            return False
        try:
            if not alsa.snd_dlsym(handle, b"_snd_" + kind + b"_pipewire_open", version):
                return False
        finally:
            alsa.snd_dlclose(handle)
    return True


@contextlib.contextmanager
def _fd(name, flags, mode=0o600, *, parent=None):
    fd = os.open(name, flags, mode, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


def _private(info, mode):
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != mode:
        raise DependencyError("MicYou cache ownership or permissions are unsafe.")


@contextlib.contextmanager
def _absolute_dir(path):
    # Walk without symlinks. A root-owned sticky ancestor such as /tmp is OK;
    # each non-sticky ancestor must be protected from other unprivileged users.
    if not path.is_absolute() or path.anchor != "/" or ".." in path.parts:
        raise _unsupported("MicYou requires an absolute, safe Decky runtime directory.")
    with contextlib.ExitStack() as stack:
        directory = stack.enter_context(_fd("/", _DIR))
        for part in path.parts[1:]:
            directory = stack.enter_context(_fd(part, _DIR, parent=directory))
            info = os.fstat(directory)
            if info.st_uid not in (0, os.getuid()) or (
                info.st_mode & 0o022 and not (info.st_uid == 0 and info.st_mode & stat.S_ISVTX)
            ):
                raise DependencyError("MicYou runtime has an unsafe parent directory.")
        yield directory


def _mkdir(parent, name):
    os.mkdir(name, 0o700, dir_fd=parent)


@contextlib.contextmanager
def _directory(parent, name, private=True):
    with _fd(name, _DIR, parent=parent) as directory:
        if private:
            _private(os.fstat(directory), 0o700)
        yield directory


def _regular(fd, size=None, mode=None):
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid():
        raise DependencyError("MicYou cache contains an unsafe file.")
    if mode is not None:
        _private(info, mode)
    if size is not None and info.st_size != size:
        raise DependencyError("MicYou file size did not match the pinned release.")
    return info


def _verify(fd, size, digest, cancelled, destination=None, mode=None):
    before = _regular(fd, size, mode)
    hasher = hashlib.sha256()
    remaining = size
    with os.fdopen(os.dup(fd), "rb") as source:
        while remaining:
            _cancel(cancelled)
            block = source.read(min(_CHUNK, remaining))
            if not block:
                break
            remaining -= len(block)
            hasher.update(block)
            if destination is not None:
                destination.write(block)
        after = _regular(fd, size, mode)
        if (remaining or source.read(1) or not hmac.compare_digest(hasher.hexdigest(), digest)
                or (before.st_mtime_ns, before.st_ctime_ns) != (after.st_mtime_ns, after.st_ctime_ns)):
            raise DependencyError("MicYou file SHA-256 did not match the pinned release.")


def _verify_image(fd, pin, cancelled):
    header = os.pread(fd, 64, 0)
    # ELF64 little endian v1, AppImage Type 2, ET_EXEC or ET_DYN, EM_X86_64.
    if (len(header) != 64 or header[:7] != b"\x7fELF\x02\x01\x01"
            or header[8:11] != b"AI\x02" or header[16:18] not in (b"\x02\0", b"\x03\0")
            or header[18:24] != b"\x3e\0\x01\0\0\0" or header[52:54] != b"\x40\0"):
        raise DependencyError("MicYou download is not an x86-64 Type 2 AppImage.")
    _verify(fd, *pin, cancelled, mode=0o600)


def _entry(spec, limit):
    size, digest = spec["bytes"], spec["sha256"]
    if type(size) is not int or not 0 < size <= limit or not _SHA.fullmatch(digest):
        raise ValueError("Invalid lock entry")
    return size, digest


def _unique_pairs(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("Duplicate lock key")
        obj[key] = value
    return obj


def _load_lock(path):
    try:
        # The lock is trusted plugin code/data but must not be a symlink.
        with _fd(path, _READ) as fd:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size < 32 * 1024:
                raise ValueError("Invalid lock size")
            with os.fdopen(os.dup(fd), "rb") as source:
                lock = json.loads(source.read(32 * 1024), object_pairs_hook=_unique_pairs)
        if type(lock["schemaVersion"]) is not int or lock["schemaVersion"] != 1:
            raise ValueError("Unknown lock schema")
        image = lock["appImageArtifact"]
        entries = lock["appImageExtractedFiles"]
        if not _RELEASE_URL.fullmatch(image["url"]) or set(entries) != set(_FILES):
            raise ValueError("Unexpected artifact URL or extraction entries")
        return image["url"], _entry(image, _ARTIFACT_LIMIT), {
            name: _entry(entries[name], _FILE_LIMIT) for name in _FILES
        }
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise _unsupported("The MicYou AppImage lock is invalid. Reinstall Decky Mobile Mic.") from exc


def _validated_url(url, redirect=False):
    if not url.isascii() or any(ord(char) <= 32 or ord(char) == 127 for char in url) or "\\" in url or "#" in url:
        raise ValueError("Unsafe URL characters")
    parsed = urlsplit(url)
    if parsed.scheme != "https" or (
        redirect and (parsed.netloc not in _ASSET_HOSTS or not _ASSET_PATH.fullmatch(parsed.path)
                      or not parsed.query)
    ) or (not redirect and not _RELEASE_URL.fullmatch(url)):
        raise ValueError("Unexpected download endpoint")
    return parsed


def _download_into(directory, url, expected_size):
    # No proxies, cookies, credentials, inherited TLS overrides, automatic
    # redirects or decoding. The supervising process enforces wall time even
    # during DNS, connect, TLS and slow-header/body reads.
    import http.client
    import ssl

    context = ssl.create_default_context()
    for hop in range(4):
        parsed = _validated_url(url, bool(hop))
        target = parsed.path + ("?" + parsed.query if parsed.query else "")
        conn = http.client.HTTPSConnection(parsed.netloc, timeout=10, context=context)
        try:
            conn.request("GET", target, headers={"Accept-Encoding": "identity"})
            with conn.getresponse() as response:
                if response.status in (301, 302, 303, 307, 308):
                    locations = response.headers.get_all("Location", [])
                    if len(locations) != 1:
                        raise ValueError("Ambiguous redirect")
                    url = locations[0]
                    continue
                if response.status != 200 or response.headers.get_all("Content-Encoding", []) not in ([], ["identity"]):
                    raise ValueError("Unexpected download response")
                lengths = response.headers.get_all("Content-Length", [])
                transfer = response.headers.get_all("Transfer-Encoding", [])
                if (lengths and lengths != [str(expected_size)]) or transfer not in ([], ["chunked"]) or (lengths and transfer):
                    raise ValueError("Unexpected download length or framing")
                with _fd(_IMAGE, _NEW, parent=directory) as fd, os.fdopen(os.dup(fd), "wb") as out:
                    remaining = expected_size
                    while remaining:
                        block = response.read1(min(_CHUNK, remaining))
                        if not block:
                            raise ValueError("Truncated download")
                        out.write(block)
                        remaining -= len(block)
                    if response.read1(1):
                        raise ValueError("Oversized download")
                    out.flush()
                    os.fsync(fd)
                return
        finally:
            conn.close()
    raise ValueError("Too many redirects")


def _run_worker(args, work, extra, cancelled, timeout, failure):
    _cancel(cancelled)
    deadline = time.monotonic() + timeout
    # Decky may be frozen: sys.executable can be PluginLoader, not Python.
    # Use the OS interpreter, never a search-path or user-supplied executable.
    command = [_SYSTEM_PYTHON, "-I", "-S", "-B", str(Path(__file__).resolve()), str(os.getpid()), *args]
    try:
        process = subprocess.Popen(command, cwd=f"/proc/self/fd/{work}", env=_ENV,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   pass_fds=(work, *extra), start_new_session=True, umask=0o077)
    except FileNotFoundError as exc:
        raise _unsupported("MicYou setup needs the operating system's /usr/bin/python3 and procfs.") from exc
    with process as proc:
        try:
            while True:
                _cancel(cancelled)
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise DependencyError(f"{failure} Timed out.")
                try:
                    result = proc.wait(timeout=min(remaining, 0.1))
                except subprocess.TimeoutExpired:
                    continue
                _cancel(cancelled)
                if result != 0:
                    raise DependencyError(failure)
                return
        finally:
            if proc.poll() is None:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGKILL)


def _worker_limits(parent, extracting):
    # Do this in a fresh trusted interpreter, not a preexec_fn in threaded Decky.
    import ctypes
    import resource

    libc = ctypes.CDLL(None, use_errno=True)
    if (os.getuid() == 0 or os.getuid() != os.geteuid() or os.getgid() != os.getegid()
            or libc.prctl(1, signal.SIGKILL, 0, 0, 0) != 0 or os.getppid() != parent
            or libc.prctl(38, 1, 0, 0, 0) != 0):  # PR_SET_PDEATHSIG, PR_SET_NO_NEW_PRIVS
        raise OSError("Could not constrain worker privileges")
    with open("/proc/self/status", encoding="ascii") as status:
        caps = {line.split(":")[0]: int(line.split(":")[1], 16) for line in status
                if line.startswith(("CapEff:", "CapPrm:", "CapAmb:"))}
    if caps != {"CapEff": 0, "CapPrm": 0, "CapAmb": 0}:
        raise OSError("Unexpected worker capabilities")
    for key, value in ((resource.RLIMIT_CORE, 0), (resource.RLIMIT_NOFILE, 64),
                       (resource.RLIMIT_AS, 1024**3), (resource.RLIMIT_CPU, 55),
                       (resource.RLIMIT_FSIZE, _FILE_LIMIT if extracting else _ARTIFACT_LIMIT)):
        _, hard = resource.getrlimit(key)
        cap = value if hard == resource.RLIM_INFINITY else min(hard, value)
        resource.setrlimit(key, (cap, cap))


def _worker(parent, kind, *args):
    _worker_limits(int(parent), kind == "extract")
    if kind == "download":
        work, url, size = args
        _download_into(int(work), url, int(size))
    elif kind == "extract":
        work, image_fd, pattern = args
        if pattern not in _PATTERNS:
            raise ValueError("Unapproved extraction pattern")
        os.close(int(work))
        os.set_inheritable(int(image_fd), False)
        # Execute the exact verified inode, not a new lookup of a mutable name.
        image = f"/proc/self/fd/{int(image_fd)}"
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
        os.execve(image, [image, "--appimage-extract", pattern], _ENV)
    else:
        raise ValueError("Unknown worker mode")


def _tree(entries):
    tree = {}
    for name in entries:
        parent = tree
        parts = name.split("/")
        for part in parts[:-1]:
            parent = parent.setdefault(part, {})
        parent[parts[-1]] = name
    return tree


def _walk(source, tree, entries, cancelled, *, target=None):
    # Source is either the read-only verified cache, or newly extracted output.
    # Copy only the allowlisted regular files into a new private tree.
    _cancel(cancelled)
    # Btrfs can give a handle opened while empty a stale first directory
    # listing after child creation. Refresh relative to the trusted inode,
    # never via an untrusted pathname, and retain every layout/hash check.
    with _fd(".", _DIR, parent=source) as listing:
        if not os.path.samestat(os.fstat(source), os.fstat(listing)):
            raise DependencyError("MicYou directory changed during verification.")
        names = os.listdir(listing)
    if set(names) != set(tree):
        raise DependencyError("MicYou file layout did not match the pinned release.")
    for name, child in tree.items():
        if isinstance(child, dict):
            with _directory(source, name, private=target is None) as sub:
                if target is None:
                    _walk(sub, child, entries, cancelled)
                else:
                    if os.fstat(sub).st_uid != os.getuid():
                        raise DependencyError("MicYou extraction directory has an unexpected owner.")
                    _mkdir(target, name)
                    with _directory(target, name) as out:
                        _walk(sub, child, entries, cancelled, target=out)
                        os.fsync(out)
            continue
        mode = 0o700 if name == "micyou-cli" else 0o600
        with _fd(name, _READ, parent=source) as fd:
            if target is None:
                _verify(fd, *entries[child], cancelled, mode=mode)
            else:
                with _fd(name, _NEW, parent=target) as out, os.fdopen(os.dup(out), "wb") as dest:
                    _verify(fd, *entries[child], cancelled, destination=dest)
                    dest.flush()
                    os.fchmod(out, mode)
                    os.fsync(out)


class DependencyManager:
    def __init__(self, runtime_dir: Path, lock_path: Path):
        self.runtime_dir = Path(runtime_dir)
        if not self.runtime_dir.is_absolute() or ".." in self.runtime_dir.parts or self.runtime_dir == self.runtime_dir.parent:
            raise _unsupported("Decky did not provide a safe MicYou runtime directory.")
        self.url, self.image, files = _load_lock(lock_path)
        self.files = {name.removeprefix("usr/"): spec for name, spec in files.items()}
        self.tree = _tree(self.files)
        self.prefix = "install-" + self.image[1] + "-"
        self.index = "active-" + self.image[1]

    @contextlib.contextmanager
    def _cache(self, create=False):
        with _absolute_dir(self.runtime_dir.parent) as parent:
            info = os.fstat(parent)
            if info.st_uid != os.getuid() or info.st_mode & 0o022:
                raise DependencyError("Decky's MicYou runtime parent must be owned and not group/world writable.")
            if create:
                with contextlib.suppress(FileExistsError):
                    _mkdir(parent, self.runtime_dir.name)
            with _directory(parent, self.runtime_dir.name) as cache:
                if os.fstatvfs(cache).f_flag & getattr(os, "ST_NOEXEC", 8):
                    raise _unsupported("Decky's MicYou runtime directory is on a no-execute filesystem.")
                yield cache

    @contextlib.contextmanager
    def _lock(self, cache, cancelled):
        with _fd(".setup-lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
                 parent=cache) as lock:
            _regular(lock, size=0, mode=0o600)
            deadline = time.monotonic() + _LOCK_TIMEOUT
            while True:
                _cancel(cancelled)
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise DependencyError("Another MicYou setup did not finish in time.")
                    cancelled.wait(0.1)
            yield

    def _selected(self, cache):
        with _fd(self.index, _READ, parent=cache) as fd:
            if _regular(fd, mode=0o600).st_size != 32:
                raise _CorruptIndex("The MicYou cache index is invalid.")
            suffix = os.read(fd, 33).decode("ascii", errors="replace")
            if not _SUFFIX.fullmatch(suffix):
                raise _CorruptIndex("The MicYou cache index is invalid.")
            return self.prefix + suffix

    def _verified(self, cache, selected, cancelled=None):
        with _directory(cache, selected) as installed:
            _walk(installed, self.tree, self.files, cancelled)
            # Refuse to hand out a path if a directory was replaced during I/O.
            with self._cache() as current, _directory(current, selected) as again:
                if not os.path.samestat(os.fstat(cache), os.fstat(current)) or not os.path.samestat(os.fstat(installed), os.fstat(again)):
                    raise DependencyError("The MicYou cache directory changed during verification.")
        return self.runtime_dir / selected

    def verified_root(self):
        """Rehash and preflight; never download, repair or mutate the installation."""
        _check_host()
        try:
            with self._cache() as cache:
                root = self._verified(cache, self._selected(cache))
        except OSError as exc:
            raise DependencyError("The verified MicYou cache is unavailable. Retry setup.") from exc
        _check_native_runtime(root)
        return root

    def _remove_stage(self, cache, name):
        if not shutil.rmtree.avoids_symlink_attacks:
            raise _unsupported("This Python build cannot safely clean MicYou setup files.")
        with _directory(cache, name):
            pass
        shutil.rmtree(name, dir_fd=cache)

    def _clean_interrupted(self, cache):
        for name in os.listdir(cache):
            # Never collect installed generations: a different plugin process
            # may still be serving from one. Uninstall owns that cleanup.
            if name.startswith(".stage-") and _SUFFIX.fullmatch(name[7:]):
                self._remove_stage(cache, name)

    def _download(self, work, cancelled):
        _run_worker(["download", str(work), self.url, str(self.image[0])], work, (), cancelled,
                    _DOWNLOAD_TIMEOUT, "Could not download the pinned MicYou AppImage from GitHub.")

    def _extract(self, work, image_fd, cancelled):
        for pattern in _PATTERNS:
            _run_worker(["extract", str(work), str(image_fd), pattern], work, (image_fd,), cancelled,
                        _EXTRACT_TIMEOUT, "Could not extract the verified MicYou AppImage.")

    def _install(self, cache, report, cancelled):
        expanded = sum(size for size, _ in self.files.values())
        usage = os.fstatvfs(cache)
        if usage.f_bavail * usage.f_frsize < self.image[0] + 2 * expanded + _RESERVE:
            raise DependencyError("Not enough free space in Decky's runtime directory for MicYou setup.")
        suffix = secrets.token_hex(16)
        stage = ".stage-" + suffix
        generation = self.prefix + suffix
        _mkdir(cache, stage)
        try:
            with _directory(cache, stage) as work:
                report("downloading")
                self._download(work, cancelled)
                report("verifying")
                with _fd(_IMAGE, _READ, parent=work) as image:
                    _verify_image(image, self.image, cancelled)
                    _cancel(cancelled)
                    os.fchmod(image, 0o500)
                    report("installing")
                    self._extract(work, image, cancelled)
                _mkdir(work, "publish")
                with _directory(work, "squashfs-root", private=False) as root:
                    if set(os.listdir(root)) != {"usr"} or os.fstat(root).st_uid != os.getuid():
                        raise DependencyError("MicYou extraction contained unexpected files.")
                    with _directory(root, "usr", private=False) as usr, _directory(work, "publish") as publish:
                        if os.fstat(usr).st_uid != os.getuid():
                            raise DependencyError("MicYou extraction directory has an unexpected owner.")
                        _walk(usr, self.tree, self.files, cancelled, target=publish)
                        _walk(publish, self.tree, self.files, cancelled)
                        os.fsync(publish)
                with _fd("index", _NEW, parent=work) as index:
                    if os.write(index, suffix.encode("ascii")) != 32:
                        raise OSError("Short index write")
                    os.fsync(index)
                _cancel(cancelled)
                # The small regular index is the single atomic activation
                # point. Retain every previously published generation because
                # another backend may still be serving from it.
                os.mkdir(generation, 0o700, dir_fd=cache)
                activated = False
                try:
                    os.rename("publish", generation, src_dir_fd=work, dst_dir_fd=cache)
                    result = self._verified(cache, generation, cancelled)
                    os.fsync(cache)
                    _cancel(cancelled)
                    os.replace("index", self.index, src_dir_fd=work, dst_dir_fd=cache)
                    activated = True
                    os.fsync(cache)
                    return result
                finally:
                    if not activated:
                        self._remove_stage(cache, generation)
        finally:
            self._remove_stage(cache, stage)

    def ensure(self, report, cancelled):
        """Return a verified installed root, installing only when needed."""
        report("preparing")
        _check_host()
        _cancel(cancelled)
        if not shutil.rmtree.avoids_symlink_attacks:
            raise _unsupported("This Python build cannot safely clean MicYou setup files.")
        try:
            with self._cache(create=True) as cache, self._lock(cache, cancelled):
                self._clean_interrupted(cache)
                try:
                    selected = self._selected(cache)
                except (FileNotFoundError, _CorruptIndex):
                    # Repair malformed contents in a safe regular index; fail
                    # closed for symlinks, hardlinks, and unsafe permissions.
                    root = None
                else:
                    report("verifying")
                    try:
                        root = self._verified(cache, selected, cancelled)
                    except (DependencyError, OSError):
                        _cancel(cancelled)
                        root = None
                if root is None:
                    if sum(bool(_GENERATION.fullmatch(name)) for name in os.listdir(cache)) >= _MAX_GENERATIONS:
                        raise _unsupported("The MicYou cache is full of retained installations. Reinstall Decky Mobile Mic to clear it safely.")
                    root = self._install(cache, report, cancelled)
        except OSError as exc:
            raise DependencyError("MicYou setup could not safely read or write Decky's cache. Check permissions and free space, then retry.") from exc
        # A host/session failure is not cache corruption. Keep the verified
        # generation so a retry never downloads again solely for this error.
        _check_native_runtime(root, cancelled)
        return root


if __name__ == "__main__":
    if sys.argv[1:] == ["probe-alsa"]:
        sys.exit(0 if _probe_alsa_modules() else 1)
    _worker(*sys.argv[1:])
