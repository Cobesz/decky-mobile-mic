"""Provision and supervise the pinned MicYou CLI without running it during setup."""
import asyncio
import json
import logging
import os
import re
import shutil
import socket
import stat
import sys
import tempfile
import threading
import time
from pathlib import Path

if __package__:
    from .dependency import DependencyError, DependencyManager, native_loader_environment, pipewire_child_environment
else:
    from _micyou_decky_dependency import DependencyError, DependencyManager, native_loader_environment, pipewire_child_environment


_LOG = logging.getLogger(__name__)
_LOCK_PATH = Path(__file__).resolve().parents[1] / "upstream" / "artifact-lock.json"
_DEPENDENCY_DIR = "micyou-dependency"


class DependencyLifecycle:
    PHASES = {"preparing", "downloading", "verifying", "installing"}

    def __init__(self):
        self.phase = "preparing"
        self.error = None
        self.retryable = False
        self.closed = False
        self.manager = None
        self.runtime_dir = None
        self.runtime_identity = None
        self.task = None
        self.cancelled = threading.Event()
        runtime = Path(os.environ.get("DECKY_PLUGIN_RUNTIME_DIR", ""))
        if not runtime.is_absolute() or ".." in runtime.parts or runtime == runtime.parent:
            self._fail("Decky did not provide a valid plugin runtime directory. Update or reinstall Decky Mobile Mic.")
            return
        try:
            # Decky creates this directory for the host user. Only our private
            # child directory is passed to the manager or removed at uninstall.
            info = runtime.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
                raise OSError("Expected a real directory owned by the Decky plugin user")
            runtime = runtime.resolve(strict=True)
            for var in ("DECKY_PLUGIN_SETTINGS_DIR", "DECKY_PLUGIN_DIR", "DECKY_PLUGIN_LOG_DIR"):
                if path := os.environ.get(var):
                    other = Path(path).resolve()
                    if runtime.is_relative_to(other) or other.is_relative_to(runtime):
                        raise OSError("Decky runtime overlaps another plugin directory")
            self.runtime_dir = runtime
            self.runtime_identity = info.st_dev, info.st_ino
            self.manager = DependencyManager(self.runtime_dir / _DEPENDENCY_DIR, _LOCK_PATH)
        except DependencyError as exc:
            self._fail(str(exc))
        except (OSError, RuntimeError):
            self._fail("Decky's plugin runtime directory is unavailable. Check Decky data permissions and reload the plugin.")

    def _fail(self, message, retryable=False):
        self.phase, self.error, self.retryable = "error", message, retryable

    def status(self, server_active=False):
        return {"phase": self.phase, "error": self.error,
                "retryable": self.retryable and not server_active and not self.closed}

    def schedule(self, retry=False):
        if self.closed or self.manager is None or (self.task is not None and not self.task.done()):
            return
        if retry and (self.phase != "error" or not self.retryable):
            return
        if not retry and self.task is not None:
            return
        self.phase, self.error, self.retryable = "preparing", None, False
        self.task = asyncio.create_task(self._ensure())

    async def _ensure(self):
        loop = asyncio.get_running_loop()
        task = asyncio.current_task()

        def update(phase):
            if not self.closed and self.task is task and self.phase in self.PHASES and phase in self.PHASES:
                self.phase = phase

        def report(phase):
            if not self.cancelled.is_set():
                loop.call_soon_threadsafe(update, phase)

        try:
            await asyncio.to_thread(self.manager.ensure, report, self.cancelled)
        except DependencyError as exc:
            if not self.closed:
                self._fail(str(exc), retryable=exc.retryable)
        except Exception:
            _LOG.exception("MicYou dependency setup failed")
            if not self.closed:
                self._fail("MicYou setup failed unexpectedly. Check the Decky plugin logs and reload the plugin.")
        else:
            if not self.closed:
                self.phase = "ready"

    async def verified_root(self):
        if self.closed:
            raise RuntimeError("MicYou plugin is unloading.")
        if self.manager is None or self.phase != "ready":
            raise RuntimeError(self.error or "MicYou dependency setup has not completed.")
        try:
            root = await asyncio.to_thread(self.manager.verified_root)
        except DependencyError as exc:
            if not self.closed:
                self._fail(str(exc), retryable=exc.retryable)
            raise
        except Exception:
            _LOG.exception("MicYou dependency verification failed")
            if not self.closed:
                self._fail("MicYou verification failed unexpectedly. Check the Decky plugin logs and reload the plugin.")
            raise RuntimeError("MicYou dependency verification failed.") from None
        if self.closed:
            raise RuntimeError("MicYou plugin is unloading.")
        return root

    def close(self):
        self.closed = True
        self.cancelled.set()
        self.phase, self.error, self.retryable = "closed", None, False

    async def wait_closed(self):
        if self.task is not None:
            # Decky escalates to killing the backend after five seconds. Do
            # not cancel the asyncio wrapper and mistake it for a stopped thread.
            _, pending = await asyncio.wait((self.task,), timeout=4)
            if pending:
                _LOG.warning("MicYou setup worker did not stop before the unload deadline")

    def clean_runtime(self):
        if not self.closed or self.runtime_dir is None or (self.task is not None and not self.task.done()):
            return
        if not shutil.rmtree.avoids_symlink_attacks:
            return
        try:
            fd = os.open(self.runtime_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                info = os.fstat(fd)
                if (info.st_dev, info.st_ino) == self.runtime_identity:
                    if sys.version_info >= (3, 11):
                        shutil.rmtree(_DEPENDENCY_DIR, dir_fd=fd)
                    elif sys.platform.startswith("linux"):
                        # Python 3.10 has hardened rmtree but no dir_fd argument.
                        shutil.rmtree(Path("/proc/self/fd") / str(fd) / _DEPENDENCY_DIR)
            finally:
                os.close(fd)
        except FileNotFoundError:
            pass
        except OSError:
            _LOG.warning("Could not remove the MicYou dependency directory", exc_info=True)


class ServerSupervisor:
    MODES = {"wifi", "web"}
    START_TIMEOUT = 3
    STOP_TIMEOUT = 4  # Guardian's SIGINT grace is three seconds.

    def __init__(self, plugin_dir=None, *, dependency=None):
        package_root = os.environ.get("DECKY_PLUGIN_DIR") or Path(__file__).resolve().parent.parent
        self.plugin_dir = Path(plugin_dir or package_root).resolve()
        settings_dir = os.environ.get("DECKY_PLUGIN_SETTINGS_DIR")
        self.history_path = Path(settings_dir) / "micyou-client-history.json" if settings_dir else None
        self.persistence_available = self.history_path is not None
        self.history_write_blocked = False
        self.history_warning = None
        self.client_history = self._load_history()
        self.process = None
        self._stop_requested = False
        self.mode = None
        self.error = None
        self.connection_state = {"state": "waiting", "client_type": None, "label": None, "ip": None, "count": None}
        self._stdout_task = None
        self._lock = asyncio.Lock()
        self.dependency = dependency

    def server_active(self):
        return self._lock.locked() or (self.process is not None and self.process.returncode is None)

    def _block_history_writes(self, warning):
        self.history_write_blocked = True
        self.persistence_available = False
        self.history_warning = warning

    def _load_history(self):
        if not self.history_path:
            return []
        try:
            raw = self.history_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return []
        except (OSError, UnicodeError) as exc:
            self._block_history_writes(
                f"Saved client history could not be read; refusing to overwrite it ({type(exc).__name__})."
            )
            return []
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            self._block_history_writes("Saved client history is malformed; refusing to overwrite the file.")
            return []
        if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("clients"), list):
            self._block_history_writes("Saved client history has an unsupported format; refusing to overwrite the file.")
            return []
        rows = []
        invalid_row = False
        for row in data["clients"]:
            if (isinstance(row, dict) and row.get("client_type") in ("native", "web")
                    and isinstance(row.get("key"), str) and isinstance(row.get("first_seen"), int)
                    and isinstance(row.get("last_seen"), int) and isinstance(row.get("alias", ""), str)):
                rows.append({k: row[k] for k in ("key", "client_type", "label", "ip", "first_seen", "last_seen", "alias") if k in row})
            else:
                invalid_row = True
        if invalid_row:
            self._block_history_writes("Saved client history contains invalid entries; refusing to overwrite the file.")
        return rows

    def _save_history(self):
        if not self.history_path or self.history_write_blocked:
            return False
        tmp = None
        try:
            self.history_path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False,
                                             dir=self.history_path.parent, prefix=".mic-history-") as handle:
                tmp = Path(handle.name)
                os.fchmod(handle.fileno(), 0o600)
                json.dump({"version": 1, "clients": self.client_history}, handle)
            os.replace(tmp, self.history_path)
            tmp = None
            self.persistence_available = True
            self.history_warning = None
            return True
        except OSError:
            self.persistence_available = False
            self.history_warning = "Client history could not be saved; existing data was not replaced."
            return False
        finally:
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass

    def get_client_history(self):
        rows = []
        for row in self.client_history:
            item = dict(row, online=False)
            if self.process and self.process.returncode is None and self.connection_state.get("state") == "connected":
                if row["client_type"] == "native" and self.connection_state.get("client_type") == "native":
                    item["online"] = (row.get("ip") == self.connection_state.get("ip")
                                       and row.get("label") == self.connection_state.get("label"))
                elif row["client_type"] == "web" and self.connection_state.get("client_type") == "web":
                    item["online"] = True
                    item["count"] = self.connection_state.get("count", 0)
            rows.append(item)
        return rows

    def set_client_alias(self, key, alias):
        if self.history_write_blocked:
            raise RuntimeError(self.history_warning or "Saved client history is invalid; refusing to overwrite it.")
        if not isinstance(alias, str) or len(alias) > 80:
            raise ValueError("alias must be a string of at most 80 characters")
        for row in self.client_history:
            if row["key"] == key:
                previous_alias = row["alias"]
                row["alias"] = alias.strip()
                if self.history_path and not self._save_history():
                    row["alias"] = previous_alias
                    raise RuntimeError(self.history_warning or "Client history could not be saved.")
                return self.get_client_history()
        raise ValueError("unknown client history key")

    def clear_client_history(self):
        if self.history_write_blocked:
            raise RuntimeError(self.history_warning or "Saved client history is invalid; refusing to overwrite it.")
        previous_history = self.client_history
        self.client_history = []
        if self.history_path and not self._save_history():
            self.client_history = previous_history
            raise RuntimeError(self.history_warning or "Client history could not be saved.")
        return []

    def _remember_client(self, state):
        if self.history_write_blocked:
            return
        if state.get("client_type") == "native":
            ip = state.get("ip") or ""
            label = state.get("label") or "MicYou Mobile"
            key = "native:" + label + ":" + ip
            row = next((r for r in self.client_history if r["key"] == key), None)
            if row is None:
                row = {"key": key, "client_type": "native", "label": label, "ip": ip, "first_seen": int(time.time()), "last_seen": int(time.time()), "alias": ""}
                self.client_history.append(row)
            else:
                row.update(label=state.get("label"), ip=ip, last_seen=int(time.time()))
        elif state.get("client_type") == "web" and state.get("count", 0) > 0:
            row = next((r for r in self.client_history if r["key"] == "web"), None)
            now = int(time.time())
            if row is None:
                self.client_history.append({"key": "web", "client_type": "web", "label": "Browser clients", "first_seen": now, "last_seen": now, "alias": ""})
            else:
                row["last_seen"] = now
        self._save_history()

    @property
    def executable(self):
        return self.plugin_dir / "bin" / "micyou-cli"

    def _preflight(self):
        binary = self.executable
        resources = self.plugin_dir / "lib" / "micyou" / "resources"
        if not binary.is_file() or not os.access(binary, os.X_OK):
            raise RuntimeError(f"MicYou CLI missing or not executable at {binary}; package bin/micyou-cli")
        if not resources.is_dir() or not os.access(resources, os.R_OK):
            raise RuntimeError(f"MicYou resources missing/unreadable at {resources}; package lib/micyou/resources")

    async def _spawn_guardian(self, executable, mode, env):
        if not sys.platform.startswith("linux"):
            raise RuntimeError("The MicYou server requires Linux.")
        if self.dependency is not None:
            runtime = self.dependency.runtime_dir
            device, inode = self.dependency.runtime_identity
        else:
            runtime = self.plugin_dir  # Standalone fixture callers only.
            info = runtime.stat()
            device, inode = info.st_dev, info.st_ino
        # A cancelled asyncio spawn must not kill the guardian during startup.
        # It won't launch the CLI until the backend explicitly sends a byte.
        task = asyncio.create_task(asyncio.create_subprocess_exec(
            "/usr/bin/python3", "-I", "-S", "-B", str(Path(__file__).with_name("server_guardian.py")),
            str(runtime), str(device), str(inode), str(executable), "serve", "--mode", mode, "--quiet",
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            env=env, start_new_session=True,
        ))
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            def close_unused_spawn(done):
                if not done.cancelled() and done.exception() is None:
                    done.result().stdin.close()

            task.add_done_callback(close_unused_spawn)
            raise

    async def start_server(self, mode, remember_clients=False):
        if mode not in self.MODES:
            raise ValueError("mode must be 'wifi' or 'web'")
        if type(remember_clients) is not bool:
            raise ValueError("remember_clients must be a boolean")
        async with self._lock:
            if self.process and self.process.returncode is None:
                raise RuntimeError("MicYou server is already running")
            if self.process is not None:
                # Retire the previous reader before a different privacy choice takes effect.
                await self._terminate()
            if self.dependency is not None:
                root = await self.dependency.verified_root()
                executable = root / "bin" / "micyou-cli"
            else:
                executable = self.executable
            self.connection_state = {"state": "waiting", "client_type": None, "label": None, "ip": None, "count": None}
            self.mode = mode
            self.error = None
            try:
                if self.dependency is None:
                    # Standalone supervisor callers can still use local fixtures.
                    self._preflight()
                env = os.environ.copy()
                env.setdefault("HOME", str(Path.home()))
                if sys.platform.startswith("linux"):
                    env = native_loader_environment(env)
                    env = pipewire_child_environment(env, os.getuid())
                self.process = await self._spawn_guardian(executable, mode, env)
                if self.dependency is not None and self.dependency.closed:
                    raise RuntimeError("MicYou plugin is unloading.")
                # The choice belongs to this child, never to the next start.
                self._stdout_task = asyncio.create_task(self._read_stdout(
                    self.process, remember_clients=remember_clients and self.history_path is not None,
                ))
                self.process.stdin.write(b"S")
                try:
                    startup = await asyncio.wait_for(self.process.stderr.readline(), self.START_TIMEOUT)
                except asyncio.TimeoutError:
                    raise RuntimeError("Timed out starting the MicYou server guardian.") from None
                if startup == b"busy\n":
                    raise RuntimeError("A MicYou server is already running or stopping. Retry after it stops.")
                if startup != b"started\n":
                    raise RuntimeError("Could not start the MicYou server guardian or CLI.")
                await asyncio.sleep(0.05)
                if self.process.returncode is not None:
                    raise RuntimeError(f"MicYou CLI exited during startup (code {self.process.returncode})")
                return await self.get_status()
            except (Exception, asyncio.CancelledError) as exc:
                if not isinstance(exc, asyncio.CancelledError):
                    self.error = str(exc)
                await self._terminate()
                raise

    async def _read_stdout(self, proc, *, remember_clients=False):
        pending = bytearray()
        discarding_oversized_line = False
        try:
            while True:
                chunk = await proc.stdout.read(4096)
                if not chunk:
                    break
                parts = chunk.split(b"\n")
                for index, part in enumerate(parts):
                    terminated = index < len(parts) - 1
                    if discarding_oversized_line:
                        if terminated:
                            discarding_oversized_line = False
                        continue
                    if len(pending) + len(part) > 4096:
                        self._clear_connection_state("unknown")
                        pending.clear()
                        discarding_oversized_line = not terminated
                        continue
                    pending.extend(part)
                    # A chunk ending in newline terminates each preceding part.
                    # The final part remains buffered for the next read.
                    if index < len(parts) - 1:
                        self._parse_connection_line(
                            pending.decode("utf-8", errors="replace").rstrip("\r"),
                            remember_clients=remember_clients,
                        )
                        pending.clear()
        except (asyncio.CancelledError, OSError):
            pass

    def _clear_connection_state(self, state="waiting"):
        self.connection_state = {"state": state, "client_type": None, "label": None, "ip": None, "count": None}

    def _parse_connection_line(self, line, *, remember_clients=True):
        if line == "[mic] disconnected":
            if self.connection_state["client_type"] == "web" and self.connection_state["count"] == 0:
                self._clear_connection_state("disconnected")
                self.connection_state.update({"client_type": "web", "count": 0})
            else:
                self._clear_connection_state("disconnected")
        elif line.startswith("[mic] disconnected"):
            self._clear_connection_state("unknown")
        elif line.startswith("[web] clients"):
            match = re.fullmatch(r"\[web\] clients: ([0-9]+)", line)
            if not match:
                self._clear_connection_state("unknown")
                return
            count = int(match.group(1))
            self.connection_state = {"state": "connected" if count else "disconnected", "client_type": "web", "label": None, "ip": None, "count": count}
            if count and remember_clients:
                self._remember_client(self.connection_state)
        elif line.startswith("[mic] connected"):
            if line == "[mic] connected: Web Browser (browser)":
                return
            match = re.fullmatch(r"\[mic\] connected: (.+) \(([^()]+)\)", line)
            if not match:
                self._clear_connection_state("unknown")
                return
            label, ip = match.groups()
            client_type = "native"
            self.connection_state = {"state": "connected", "client_type": client_type, "label": label, "ip": ip, "count": None}
            if remember_clients:
                self._remember_client(self.connection_state)

    async def _terminate(self):
        proc = self.process
        if proc:
            self._stop_requested |= proc.returncode is None
            proc.stdin.close()
            try:
                await asyncio.wait_for(proc.wait(), self.STOP_TIMEOUT)
            except asyncio.TimeoutError:
                # Never kill the guardian or relinquish the in-process handle
                # while it is still responsible for cleanup and the lock.
                raise RuntimeError("MicYou is still stopping; retry after cleanup.") from None
            if proc.returncode and not self._stop_requested:
                self.error = self.error or f"MicYou CLI exited unexpectedly (code {proc.returncode})"
        self.process = None
        self._stop_requested = False
        self.mode = None
        self._clear_connection_state()
        reader = self._stdout_task
        self._stdout_task = None
        if reader and not reader.done():
            reader.cancel()
        if reader:
            await asyncio.gather(reader, return_exceptions=True)

    async def stop_server(self):
        async with self._lock:
            await self._terminate()
            self.mode = None
            return await self.get_status()

    async def get_status(self):
        if self.process and self.process.returncode is None:
            return {"status": "running", "mode": self.mode, "error": None, "connection": self.connection_state,
                    "history_persistence_available": self.persistence_available, "history_warning": self.history_warning}
        if self.process:
            returncode = self.process.returncode
            if returncode and not self._stop_requested:
                self.error = self.error or f"MicYou CLI exited unexpectedly (code {returncode})"
            self.mode = None
        if self.process is not None:
            self.connection_state = {"state": "waiting", "client_type": None, "label": None, "ip": None, "count": None}
        return {"status": "error" if self.error else "stopped", "mode": None, "error": self.error,
                "connection": self.connection_state, "history_persistence_available": self.persistence_available,
                "history_warning": self.history_warning}

    def _configured_port(self, mode):
        default = 8554 if mode == "wifi" else 8443
        config_root = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
        config_path = config_root / "micyou" / "server.json"
        try:
            with config_path.open(encoding="utf-8") as config_file:
                config = json.load(config_file)
        except (OSError, ValueError):
            return default
        key = "port" if mode == "wifi" else "webPort"
        value = config.get(key, default) if isinstance(config, dict) else default
        if isinstance(value, bool):
            raise ValueError(f"{key} in {config_path} must be an integer port")
        try:
            value = int(value)
        except (TypeError, ValueError):
            raise ValueError(f"{key} in {config_path} must be an integer port")
        if not 1 <= value <= 65535:
            raise ValueError(f"{key} in {config_path} must be between 1 and 65535")
        return value

    async def get_connection_details(self, mode=None, port=None):
        mode = mode or self.mode
        if mode not in self.MODES:
            raise ValueError("mode must be 'wifi' or 'web'")
        port = self._configured_port(mode) if port is None else port
        if isinstance(port, bool):
            raise ValueError("port must be an integer between 1 and 65535")
        try:
            port = int(port)
        except (TypeError, ValueError):
            raise ValueError("port must be an integer between 1 and 65535")
        if not 1 <= port <= 65535:
            raise ValueError("port must be between 1 and 65535")
        records = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
        host = next((record[4][0] for record in records if not record[4][0].startswith("127.")), None)
        if not host:
            raise RuntimeError("No non-loopback IPv4 LAN address found")
        if mode == "wifi":
            return {"mode": mode, "host": host, "port": int(port)}
        url = f"https://{host}:{int(port)}"
        return {"mode": mode, "host": host, "port": int(port), "url": url}


