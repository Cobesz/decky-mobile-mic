"""Provision and supervise the pinned MicYou CLI without running it during setup."""
import asyncio
import ipaddress
import json
import logging
import os
import re
import secrets
import signal
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

if __package__:
    from .dependency import (
        DependencyError, DependencyManager, DependencyManager as _VerifiedDependencyManager,
        native_loader_environment, pipewire_child_environment,
    )
else:
    from _micyou_decky_dependency import (
        DependencyError, DependencyManager, DependencyManager as _VerifiedDependencyManager,
        native_loader_environment, pipewire_child_environment,
    )


_LOG = logging.getLogger(__name__)
_LOCK_PATH = Path(__file__).resolve().parents[1] / "upstream" / "artifact-lock.json"
_DEPENDENCY_DIR = "micyou-dependency"
_WEB_FAKE_IP_RANGE = ipaddress.IPv4Network("198.18.0.0/15")
_NETWORK_READ_ERRORS = (OSError, ValueError, TypeError, IndexError, KeyError, AttributeError, subprocess.SubprocessError)
_PW_CLI_OBJECT = re.compile(r"(?m)^\s*id ([0-9]+), type PipeWire:Interface:(Node|Link)/[0-9]+\s*$")
_PW_CLI_PROPERTY = re.compile(r'^\s*([A-Za-z0-9_.-]+)\s*=\s*(?:"([^"]*)"|([^\s]+))\s*$')
_FAIL_CLOSED_ALSA_CONFIG = """# Decky Mobile Mic fail-closed playback guard.
# MicYou replaces ALSA_CONFIG_PATH with its private virtual-sink route only
# after PipeWire setup succeeds. Until then, never send microphone samples to
# a physical/default output.
pcm.!default { type null }
pcm.pipewire { type null }
pcm.pulse { type null }
ctl.!default { type null }
"""


def _parse_pw_cli_objects(text, interface):
    matches = list(_PW_CLI_OBJECT.finditer(text))
    objects = {}
    for index, match in enumerate(matches):
        if match.group(2) != interface:
            continue
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        props = {}
        for line in text[match.end():end].splitlines():
            prop = _PW_CLI_PROPERTY.match(line)
            if prop:
                props[prop.group(1)] = prop.group(2) if prop.group(2) is not None else prop.group(3)
        objects[int(match.group(1))] = props
    return objects


def _private_audio_route_state(cli_pid, nodes_text, links_text):
    """Return pending/ready/unsafe from a read-only pw-cli Node/Link snapshot."""
    nodes = _parse_pw_cli_objects(nodes_text, "Node")
    links = _parse_pw_cli_objects(links_text, "Link")
    sinks = {node_id for node_id, props in nodes.items()
             if props.get("node.name") == "MicYouVirtualSink"
             and props.get("media.class") == "Audio/Sink"}
    sources = {node_id for node_id, props in nodes.items()
               if props.get("node.name") == "MicYouVirtualMic"
               and props.get("media.class") == "Audio/Source"}
    outputs = {node_id for node_id, props in nodes.items()
               if props.get("media.class") == "Stream/Output/Audio"
               and props.get("node.name") == "alsa_playback.micyou-cli"
               and props.get("application.name") == "PipeWire ALSA [micyou-cli]"
               and (props.get("application.process.id") in (None, str(cli_pid)))}
    if not outputs:
        return "pending"

    destinations = set()
    routed_outputs = set()
    unexpected_output_route = False
    capture_links = set()
    for props in links.values():
        try:
            output_node = int(props["link.output.node"])
            input_node = int(props["link.input.node"])
        except (KeyError, ValueError):
            continue
        if output_node in outputs:
            routed_outputs.add(output_node)
            destination = nodes.get(input_node, {})
            if destination.get("media.class") != "Audio/Sink":
                unexpected_output_route = True
            else:
                destinations.add(destination.get("node.name"))
        if output_node in sinks:
            destination = nodes.get(input_node, {})
            if (destination.get("media.class") == "Stream/Input/Audio"
                    and destination.get("node.name", "").startswith("input.")
                    and "pw-loopback" in destination.get("node.description", "")):
                capture_links.add(input_node)

    if unexpected_output_route or destinations - {"MicYouVirtualSink"}:
        return "unsafe"
    if (not sinks or not sources or destinations != {"MicYouVirtualSink"}
            or routed_outputs != outputs or not capture_links):
        return "pending"
    return "ready"


