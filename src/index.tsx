import { QRCodeSVG } from "qrcode.react";
import { ButtonItem, PanelSection, PanelSectionRow, ToggleField } from "@decky/ui";
import { callable, definePlugin } from "@decky/api";
import { useEffect, useRef, useState } from "react";
import { FaMicrophone } from "react-icons/fa";

type Mode = "wifi" | "web";
type Connection = { state: "waiting" | "connected" | "disconnected" | "unknown"; client_type: "native" | "web" | null; label: string | null; ip: string | null; count: number | null };
type Status = { status: "stopped" | "running" | "error"; mode: Mode | null; error: string | null; connection: Connection; history_persistence_available: boolean; history_warning: string | null };

type Endpoint = { host: string; port: number; interfaces: string[] };
type WebEndpoint = Endpoint & { url: string };
type Details = { mode: "wifi"; endpoints: Endpoint[] } | { mode: "web"; endpoints: WebEndpoint[] };

type DependencyPhase = "preparing" | "downloading" | "verifying" | "installing" | "ready" | "error" | "closed";
type DependencyStatus = { phase: DependencyPhase; error: string | null; retryable: boolean };
const dependencyLabels: Record<DependencyPhase, string> = {
  preparing: "Preparing MicYou setup…",
  downloading: "Downloading MicYou…",
  verifying: "Verifying MicYou…",
  installing: "Installing MicYou for Decky Mobile Mic…",
  ready: "MicYou is verified and ready.",
  error: "MicYou setup could not finish.",
  closed: "Decky Mobile Mic is unloading.",
};
const getDependencyStatus = callable<[], DependencyStatus>("get_dependency_status");
const retryDependency = callable<[], DependencyStatus>("retry_dependency");
const getStatus = callable<[], Status>("get_status");
const startServer = callable<[mode: Mode, rememberClients: boolean], Status>("start_server");
const stopServer = callable<[], Status>("stop_server");
const getDetails = callable<[mode: Mode, port?: number], Details | null>("get_connection_details");
type HistoryRow = { key: string; client_type: "native" | "web"; label?: string; ip?: string; first_seen: number; last_seen: number; alias: string };
const getHistory = callable<[], HistoryRow[]>("get_client_history");
const setAlias = callable<[key: string, alias: string], HistoryRow[]>("set_client_alias");
const clearHistory = callable<[], HistoryRow[]>("clear_client_history");

const rpc = { getStatus, getDetails, getHistory, getDependencyStatus, retryDependency };
type Snapshot = {
  status: Status | null;
  details: Details | null;
  error: string | null;
  busy: boolean;
  history: HistoryRow[];
  historyError: string | null;
  dependency: DependencyStatus | null;
  dependencyError: string | null;
  retrying: boolean;
};
const initialSnapshot: Snapshot = {
  status: null, details: null, error: null, busy: false, history: [], historyError: null,
  dependency: null, dependencyError: null, retrying: false,
};

