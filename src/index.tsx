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
const endpointKey = ({ url, interfaces }: WebEndpoint) => JSON.stringify([url, interfaces]);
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
  selectedEndpoint: string | null;
  error: string | null;
  busy: boolean;
  history: HistoryRow[];
  historyError: string | null;
  dependency: DependencyStatus | null;
  dependencyError: string | null;
  retrying: boolean;
};
const initialSnapshot: Snapshot = {
  status: null, details: null, selectedEndpoint: null, error: null, busy: false, history: [], historyError: null,
  dependency: null, dependencyError: null, retrying: false,
};

// Keep this module self-contained: the relinkable wrapper ships this source file.
function createFrontendCoordinator(api: typeof rpc, publish: (snapshot: Snapshot) => void) {
  let state = initialSnapshot;
  let active = true;
  const update = (patch: Partial<Snapshot>) => {
    if (active) publish(state = { ...state, ...patch });
  };

  // A mutation invalidates older reads without having to wait for their RPCs.
  // An old read's finally must not release a newer read's slot.
  const lane = () => {
    let pending: symbol | undefined;
    return {
      invalidate: () => { pending = undefined; },
      async read(blocked: boolean, work: (current: () => boolean) => Promise<void>) {
        if (!active || blocked || pending) return;
        const token = pending = Symbol();
        try { await work(() => active && pending === token); }
        finally { if (pending === token) pending = undefined; }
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
      if (current()) update({ details: next, error: null, selectedEndpoint:
        next?.mode === "web" && next.endpoints.some(endpoint => endpointKey(endpoint) === state.selectedEndpoint)
          ? state.selectedEndpoint : null });
    } catch (e) {
      if (current()) update({ details: null, selectedEndpoint: null, error: String(e) });
    }
  });
  const applyStatus = (status: Status) => {
    const mode = status.status === "running" ? status.mode : null;
    const sameMode = mode !== null && state.status?.status === "running" && state.status.mode === mode;
    if (!sameMode) addresses.invalidate();
    update({ status, busy: false, details: sameMode ? state.details : null,
      selectedEndpoint: sameMode ? state.selectedEndpoint : null, error: sameMode ? state.error : null });
    if (mode) void refreshDetails(mode);
  };
  const statusFailed = (e: unknown) => {
    addresses.invalidate();
    update({ status: null, busy: false, details: null, selectedEndpoint: null, error: String(e) });
  };
  const refreshServer = () => server.read(state.busy, async current => {
    try {
      const next = await api.getStatus();
      if (current()) applyStatus(next);
    } catch (e) { if (current()) statusFailed(e); }
  });

  const action = async (fn: () => Promise<Status>) => {
    if (!active || state.busy || state.retrying) return;
    server.invalidate();
    addresses.invalidate();
    history.invalidate();
    dependency.invalidate(); // retryable is conditional on the server not being active
    update({ busy: true, details: null, selectedEndpoint: null, error: null });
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
    refresh: () => Promise.all([refreshServer(), refreshHistory(), refreshDependency()]),
    action, retrySetup, mutateHistory,
    selectEndpoint: (key: string) => {
      if (!state.busy && state.details?.mode === "web" && state.details.endpoints.some(endpoint => endpointKey(endpoint) === key)) {
        update({ selectedEndpoint: key });
      }
    },
    dispose: () => { active = false; },
  };
}

function clientLabel(connection: Connection | undefined) {
  if (!connection || connection.state === "unknown") return "Connection unknown";
  if (connection.state === "waiting") return "Waiting for MicYou connection";
  if (connection.client_type === "web") {
    if (connection.state === "disconnected") return "No browser clients connected";
    if (!connection.count) return "Connection unknown";
    return connection.count === 1 ? "1 browser client connected" : `${connection.count} browser clients connected`;
  }
  if (connection.client_type === "native" && connection.state === "connected") {
    return `${connection.label || "MicYou Mobile"} · ${connection.ip || "IP unavailable"}`;
  }
  return "No client connected";
}

function historyPresence(row: HistoryRow, status: Status | null): "Online" | "Offline" | "Unknown" {
  if (!status || (status.status === "running" && (!status.connection || status.connection.state === "unknown"))) return "Unknown";
  const connection = status.connection;
  // History RPCs return stored records independently of the server poll. Use
  // the current status for live presence/count, not the history RPC's flags.
  if (status.status !== "running" || connection.state !== "connected" || connection.client_type !== row.client_type) return "Offline";
  if (row.client_type === "web") return connection.count ? "Online" : "Unknown";
  return (row.label ?? null) === connection.label && (row.ip ?? null) === connection.ip ? "Online" : "Offline";
}