class DependencyLifecycle:
    PHASES = {"preparing", "downloading", "verifying", "installing"}

    def __init__(self):
        self.phase = "preparing"
        self.error = None
        self.retryable = False
        self.closed = False
        self.manager = None
        self.require_private_audio_route = False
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
            self.require_private_audio_route = isinstance(self.manager, _VerifiedDependencyManager)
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



def _owned_binds(proc_dir, port, protocol):
    """Read the child's socket inodes; the network tables alone aren't per-PID."""
    inodes = set()
    for fd in (proc_dir / "fd").iterdir():
        try:
            match = re.fullmatch(r"socket:\[([0-9]+)\]", os.readlink(fd))
        except FileNotFoundError:  # An unrelated descriptor may have closed.
            continue
        if match:
            inodes.add(match[1])
    binds = set()
    state = "0A" if protocol == "tcp" else "07"  # LISTEN / unconnected UDP
    for suffix in ("", "6"):
        try:
            table = (proc_dir / "net" / (protocol + suffix)).open(encoding="ascii")
        except FileNotFoundError:
            if suffix:  # The kernel may have no IPv6 stack.
                continue
            raise
        with table:
            next(table, None)  # header
            for row in table:
                fields = row.split()
                if len(fields) < 10 or fields[3] != state or fields[9] not in inodes:
                    continue
                address_hex, port_hex = fields[1].split(":")
                if int(port_hex, 16) != port:
                    continue
                if len(address_hex) != (32 if suffix else 8):
                    raise ValueError("Invalid address in proc socket table")
                # Linux prints the address as native-endian 32-bit words.
                packed = b"".join(int(address_hex[i:i+8], 16).to_bytes(4, sys.byteorder)
                                  for i in range(0, len(address_hex), 8))
                address = ipaddress.ip_address(packed)
                binds.add(getattr(address, "ipv4_mapped", None) or address)
    return binds


def _ip_json(*args):
    ip_tool = shutil.which("ip", path="/usr/bin:/usr/sbin:/bin:/sbin")
    if not ip_tool:
        raise FileNotFoundError("iproute2 is unavailable")
    result = subprocess.run([ip_tool, *args], capture_output=True, check=True, timeout=1, env={"LC_ALL": "C"})
    records = json.loads(result.stdout)
    if not isinstance(records, list):
        raise ValueError("Invalid iproute2 inventory")
    return records


def _interface_addresses():
    # iproute2 can emit {} for each scope-filtered address.
    # Read the complete inventory and apply address-scope filtering here.
    addresses = []
    for interface in _ip_json("-j", "address", "show", "up"):
        flags = interface["flags"]
        if "UP" not in flags or "LOWER_UP" not in flags or "DORMANT" in flags or "LOOPBACK" in flags:
            continue
        for item in interface.get("addr_info", []):
            if item.get("scope") != "global" or any(item.get(flag) for flag in ("tentative", "dadfailed", "deprecated")):
                continue
            address = ipaddress.ip_address(item["local"])
            if (not address.is_unspecified and not address.is_loopback and not address.is_link_local
                    and not address.is_multicast and not getattr(address, "scope_id", None)):
                addresses.append((interface["ifname"], address))
    return addresses


def _process_start(proc_dir, guardian_pid):
    # The comm field can contain spaces and parentheses. The trailing fields
    # contain PPID (field 4) and start time (field 22), which detects PID reuse.
    fields = (proc_dir / "stat").read_text().rsplit(")", 1)[1].split()
    return fields[19] if int(fields[1]) == guardian_pid and fields[19].isdigit() else None


def _session_stat(pid, proc_root=Path("/proc")):
    # After the comm field: state, ppid, pgrp, session, ... starttime.
    fields = (proc_root / str(pid) / "stat").read_text().rsplit(")", 1)[1].split()
    return fields[19], int(fields[3])


def _session_members(leader_pid, leader_start, proc_root=Path("/proc")):
    # The CLI is a session leader. Every helper it starts inherits that
    # session, and a session ID cannot be recycled while a member lives.
    members, started = [], int(leader_start)
    try:
        # If the leader PID now belongs to a different process, our session
        # is gone and the numeric ID may already be reused. Never scan it.
        current_start, current_session = _session_stat(leader_pid, proc_root)
        if current_start != str(leader_start) or current_session != leader_pid:
            return members
    except (OSError, ValueError, IndexError):
        pass  # The leader may have exited; its live members still pin the ID.
    try:
        entries = list(os.scandir(proc_root))
    except OSError:
        return members
    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            start, session = _session_stat(entry.name, proc_root)
            if session == leader_pid and start.isdigit() and int(start) >= started:
                members.append((int(entry.name), start))
        except (OSError, ValueError, IndexError):
            continue
    return members