// Keep this module self-contained: the relinkable wrapper ships this source file.
function createFrontendCoordinator(api: typeof rpc, publish: (snapshot: Snapshot) => void, readDeadline = 3000) {
  let state = initialSnapshot;
  let active = true;
  const update = (patch: Partial<Snapshot>) => {
    if (active) publish(state = { ...state, ...patch });
  };

  // A mutation invalidates older reads without having to wait for their RPCs.
  // An old read's finally must not release a newer read's slot.
  const lane = () => {
    type Ticket = { timer?: ReturnType<typeof setTimeout> };
    let pending: Ticket | undefined;
    return {
      invalidate: () => { clearTimeout(pending?.timer); pending = undefined; },
      async read(blocked: boolean, work: (current: () => boolean) => Promise<void>, expire?: () => void) {
        if (!active || blocked || pending) return;
        const token: Ticket = pending = {};
        let expired = false;
        const current = () => active && pending === token && !expired;
        if (expire) token.timer = setTimeout(() => {
          if (!current()) return;
          // Ignore late data, but hold the slot until the RPC actually settles.
          expired = true;
          expire();
        }, readDeadline);
        try { await work(current); }
        finally {
          clearTimeout(token.timer);
          if (pending === token) pending = undefined;
        }
      },
    };
  };
  const server = lane(), addresses = lane(), history = lane(), dependency = lane();
  let historyWrites = 0;
  let historyQueue = Promise.resolve();

  const refreshHistory = () => history.read(state.busy || historyWrites > 0, async current => {
    try {
      const rows = await api.getHistory();
      if (current()) update({ history: rows });
    } catch { /* Saved rows can still be displayed; live presence comes from status. */ }
  });
  const refreshDependency = () => dependency.read(state.busy || state.retrying, async current => {
    try {
      const next = await api.getDependencyStatus();
      if (current()) update({ dependency: next, dependencyError: null });
    } catch {
      if (current()) update({ dependency: null, dependencyError: "Could not check MicYou setup. Waiting for the Decky backend…" });
    }
  });
  const refreshDetails = (mode: Mode) => addresses.read(false, async current => {
    try {
      const next = await api.getDetails(mode);
      if (next && next.mode !== mode) throw new Error("Connection details did not match the running mode.");
      if (current()) update({ details: next, error: null });
    } catch (e) {
      if (current()) update({ details: null, error: String(e) });
    }
  }, () => update({ details: null, error: "Connection address check timed out." }));
  const applyStatus = (status: Status) => {
    const mode = status.status === "running" ? status.mode : null;
    const sameMode = !state.busy && mode !== null && state.status?.status === "running" && state.status.mode === mode;
    if (!sameMode) addresses.invalidate();
    update({ status, busy: false, details: sameMode ? state.details : null, error: sameMode ? state.error : null });
    if (mode && !sameMode) void refreshDetails(mode);
  };
  const statusFailed = (e: unknown) => {
    addresses.invalidate();
    update({ status: null, busy: false, details: null, error: String(e) });
  };
  const refreshServer = () => server.read(state.busy, async current => {
    try {
      const next = await api.getStatus();
      if (current()) applyStatus(next);
    } catch (e) { if (current()) statusFailed(e); }
  }, () => statusFailed("Client status check timed out."));
  const refreshMaintenance = () => {
    const mode = !state.busy && state.status?.status === "running" ? state.status.mode : null;
    return Promise.all([mode ? refreshDetails(mode) : undefined, refreshHistory(), refreshDependency()]);
  };

  const action = async (fn: () => Promise<Status>) => {
    if (!active || state.busy || state.retrying) return;
    server.invalidate();
    addresses.invalidate();
    history.invalidate();
    dependency.invalidate(); // retryable is conditional on the server not being active
    update({ busy: true, details: null, error: null });
    try {
      const next = await fn();
      if (active) applyStatus(next);
    } catch (e) { if (active) statusFailed(e); }
    void refreshHistory();
    void refreshDependency();
  };
  const retrySetup = async () => {
    if (!active || state.busy || state.retrying || !state.status || state.status.status === "running" ||
        state.dependency?.phase !== "error" || !state.dependency.retryable) return;
    dependency.invalidate();
    update({ retrying: true, dependencyError: null });
    try { update({ dependency: await api.retryDependency() }); }
    catch { update({ dependency: null, dependencyError: "Could not request MicYou setup. Waiting for the Decky backend…" }); }
    finally { update({ retrying: false }); }
  };
  const mutateHistory = (fn: () => Promise<HistoryRow[]>) => {
    if (!active) return historyQueue;
    history.invalidate();
    historyWrites++;
    historyQueue = historyQueue.then(async () => {
      if (!active) return;
      try { update({ history: await fn(), historyError: null }); }
      catch (e) { update({ historyError: String(e) }); }
      finally { historyWrites--; }
    });
    return historyQueue;
  };
  return {
    refreshServer, refreshMaintenance, action, retrySetup, mutateHistory,
    dispose: () => { active = false; server.invalidate(); addresses.invalidate(); },
  };
}

