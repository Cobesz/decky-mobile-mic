# Guardian lifetime and recovery

## What went wrong

The guardian was the only owner of MicYou’s lifetime. It set itself as a child subreaper, held the runtime lock and started the CLI in a new session. Normal stop and backend exit worked: the backend closed the guardian’s stdin, the guardian sent `SIGINT` to the CLI, the CLI ran MicYou’s cleanup and the guardian killed any remaining group members.

If the guardian itself was killed with `SIGKILL` or by the OOM killer, that Python `finally` block never ran. The CLI stayed alive in its own session, kept the port open and kept its `pw-loopback` helper. The backend had no handle to the CLI session, so the UI showed a stopped/error state while the microphone listener remained reachable. A later Start failed because the port was still in use.

There was a second, less obvious failure mode: the CLI’s stdout was a pipe owned by the guardian. When the guardian died, the read end disappeared. The real MicYou CLI prints `Stopping server...` during its `SIGINT` cleanup; a write to the broken pipe fails and the cleanup can be lost even if the signal was delivered.

## The fix

1. **Parent-death signal.** The guardian sets `PR_SET_PDEATHSIG` to `SIGINT` in the CLI child before `exec`. If the guardian disappears, the kernel delivers `SIGINT` to the CLI immediately. `SIGINT` is deliberate: MicYou handles it as its graceful stop, restores the previous default source and removes its virtual devices.
2. **A stable output pipe.** The backend creates the CLI output pipe and passes the write end to the guardian and the read end to both the guardian (as a duplicate) and its own reader. The CLI writes directly to the backend’s pipe, not through the guardian. If the guardian dies, the backend still holds the read end, so MicYou can print and complete cleanup. If the backend dies instead, the guardian keeps a duplicate read end and drains it while it stops the CLI.
3. **Scoped recovery.** The backend watches the guardian. On an unexpected guardian exit it marks the status as an error, waits briefly for the CLI’s own `SIGINT` cleanup, then finds every process whose **session ID** is the recorded CLI PID and whose start time is not older than that CLI. It signals each one through a `pidfd` after re-checking its start time and session. A recycled PID cannot be targeted, and processes outside that session are never touched. The CLI is a session leader and all its helpers inherit the session, so this covers `pw-loopback` and any other helper.
4. **State reset.** After recovery the backend clears the process, mode and listener state but keeps the error visible. Start is available again; a new guardian can acquire the freed lock and bind the port.

## Evidence

- `tests/test_server_guardian.py::test_guardian_sigkill_sends_sigint_for_graceful_cleanup` kills only the guardian and proves that the CLI receives `SIGINT` and completes its cleanup path.
- `tests/test_server_guardian.py::test_guardian_sigkill_reaps_cli_and_helper_and_allows_restart` uses a CLI that ignores `SIGINT`, kills the guardian, and proves that the CLI and its listener are gone, that an unrelated process in another session survives, that status is an error, and that a new server can bind the same port.
- The full Linux suite passed with 122 tests. In a separate manual check outside the repository, the exact official v2.2.3 AppImage was run through the real guardian in isolated PipeWire/PulseAudio: after `SIGKILL` of the guardian, the CLI printed `Stopping server...`, the virtual source and sink disappeared, the default source returned to the previous value and the port was closed. That manual check is not reproducible from CI and is not counted as an automated test.
- The output-pipe change is covered by the backend-sigkill tests: the guardian now drains the duplicate pipe while the backend is gone, so MicYou’s shutdown output is not broken by the backend’s death.

## Limits

- If the guardian dies during the narrow startup window before the backend has recorded the CLI PID, the backend cannot run session recovery. The kernel’s `SIGINT` is then the only cleanup path. In that pre-start window the observed startup sequence has not yet created the listener or `pw-loopback` helper; a virtual sink object may remain until MicYou’s next setup removes a stale sink by name. This is a reasoned limit, not a test guarantee.
- A process outside the CLI’s session is never treated as ours. The recovery intentionally does not scan by executable name.
- The recovery is not a substitute for normal **Stop**. It is only used when the guardian did not exit through the requested path.
- Recovery of the original default input after a hard kill depends on MicYou’s `SIGINT` handler. If that handler did not run, the user may need to restore the input manually, as documented in the user guide.