def _reap_session(leader_pid, leader_start, grace=2.0, proc_root=Path("/proc")):
    """Kill the CLI and its helpers after guardian loss.

    SIGINT gets a short chance to let MicYou restore audio. Every remaining
    member is then signalled through a pidfd after rechecking its start time
    and session, so a recycled PID can never be targeted.
    """
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline:
        if not _session_members(leader_pid, leader_start, proc_root):
            return True
        time.sleep(0.05)
    if not hasattr(os, "pidfd_open") or not hasattr(signal, "pidfd_send_signal"):
        return False
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        members = _session_members(leader_pid, leader_start, proc_root)
        if not members:
            return True
        for pid, start in members:
            try:
                fd = os.pidfd_open(pid)
            except (OSError, ProcessLookupError):
                continue
            try:
                if _session_stat(pid, proc_root) == (start, leader_pid):
                    signal.pidfd_send_signal(fd, signal.SIGKILL)
            except (OSError, ValueError, IndexError):
                pass
            finally:
                os.close(fd)
        time.sleep(0.05)
    return not _session_members(leader_pid, leader_start, proc_root)


def _is_physical_link(name, sys_root):
    # Detect device-backed Ethernet (also the link type of ordinary Wi-Fi),
    # not names or stacked/software links. A guest vNIC can look like hardware.
    if not isinstance(name, str) or name in ("", ".", "..") or "/" in name:
        return False
    try:
        devices = sys_root.resolve(strict=True) / "devices"
        link = (sys_root / "class" / "net" / name).resolve(strict=True)
        device = (link / "device").resolve(strict=True)
        return (all(p.is_relative_to(devices) and not p.is_relative_to(devices / "virtual")
                    for p in (link, device))
                and (link / "type").read_text().strip() == "1"  # ARPHRD_ETHER
                and int((link / "ifindex").read_text()) == int((link / "iflink").read_text()))
    except (OSError, ValueError, RuntimeError):
        return False


def _web_route_hints(names):
    # Query the main IPv4 table, not a destination; no outbound probe. Policy
    # rules, other tables, and what network the phone is on are unknown.
    inactive = {"linkdown", "dead", "unresolved"}
    try:
        records = _ip_json("-j", "-4", "route", "show", "table", "main")
    except _NETWORK_READ_ERRORS:
        # Routes only rank already verified addresses; their absence does not
        # disqualify an active device-backed IPv4 address on the owned bind.
        return
    for route in records:
        try:
            if route.get("type", "unicast") != "unicast" or inactive.intersection(route.get("flags", ())):
                continue
            dst = route["dst"]
            default = dst in ("default", "0.0.0.0/0")
            if not default and route.get("scope") != "link":
                continue
            metric = route.get("metric", 0)
            if type(metric) is not int or metric < 0:
                continue
            network = None if default else ipaddress.IPv4Network(dst)
            for hop in route.get("nexthops", (route,)):
                name = hop.get("dev")
                if name in names and not inactive.intersection(hop.get("flags", ())):
                    yield name, network, metric, route.get("prefsrc")
        except (AttributeError, KeyError, TypeError, ValueError):
            continue  # Ignore malformed ranking hints, not verified addresses.


def _web_endpoint(tcp, port, sys_root):
    wildcard = ipaddress.IPv4Address("0.0.0.0") in tcp  # No inference from ::.
    # MicYou's Web origin check excludes the proxy fake-IP range.
    candidates = [(name, addr) for name, addr in _interface_addresses()
                  if addr.version == 4 and addr not in _WEB_FAKE_IP_RANGE and (addr in tcp or wildcard)]
    physical = {name for name, _ in candidates if _is_physical_link(name, sys_root)}
    if not physical:
        return []
    routes = list(_web_route_hints(physical))

    def rank(candidate):
        name, addr = candidate
        # Default, then on-link, then an assigned address even without a route.
        # Use the connected route as a secondary hint when defaults tie (e.g.
        # a default with no explicit prefsrc and several addresses on one NIC).
        default = min(((0, metric, source != str(addr)) for dev, network, metric, source in routes
                       if dev == name and network is None), default=(1, 0, False))
        on_link = min(((0, metric, source != str(addr)) for dev, network, metric, source in routes
                       if dev == name and network is not None and addr in network), default=(1, 0, False))
        return (*default, *on_link, int(addr), name)

    name, addr = min((pair for pair in candidates if pair[0] in physical), key=rank)
    host = str(addr)
    return [{"host": host, "port": port, "interfaces": [name], "url": f"https://{host}:{port}"}]