const clientColors = { disconnected: "#aeb6bf", waiting: "#ffca73", connected: "#80d89a", unknown: "#ff9b94" };
const hasWebClients = (count: number | null) => count !== null && Number.isSafeInteger(count) && count > 0;
function clientStatus(status: Status | null, busy: boolean) {
  if (busy) return { state: "waiting", label: status?.status === "running" ? "Stopping server…" : "Starting server…" } as const;
  if (status?.status === "error") return { state: "unknown", label: "Server error — see Diagnostics" } as const;
  if (status?.status === "stopped") return { state: "disconnected", label: "No client connected" } as const;
  if (status?.status === "running" && (status.mode === "wifi" || status.mode === "web")) {
    const connection = status.connection;
    if (connection?.state === "waiting") return { state: "waiting", label: "Waiting for MicYou connection" } as const;
    if (connection?.state === "disconnected") return { state: "disconnected", label:
      status.mode === "web" ? "No browser clients connected" : "No client connected" } as const;
    if (connection?.state === "connected") {
      if (status.mode === "wifi" && connection.client_type === "native") return { state: "connected", label: "MicYou app connected" } as const;
      if (status.mode === "web" && connection.client_type === "web" && hasWebClients(connection.count)) return {
        state: "connected", label: connection.count === 1 ? "1 browser client connected" : `${connection.count} browser clients connected`,
      } as const;
    }
  }
  return { state: "unknown", label: "Connection unknown" } as const;
}

const rowText = { padding: "8px 12px", overflowWrap: "anywhere" } as const;

function ClientIndicator({ status, busy }: { status: Status | null; busy: boolean }) {
  const { state, label } = clientStatus(status, busy);
  return <PanelSectionRow><div style={rowText}>
    <div role="status" aria-atomic="true" style={{ display: "flex", alignItems: "baseline", gap: "8px", fontWeight: "bold", fontSize: "16px" }}>
      <span aria-hidden="true" style={{ color: clientColors[state], flexShrink: 0 }}>●</span>
      <span>Client: {label}</span>
    </div>
    <div style={{ marginTop: "4px" }}>Connected does not mean audio is audible.</div>
  </div></PanelSectionRow>;
}

function historyPresence(row: HistoryRow, status: Status | null): "Online" | "Offline" | "Unknown" {
  if (!status || (status.status === "running" && (!status.connection || status.connection.state === "unknown"))) return "Unknown";
  const connection = status.connection;
  // History RPCs return stored records independently of the server poll. Use
  // the current status for live presence/count, not the history RPC's flags.
  if (status.status !== "running" || connection.state !== "connected" || connection.client_type !== row.client_type) return "Offline";
  if (row.client_type === "web") return hasWebClients(connection.count) ? "Online" : "Unknown";
  return (row.label ?? null) === connection.label && (row.ip ?? null) === connection.ip ? "Online" : "Offline";
}

function isIPv4Endpoint({ host, port }: Endpoint) {
  return /^(?:0|[1-9][0-9]{0,2})(?:\.(?:0|[1-9][0-9]{0,2})){3}$/.test(host) &&
    host.split(".").every(part => Number(part) <= 255) && Number.isInteger(port) && port > 0 && port <= 65535;
}

function ConnectionAddresses({ mode, details }: { mode: Mode; details: Details | null }) {
  if (mode === "wifi") {
    const endpoint = details?.mode === "wifi" && details.endpoints.length === 1 ? details.endpoints[0] : null;
    return <PanelSectionRow><div style={rowText}>
      <b>MicYou app / Wi-Fi</b><br />Open MicYou on your phone and use discovery on the same local network.
      {endpoint && isIPv4Endpoint(endpoint) && <div>Manual host: {endpoint.host}<br />Port: {endpoint.port}</div>}
    </div></PanelSectionRow>;
  }

  const endpoint = details?.mode === "web" && details.endpoints.length === 1 ? details.endpoints[0] : null;
  if (!endpoint || !isIPv4Endpoint(endpoint) || endpoint.url !== `https://${endpoint.host}:${endpoint.port}`) {
    return <PanelSectionRow><div style={rowText}>
      <b>Phone browser / Web</b><br />No verified IPv4 address is available for a QR code. Check that the Deck and phone are on the same local network with IPv4, or use MicYou app / Wi-Fi.
    </div></PanelSectionRow>;
  }
  const { url } = endpoint;
  return <PanelSectionRow><div style={{ ...rowText, textAlign: "center" }}>
    <b>Phone browser / Web</b><br />Scan with your phone’s camera, or enter the HTTPS address in its browser.
    <div style={{ margin: "8px auto", width: 176, maxWidth: "100%", lineHeight: 0 }}>
      <QRCodeSVG value={url} size={176} marginSize={4} level="M" bgColor="#ffffff" fgColor="#000000"
        style={{ display: "block", width: "100%", height: "auto" }}
        xmlns="http://www.w3.org/2000/svg" title="QR code for the Web connection" aria-label="QR code for the Web connection" />
    </div>
    <div>{url}</div>
    <div style={{ marginTop: "4px" }}>This QR is not for native MicYou-app pairing.</div>
  </div></PanelSectionRow>;
}