class Plugin:
    async def _main(self):
        self.dependency = DependencyLifecycle()
        self.supervisor = ServerSupervisor(dependency=self.dependency)
        self._shutdown_task = None
        self.dependency.schedule()

    async def get_dependency_status(self):
        return self.dependency.status(self.supervisor.server_active())

    async def retry_dependency(self):
        if not self.supervisor.server_active():
            self.dependency.schedule(retry=True)
        return await self.get_dependency_status()

    async def start_server(self, mode, remember_clients=False):
        return await self.supervisor.start_server(mode, remember_clients=remember_clients)

    async def stop_server(self):
        return await self.supervisor.stop_server()

    async def get_status(self):
        return await self.supervisor.get_status()

    async def get_client_history(self):
        return self.supervisor.get_client_history()

    async def set_client_alias(self, key, alias):
        return self.supervisor.set_client_alias(key, alias)

    async def clear_client_history(self):
        return self.supervisor.clear_client_history()

    async def get_connection_details(self, mode=None, port=None):
        return await self.supervisor.get_connection_details(mode, port)

    async def _unload(self):
        if hasattr(self, "dependency"):
            if self._shutdown_task is None:
                self.dependency.close()
                self._shutdown_task = asyncio.gather(self.supervisor.stop_server(), self.dependency.wait_closed())
            await asyncio.shield(self._shutdown_task)
        elif hasattr(self, "supervisor"):
            await self.supervisor.stop_server()

    async def _uninstall(self):
        # Decky unloads first, then calls this hook only on uninstall, and
        # removes its package directory itself; it leaves the runtime alone.
        await self._unload()
        if hasattr(self, "dependency") and not self.supervisor.server_active():
            await asyncio.to_thread(self.dependency.clean_runtime)