def _verified_endpoints(pid, mode, port, proc_root=Path("/proc"), *, guardian_pid, child_start, sys_root=Path("/sys")):
    """None means unverified; [] for Web means the listener is ready without a safe IPv4."""
    proc_dir = proc_root / str(pid)
    try:
        if not child_start or _process_start(proc_dir, guardian_pid) != child_start:
            return None
        tcp = _owned_binds(proc_dir, port, "tcp")
        if not tcp:
            return None

        if mode == "web":
            try:
                endpoints = _web_endpoint(tcp, port, sys_root)
            except _NETWORK_READ_ERRORS:
                endpoints = []  # Inventory unavailable; never guess an address.
            # Inspection takes time; recheck the owned binds and process before
            # asserting readiness, even for the empty response.
            if _owned_binds(proc_dir, port, "tcp") != tcp or _process_start(proc_dir, guardian_pid) != child_start:
                return None
            return endpoints

        udp = _owned_binds(proc_dir, port + 1, "udp")
        if not udp:
            return None

        def covers(binds, address):
            # Never infer IPv4 coverage from an IPv6 wildcard: it can be v6-only.
            return address in binds or any(b.is_unspecified and b.version == address.version for b in binds)

        candidates = {}
        for name, addr in _interface_addresses():
            if covers(tcp, addr) and covers(udp, addr):
                candidates.setdefault(addr, set()).add(name)
        if _process_start(proc_dir, guardian_pid) != child_start:
            return None
        return [{"host": str(address), "port": port, "interfaces": sorted(names)}
                for address, names in sorted(candidates.items(), key=lambda item: (item[0].version, int(item[0])))]
    except _NETWORK_READ_ERRORS:
        return None