function Diagnostics({ status, busy, error, expanded, toggle }: {
  status: Status | null; busy: boolean; error: string | null; expanded: boolean; toggle: () => void;
}) {
  const running = status?.status === "running";
  return <>
    <PanelSectionRow><ButtonItem layout="below" aria-expanded={expanded} onClick={toggle}>
      {expanded ? "Hide Diagnostics" : "Show Diagnostics"}
    </ButtonItem></PanelSectionRow>
    {expanded && <PanelSectionRow><div style={rowText}>
      <div>Server process: {busy ? running ? "Stopping…" : "Starting…" : !status ? "Unknown" : running ? "Running" : status.status === "error" ? "Error" : "Stopped"}{running && !busy && status.mode ? ` (${status.mode})` : ""}.</div>
      {running && !busy && <div>Client telemetry: {status.connection?.state ?? "unknown"}.</div>}
      {(error || status?.error) && <div role="alert" style={{ color: "#ffb4ab" }}>{error || status?.error}</div>}
    </div></PanelSectionRow>}
  </>;
}

function Content() {
  const [mode, setMode] = useState<Mode | null>(null);
  const [trustedNetwork, setTrustedNetwork] = useState(false);
  const [rememberClients, setRememberClients] = useState(false);
  const [diagnostics, setDiagnostics] = useState(false);
  const [snapshot, setSnapshot] = useState(initialSnapshot);
  const { status, details, error, busy, history, historyError, dependency, dependencyError, retrying } = snapshot;
  const controller = useRef<ReturnType<typeof createFrontendCoordinator> | null>(null);

  useEffect(() => {
    const session = controller.current = createFrontendCoordinator(rpc, setSnapshot);
    const { refreshServer, refreshMaintenance } = session;
    setSnapshot(initialSnapshot);
    void refreshServer();
    void refreshMaintenance();
    const statusTimer = window.setInterval(refreshServer, 1000);
    const maintenanceTimer = window.setInterval(refreshMaintenance, 2000);
    return () => {
      session.dispose();
      controller.current = null;
      window.clearInterval(statusTimer);
      window.clearInterval(maintenanceTimer);
    };
  }, []);

  const running = status?.status === "running";
  const dependencyReady = dependency?.phase === "ready" && !retrying;
  const activeMode = running ? status.mode : mode;
  const chooseMode = (next: Mode) => {
    setMode(next);
    setTrustedNetwork(false);
    setRememberClients(false);
  };
  const toggleServer = () => {
    const action = controller.current?.action;
    if (!action || busy || !status) return;
    if (running) { void action(stopServer); return; }
    if (!dependencyReady) return;
    if (!mode || !trustedNetwork) return;
    const saveHistory = rememberClients && status.history_persistence_available;
    setTrustedNetwork(false);
    setRememberClients(false);
    void action(() => startServer(mode, saveHistory));
  };
  const connection = status?.connection;
  return <PanelSection title="Decky Mobile Mic">
    <ClientIndicator status={status} busy={busy} />
    <PanelSectionRow><div role="status" style={{ padding: "8px 12px" }}>{retrying ? "Requesting MicYou setup…" : dependency ? dependencyLabels[dependency.phase] : "Checking MicYou setup…"}</div></PanelSectionRow>
    {(dependencyError || dependency?.error) && <PanelSectionRow><div role="alert" style={{ color: "#ffb4ab", padding: "8px 12px", overflowWrap: "anywhere" }}>{dependencyError || dependency?.error}</div></PanelSectionRow>}
    {!running && dependency?.phase === "error" && dependency.retryable && <PanelSectionRow><ButtonItem layout="below" disabled={!status || busy || retrying} onClick={() => void controller.current?.retrySetup()}>Retry MicYou setup</ButtonItem></PanelSectionRow>}
    <PanelSectionRow><ButtonItem layout="below" disabled={busy || running} onClick={() => chooseMode("wifi")}>MicYou app / Wi-Fi{mode === "wifi" ? " ✓" : ""}</ButtonItem></PanelSectionRow>
    <PanelSectionRow><ButtonItem layout="below" disabled={busy || running} onClick={() => chooseMode("web")}>Phone browser / Web{mode === "web" ? " ✓" : ""}</ButtonItem></PanelSectionRow>
    <PanelSectionRow><div style={{ padding: "8px 12px" }}>
      {activeMode === "wifi" ? "Wi-Fi audio is not encrypted. MicYou does not authenticate phones." : activeMode === "web" ? "Web uses HTTPS with a self-signed certificate. HTTPS and the QR code do not authenticate phones." : "MicYou does not authenticate phones in either mode."}{" "}
      MicYou advertises the server on the local network and may listen on multiple network interfaces. Anyone who can reach the server could send audio. Use only on a trusted network, do not expose it to the internet, and stop it when finished.
    </div></PanelSectionRow>
    {!running && mode !== null && <PanelSectionRow><ToggleField label="I am on a trusted network" checked={trustedNetwork} disabled={busy} onChange={setTrustedNetwork} /></PanelSectionRow>}
    {!running && mode !== null && status?.history_persistence_available && <PanelSectionRow><ToggleField label="Save client history for this session" description="Off by default. Keeps up to 128 most recently seen entries on this device, including connection times and app platform and IP address." checked={rememberClients} disabled={busy} onChange={setRememberClients} /></PanelSectionRow>}
    <PanelSectionRow><ButtonItem layout="below" disabled={!status || busy || (!running && (!dependencyReady || mode === null || !trustedNetwork))} onClick={toggleServer}>{busy ? "Please wait…" : running ? "Stop server" : !status ? "Server status unavailable" : !dependencyReady ? "MicYou setup required" : mode === null ? "Select a connection mode" : `Start ${mode === "wifi" ? "Wi-Fi" : "Web"}`}</ButtonItem></PanelSectionRow>
    {running && !busy && status.mode && <ConnectionAddresses mode={status.mode} details={details} />}
    <Diagnostics status={status} busy={busy} error={error} expanded={diagnostics} toggle={() => setDiagnostics(open => !open)} />
    {status && !status.history_persistence_available && <PanelSectionRow><div role="alert" style={{ color: "#ffb4ab", padding: "8px 12px", overflowWrap: "anywhere" }}>{status.history_warning || "Client history storage is unavailable; history changes will not persist."}</div></PanelSectionRow>}
    <PanelSectionRow><div style={{ padding: "8px 12px" }}><b>Client history</b>
      {history.map(row => {
        const presence = historyPresence(row, busy ? null : status);
        const color = presence === "Online" ? "#80c080" : "#999";
        return <div key={row.key} style={{ padding: "6px 0", color }}>
          <span aria-label={presence}>●</span> <span>{presence}</span>{" "}
          {row.alias || (row.client_type === "web" ? "Browser clients" : `${row.label || "MicYou Mobile"} · ${row.ip || "IP unavailable"}`)}
          {row.client_type === "web" && presence === "Online" ? ` (${connection?.count})` : ""}<br />
          <input aria-label="Client alias" defaultValue={row.alias} maxLength={80} placeholder="Local alias" onBlur={e => {
            const alias = e.currentTarget.value;
            if (alias !== row.alias) void controller.current?.mutateHistory(() => setAlias(row.key, alias));
          }} style={{ width: "100%" }} />
        </div>;
      })}
      <ButtonItem layout="below" onClick={() => void controller.current?.mutateHistory(clearHistory)}>Clear client history</ButtonItem>
      <div>If saving is on for this session, clearing history does not turn it off. New activity may be saved.</div>
      {historyError && <div role="alert" style={{ color: "#ffb4ab", overflowWrap: "anywhere" }}>{historyError}</div>}
    </div></PanelSectionRow>
  </PanelSection>;
}
export default definePlugin(() => ({ name: "Decky Mobile Mic", titleView: <>Decky Mobile Mic</>, content: <Content />, icon: <FaMicrophone /> }));