function ConnectionAddresses({ mode, details, selectedEndpoint, selectEndpoint }: {
  mode: Mode; details: Details | null; selectedEndpoint: string | null; selectEndpoint: (key: string) => void;
}) {
  const textStyle = { padding: "8px 12px", overflowWrap: "anywhere" } as const;
  if (!details?.endpoints.length || details.mode !== mode) return <PanelSectionRow><div role="status" style={textStyle}>
    No connection address verified yet. {mode === "wifi"
      ? "Open MicYou on your phone on the same LAN; try discovery or enter the server address and port if you know them."
      : "If you know the Deck’s address and MicYou Web port, you can enter the HTTPS address in your phone’s browser."}
  </div></PanelSectionRow>;
  if (details.mode === "wifi") return <PanelSectionRow><div style={textStyle}>
    <b>MicYou app / Wi-Fi</b><br />Open MicYou on your phone on the same LAN; discover the server or enter its address and port manually.
    <ul>{details.endpoints.map(({ host, port, interfaces }) => <li key={host}>
      {host.includes(":") ? `[${host}]` : host}:{port} ({interfaces.join(", ")})
    </li>)}</ul>
  </div></PanelSectionRow>;

  const { endpoints } = details;
  const chosen = endpoints.length === 1 ? endpoints[0] : endpoints.find(endpoint => endpointKey(endpoint) === selectedEndpoint);
  return <>
    <PanelSectionRow><div style={textStyle}><b>Browser / Web</b><br />
      {endpoints.length > 1 ? "Choose the address on your phone’s network to show its QR code, or enter that HTTPS address manually."
        : "Scan the QR code or enter the HTTPS address in your phone’s browser."}
    </div></PanelSectionRow>
    {endpoints.length > 1 && endpoints.map(endpoint => {
      const key = endpointKey(endpoint);
      return <PanelSectionRow key={key}><ButtonItem layout="below" onClick={() => selectEndpoint(key)}>
        <span style={{ overflowWrap: "anywhere" }}>{endpoint.url} ({endpoint.interfaces.join(", ")}){chosen === endpoint ? " ✓" : ""}</span>
      </ButtonItem></PanelSectionRow>;
    })}
    {chosen && <PanelSectionRow><div style={{ ...textStyle, textAlign: "center" }}>
      {chosen.url}<br />
      <div style={{ margin: "10px auto", background: "white", display: "inline-block", lineHeight: 0 }}>
        <QRCodeSVG value={chosen.url} size={176} marginSize={4} level="M" bgColor="#ffffff" fgColor="#000000"
          xmlns="http://www.w3.org/2000/svg" title={`QR code for browser URL ${chosen.url}`}
          aria-label={`QR code for browser URL ${chosen.url}`} />
      </div><br />This QR is not for native MicYou-app pairing.
    </div></PanelSectionRow>}
  </>;
}

function Content() {
  const [mode, setMode] = useState<Mode | null>(null);
  const [trustedNetwork, setTrustedNetwork] = useState(false);
  const [rememberClients, setRememberClients] = useState(false);
  const [snapshot, setSnapshot] = useState(initialSnapshot);
  const { status, details, selectedEndpoint, error, busy, history, historyError, dependency, dependencyError, retrying } = snapshot;
  const controller = useRef<ReturnType<typeof createFrontendCoordinator> | null>(null);

  useEffect(() => {
    const session = controller.current = createFrontendCoordinator(rpc, setSnapshot);
    const { refresh } = session;
    setSnapshot(initialSnapshot);
    void refresh();
    const timer = window.setInterval(refresh, 2000);
    return () => { session.dispose(); controller.current = null; window.clearInterval(timer); };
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
  const connectionLabel = clientLabel(connection);
  return <PanelSection title="Decky Mobile Mic">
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
    <PanelSectionRow><div role="status" style={{ padding: "8px 12px", lineHeight: 1.4 }}>Server process: {busy ? running ? "Stopping…" : "Starting…" : !status ? "Unknown" : running ? "Running" : status.status === "error" ? "Error" : "Stopped"}{running && !busy && status.mode ? ` (${status.mode})` : ""}.</div></PanelSectionRow>
    <PanelSectionRow><div role="status" style={{ padding: "8px 12px", lineHeight: 1.4 }}>Client: {running && !busy ? connectionLabel : !status || busy ? "Connection unknown" : "Not available while server is stopped"}. Connected does not mean audio is audible.</div></PanelSectionRow>
    {running && !busy && status.mode && <ConnectionAddresses mode={status.mode} details={details} selectedEndpoint={selectedEndpoint}
      selectEndpoint={key => controller.current?.selectEndpoint(key)} />}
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
    {(error || status?.error) && <PanelSectionRow><div role="alert" style={{ color: "#ffb4ab", padding: "8px 12px", overflowWrap: "anywhere" }}>{error || status?.error}</div></PanelSectionRow>}
  </PanelSection>;
}
export default definePlugin(() => ({ name: "Decky Mobile Mic", titleView: <>Decky Mobile Mic</>, content: <Content />, icon: <FaMicrophone /> }));