class ServerSupervisor:
    MODES = {"wifi", "web"}
    START_TIMEOUT = 3
    STOP_TIMEOUT = 4  # Guardian's SIGINT grace is three seconds.
    HISTORY_MAX_BYTES = 512 * 1024
    HISTORY_MAX_RECORDS = 128
    HISTORY_MAX_LABEL = 96
    HISTORY_MAX_IP = 96
    HISTORY_MAX_ALIAS = 80
    HISTORY_MAX_KEY = len("native::") + HISTORY_MAX_LABEL + HISTORY_MAX_IP
    HISTORY_MAX_TIMESTAMP = 8_640_000_000_000  # JavaScript Date, in seconds.

    def __init__(self, plugin_dir=None, *, dependency=None):
        package_root = os.environ.get("DECKY_PLUGIN_DIR") or Path(__file__).resolve().parent.parent
        self.plugin_dir = Path(plugin_dir or package_root).resolve()
        settings_dir = os.environ.get("DECKY_PLUGIN_SETTINGS_DIR")
        self.history_path = Path(settings_dir) / "micyou-client-history.json" if settings_dir else None
        self.persistence_available = self.history_path is not None
        self.history_write_blocked = False
        self.history_warning = None
        self._history_identity = None
        self.client_history = self._load_history()
        self.process = None
        self._cli_pid = None
        self._cli_start = None
        self._stop_requested = False
        self.mode = None
        self.error = None
        self.connection_state = {"state": "waiting", "client_type": None, "label": None, "ip": None, "count": None}
        self._stdout_task = None
        self._output_reader = None
        self._output_transport = None
        self._guardian_task = None
        self._started_listener = None
        self._audio_guard_dir = None
        self._require_private_audio_route = bool(
            dependency is not None and getattr(dependency, "require_private_audio_route", False)
        )
        self._lock = asyncio.Lock()
        self.dependency = dependency

    def server_active(self):
        return self._lock.locked() or (self.process is not None and self.process.returncode is None)

    def _block_history_writes(self, warning):
        self.history_write_blocked = True
        self.persistence_available = False
        self.history_warning = warning

    def _open_history_dir(self):
        return os.open(self.history_path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)

    def _history_file_info(self, directory):
        try:
            info = os.stat(self.history_path.name, dir_fd=directory, follow_symlinks=False)
        except FileNotFoundError:
            return None
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise OSError("Expected a regular, non-linked client history file")
        return info

    @staticmethod
    def _file_identity(info):
        if info is not None:
            return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_nlink)
        return None

    @staticmethod
    def _history_text(value, limit):
        return (isinstance(value, str) and len(value) <= limit
                and not any("\ud800" <= char <= "\udfff" for char in value))

    @staticmethod
    def _parse_history_int(value):
        if len(value) > 14:
            raise ValueError("History integer exceeds the supported range")
        return int(value)

    @classmethod
    def _validated_history_row(cls, row):
        if not isinstance(row, dict):
            return None
        key, kind = row.get("key"), row.get("client_type")
        label, ip, alias = row.get("label", ""), row.get("ip", ""), row.get("alias", "")
        first, last = row.get("first_seen"), row.get("last_seen")
        if not (cls._history_text(key, cls.HISTORY_MAX_KEY)
                and cls._history_text(label, cls.HISTORY_MAX_LABEL)
                and cls._history_text(ip, cls.HISTORY_MAX_IP)
                and cls._history_text(alias, cls.HISTORY_MAX_ALIAS)
                and all(type(value) is int and 0 <= value <= cls.HISTORY_MAX_TIMESTAMP for value in (first, last))):
            return None
        if kind == "native" and key == "native:" + label + ":" + ip and label:
            return dict(key=key, client_type=kind, label=label, ip=ip, first_seen=first, last_seen=last, alias=alias)
        if kind == "web" and key == "web" and not ip:
            return dict(key=key, client_type=kind, label="Browser clients", first_seen=first, last_seen=last, alias=alias)
        return None

    def _trim_history(self, rows):
        # Preserve display order and use later file/insertion order to break ties.
        if len(rows) <= self.HISTORY_MAX_RECORDS:
            return rows
        oldest = sorted(range(len(rows)), key=lambda index: (rows[index]["last_seen"], index))
        remove = set(oldest[:len(rows) - self.HISTORY_MAX_RECORDS])
        return [row for index, row in enumerate(rows) if index not in remove]

    def _load_history(self):
        if not self.history_path:
            return []
        try:
            try:
                directory = self._open_history_dir()
            except FileNotFoundError:
                return []
            try:
                info = self._history_file_info(directory)
                if info is None:
                    return []
                self._history_identity = self._file_identity(info)
                if info.st_size > self.HISTORY_MAX_BYTES:
                    self._block_history_writes("Saved client history exceeds the size limit; refusing to overwrite it.")
                    return []
                fd = os.open(self.history_path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
                with os.fdopen(fd, "rb") as handle:
                    opened = os.fstat(fd)
                    if not stat.S_ISREG(opened.st_mode) or self._file_identity(opened) != self._history_identity:
                        raise OSError("History changed during open")
                    raw = handle.read(self.HISTORY_MAX_BYTES + 1)
                    if len(raw) > self.HISTORY_MAX_BYTES:
                        self._block_history_writes("Saved client history exceeds the size limit; refusing to overwrite it.")
                        return []
                    if self._file_identity(os.fstat(fd)) != self._history_identity:
                        raise OSError("History changed during read")
            finally:
                os.close(directory)
        except OSError:
            self._block_history_writes("Saved client history is unsafe or could not be read; refusing to overwrite it.")
            return []
        try:
            data = json.loads(raw.decode("utf-8"), parse_int=self._parse_history_int)
        except (ValueError, RecursionError):
            self._block_history_writes("Saved client history is malformed; refusing to overwrite the file.")
            return []
        if (not isinstance(data, dict) or type(data.get("version")) is not int
                or data["version"] != 1 or not isinstance(data.get("clients"), list)):
            self._block_history_writes("Saved client history has an unsupported format; refusing to overwrite the file.")
            return []
        rows = []
        keys = set()
        invalid_row = False
        for row in data["clients"]:
            row = self._validated_history_row(row)
            if row is not None and row["key"] not in keys:
                rows.append(row)
                keys.add(row["key"])
            else:
                invalid_row = True
        if invalid_row:
            self._block_history_writes("Saved client history contains invalid entries; refusing to overwrite the file.")
        return self._trim_history(rows)

    def _save_history(self, rows):
        if not self.history_path or self.history_write_blocked:
            return False
        payload = json.dumps({"version": 1, "clients": rows}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(rows) > self.HISTORY_MAX_RECORDS or len(payload) > self.HISTORY_MAX_BYTES:
            self.history_warning = "Client history exceeded the storage limit; existing data was not replaced."
            return False
        directory = tmp = None
        try:
            self.history_path.parent.mkdir(parents=True, exist_ok=True)
            directory = self._open_history_dir()
            if self._file_identity(self._history_file_info(directory)) != self._history_identity:
                raise OSError("Client history changed since it was loaded")
            name = ".mic-history-" + secrets.token_hex(16)
            fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory)
            tmp = name
            with os.fdopen(fd, "wb") as handle:
                os.fchmod(handle.fileno(), 0o600)
                handle.write(payload)
                handle.flush()
                if self._file_identity(self._history_file_info(directory)) != self._history_identity:
                    raise OSError("Client history changed before replacement")
                os.replace(tmp, self.history_path.name, src_dir_fd=directory, dst_dir_fd=directory)
                tmp = None
                self._history_identity = self._file_identity(os.fstat(fd))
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
                    os.unlink(tmp, dir_fd=directory)
                except OSError:
                    pass
            if directory is not None:
                os.close(directory)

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
        if not self._history_text(alias, self.HISTORY_MAX_ALIAS):
            raise ValueError("alias must be a string of at most 80 characters")
        for index, row in enumerate(self.client_history):
            if row["key"] == key:
                rows = self.client_history.copy()
                rows[index] = dict(row, alias=alias.strip())
                if not self._save_history(rows):
                    raise RuntimeError(self.history_warning or "Client history could not be saved.")
                self.client_history = rows
                return self.get_client_history()
        raise ValueError("unknown client history key")

    def clear_client_history(self):
        if self.history_path:
            try:
                try:
                    directory = self._open_history_dir()
                except FileNotFoundError:
                    directory = None
                if directory is not None:
                    try:
                        info = self._history_file_info(directory)
                        if info is not None:
                            if self._file_identity(info) != self._history_identity:
                                raise OSError("Client history changed since it was loaded")
                            os.unlink(self.history_path.name, dir_fd=directory)
                    finally:
                        os.close(directory)
            except OSError:
                raise RuntimeError("Could not clear client history: the file is unsafe, changed, or inaccessible. Check Decky settings and reload the plugin.") from None
        self.client_history = []
        self._history_identity = None
        self.history_write_blocked = False
        self.persistence_available = self.history_path is not None
        self.history_warning = None
        return []

    def _remember_client(self, state):
        if not self.history_path or self.history_write_blocked:
            return
        now = int(time.time())
        if state.get("client_type") == "native":
            ip = state.get("ip") or ""
            label = state.get("label") or "MicYou Mobile"
            key = "native:" + label + ":" + ip
            row = dict(key=key, client_type="native", label=label, ip=ip, first_seen=now, last_seen=now)
        elif state.get("client_type") == "web" and state.get("count", 0) > 0:
            row = dict(key="web", client_type="web", first_seen=now, last_seen=now)
        else:
            return
        row = self._validated_history_row(row)
        if row is None:
            return
        rows = self.client_history.copy()
        for index, previous in enumerate(rows):
            if row["key"] == previous["key"]:
                rows[index] = dict(row, first_seen=previous["first_seen"], alias=previous["alias"])
                break
        else:
            rows = self._trim_history([*rows, row])
        if self._save_history(rows):
            self.client_history = rows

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

    async def _spawn_guardian(self, executable, mode, env, *, pass_fds=()):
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
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
            env=env, start_new_session=True, pass_fds=pass_fds,
        ))
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            def close_unused_spawn(done):
                if not done.cancelled() and done.exception() is None:
                    done.result().stdin.close()

            task.add_done_callback(close_unused_spawn)
            raise

    @staticmethod
    def _pw_audio_route_snapshot(cli_pid, env):
        pw_cli = shutil.which("pw-cli", path=env.get("PATH", os.defpath))
        if not pw_cli:
            raise RuntimeError(
                "PipeWire's pw-cli tool is unavailable; the server was stopped to prevent audio from playing through your speakers."
            )
        snapshots = {}
        for interface in ("Node", "Link"):
            try:
                result = subprocess.run(
                    [pw_cli, "ls", interface], env={**env, "LC_ALL": "C"},
                    stdin=subprocess.DEVNULL, capture_output=True, text=True,
                    timeout=2, check=False,
                )
            except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                raise RuntimeError(
                    "Could not verify MicYou's PipeWire audio route; the server was stopped to prevent audio from playing through your speakers."
                ) from exc
            if result.returncode:
                raise RuntimeError(
                    "Could not verify MicYou's PipeWire audio route; the server was stopped to prevent audio from playing through your speakers."
                )
            snapshots[interface] = result.stdout
        return _private_audio_route_state(cli_pid, snapshots["Node"], snapshots["Link"])

    async def _verify_private_audio_route(self, cli_pid, env):
        """Keep the server hidden until its only playback route is the private mic sink."""
        deadline = asyncio.get_running_loop().time() + 5.0
        consecutive_ready = 0
        while asyncio.get_running_loop().time() < deadline:
            state = await asyncio.to_thread(self._pw_audio_route_snapshot, cli_pid, env)
            if state == "unsafe":
                raise RuntimeError(
                    "MicYou's audio is not routed to its private virtual microphone. "
                    "The server was stopped to prevent audio from playing through your speakers."
                )
            if state == "ready":
                consecutive_ready += 1
                if consecutive_ready >= 2:
                    return
            else:
                consecutive_ready = 0
            await asyncio.sleep(0.1)
        raise RuntimeError(
            "MicYou could not verify its private PipeWire microphone route. "
            "The server was stopped to prevent audio from playing through your speakers."
        )

    def _prepare_fail_closed_audio_environment(self, env):
        if not self._require_private_audio_route:
            return env
        runtime = self.dependency.runtime_dir
        try:
            self._audio_guard_dir = tempfile.TemporaryDirectory(
                prefix=".audio-route-guard-", dir=runtime
            )
            config = Path(self._audio_guard_dir.name) / "alsa-fail-closed.conf"
            config.write_text(_FAIL_CLOSED_ALSA_CONFIG, encoding="ascii")
            config.chmod(0o600)
        except OSError as exc:
            self._cleanup_audio_guard()
            raise RuntimeError(
                "Could not prepare the private audio safety guard. The server was not started."
            ) from exc
        # This environment belongs only to the supervised MicYou process.
        # The pinned MicYou runtime replaces it with its virtual-sink config
        # after PipeWire setup succeeds. If setup is skipped or fails, ALSA's
        # default and PipeWire aliases resolve to silence instead of speakers.
        return {**env, "ALSA_CONFIG_PATH": str(config)}

    def _cleanup_audio_guard(self):
        guard, self._audio_guard_dir = self._audio_guard_dir, None
        if guard is not None:
            try:
                guard.cleanup()
            except OSError:
                _LOG.warning("Could not remove the private audio safety guard directory")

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
                    env = self._prepare_fail_closed_audio_environment(env)
                output_read, output_write = os.pipe()
                env["DECKY_MICYOU_STDOUT_FD"] = str(output_write)
                env["DECKY_MICYOU_DRAIN_FD"] = str(output_read)
                try:
                    self.process = await self._spawn_guardian(
                        executable, mode, env, pass_fds=(output_read, output_write))
                    os.close(output_write)
                    output_write = None
                    reader = asyncio.StreamReader()
                    transport, _ = await asyncio.get_running_loop().connect_read_pipe(
                        lambda: asyncio.StreamReaderProtocol(reader),
                        os.fdopen(output_read, "rb", buffering=0),
                    )
                    output_read = None
                    self._output_reader, self._output_transport = reader, transport
                except BaseException:
                    for fd in (output_read, output_write):
                        if fd is not None:
                            try:
                                os.close(fd)
                            except OSError:
                                pass
                    raise
                if self.dependency is not None and self.dependency.closed:
                    raise RuntimeError("MicYou plugin is unloading.")
                # The choice belongs to this child, never to the next start.
                self._stdout_task = asyncio.create_task(self._read_stdout(
                    self.process, self._output_reader,
                    remember_clients=remember_clients and self.history_path is not None,
                ))
                self.process.stdin.write(b"S")
                try:
                    startup = await asyncio.wait_for(self.process.stderr.readline(), self.START_TIMEOUT)
                except asyncio.TimeoutError:
                    raise RuntimeError("Timed out starting the MicYou server guardian.") from None
                if startup == b"busy\n":
                    raise RuntimeError("A MicYou server is already running or stopping. Retry after it stops.")
                ready = re.fullmatch(rb"started ([1-9][0-9]{0,9})\n", startup)
                if not ready:
                    raise RuntimeError("Could not start the MicYou server guardian or CLI.")
                self._cli_pid = int(ready[1])
                try:
                    self._cli_start = _process_start(Path("/proc") / str(self._cli_pid), self.process.pid)
                except _NETWORK_READ_ERRORS:
                    self._cli_start = None  # The server may run, but cannot advertise an endpoint.
                await asyncio.sleep(0.05)
                if self.process.returncode is not None:
                    raise RuntimeError(f"MicYou CLI exited during startup (code {self.process.returncode})")
                if self._require_private_audio_route and sys.platform.startswith("linux"):
                    await self._verify_private_audio_route(self._cli_pid, env)
                self._guardian_task = asyncio.create_task(self._monitor_guardian(self.process))
                return await self.get_status()
            except (Exception, asyncio.CancelledError) as exc:
                if not isinstance(exc, asyncio.CancelledError):
                    self.error = str(exc)
                await self._terminate()
                raise

    async def _read_stdout(self, proc, stream, *, remember_clients=False):
        pending = bytearray()
        discarding_oversized_line = False
        try:
            while True:
                chunk = await stream.read(4096)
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
                        line = pending.decode("utf-8", errors="replace").rstrip("\r")
                        self._record_started_listener(proc, line)
                        self._parse_connection_line(line, remember_clients=remember_clients)
                        pending.clear()
        except (asyncio.CancelledError, OSError):
            pass
        finally:
            if self._started_listener and self._started_listener[0] is proc:
                self._started_listener = None

    def _record_started_listener(self, proc, line):
        # v2.2.3's serve.rs prints the service.rs result only after startup
        # succeeds, even with --quiet. It gives the port, not the bound IP.
        if proc is not self.process or proc.returncode is not None:
            return
        match = re.fullmatch(r"(Server|Web server) started on port ([0-9]{1,5})", line)
        if not match:
            return
        mode = "web" if match[1] == "Web server" else "wifi"
        port = int(match[2])
        if mode == self.mode and 1 <= port <= (65535 if mode == "web" else 65534):
            self._started_listener = (proc, mode, port)

    def _clear_connection_state(self, state="waiting"):
        self.connection_state = {"state": state, "client_type": None, "label": None, "ip": None, "count": None}

    def _parse_connection_line(self, line, *, remember_clients=False):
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
        cli_pid, cli_start = self._cli_pid, self._cli_start
        # Keep the reader alive while the reaper waits: MicYou's SIGINT
        # cleanup may still be writing, and a full pipe would block it.
        if cli_pid and cli_start:
            if not await asyncio.to_thread(_reap_session, cli_pid, cli_start):
                self.error = "MicYou did not stop completely after the guardian failed. Reload Decky before retrying."
        self.process = None
        self._cli_pid = None
        self._cli_start = None
        self._stop_requested = False
        self.mode = None
        self._clear_connection_state()
        monitor, self._guardian_task = self._guardian_task, None
        if monitor and not monitor.done():
            monitor.cancel()
            await asyncio.gather(monitor, return_exceptions=True)
        reader = self._stdout_task
        self._stdout_task = None
        if reader and not reader.done():
            reader.cancel()
        if reader:
            await asyncio.gather(reader, return_exceptions=True)
        transport, self._output_transport = self._output_transport, None
        self._output_reader = None
        if transport is not None:
            transport.close()
        self._cleanup_audio_guard()

    async def _monitor_guardian(self, proc):
        code = await proc.wait()
        if self.process is not proc or self._stop_requested:
            return
        async with self._lock:
            if self.process is not proc or self._stop_requested:
                return
            cli_pid, cli_start = self._cli_pid, self._cli_start
            self.error = (f"MicYou guardian stopped unexpectedly (code {code})." if code < 0
                          else f"MicYou CLI exited unexpectedly (code {code})" if code else None)
            self.process = None
            self._cli_pid = None
            self._cli_start = None
            self.mode = None
            self._started_listener = None
            self._clear_connection_state("disconnected")
            self._guardian_task = None
            if cli_pid and cli_start:
                if not await asyncio.to_thread(_reap_session, cli_pid, cli_start):
                    self.error = "MicYou did not stop completely after the guardian failed. Reload Decky before retrying."
            reader = self._stdout_task
            self._stdout_task = None
            if reader and not reader.done():
                reader.cancel()
                await asyncio.gather(reader, return_exceptions=True)
            transport, self._output_transport = self._output_transport, None
            self._output_reader = None
            if transport is not None:
                transport.close()
            self._cleanup_audio_guard()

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

    async def get_connection_details(self, mode=None, port=None):
        mode = self.mode if mode is None else mode
        started = self._started_listener
        cli_pid = self._cli_pid
        cli_start = self._cli_start
        if self._lock.locked() or not started or cli_pid is None or not cli_start or mode != self.mode:
            return None
        proc, started_mode, started_port = started
        if proc is not self.process or proc.returncode is not None or mode != started_mode:
            return None
        # A caller cannot override the bound port. Tolerate legacy callers
        # only if their explicit port matches the one announced by the child.
        if port is not None and (type(port) is not int or port != started_port):
            return None
        endpoints = await asyncio.to_thread(_verified_endpoints, cli_pid, mode, started_port,
                                            guardian_pid=proc.pid, child_start=cli_start)
        if (endpoints is None or (mode == "wifi" and not endpoints) or self._lock.locked()
                or self._started_listener is not started or self.process is not proc or proc.returncode is not None
                or self._cli_pid != cli_pid or self._cli_start != cli_start or self.mode != mode):
            return None
        return {"mode": mode, "endpoints": endpoints}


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
