import { QRCodeSVG } from "qrcode.react";
import { ButtonItem, PanelSection, PanelSectionRow, ToggleField } from "@decky/ui";
import { callable, definePlugin } from "@decky/api";
import { useEffect, useRef, useState } from "react";
import { FaMicrophone } from "react-icons/fa";

type Mode = "wifi" | "web";
type Connection = { state: "waiting" | "connected" | "disconnected" | "unknown"; client_type: "native" | "web" | null; label: string | null; ip: string | null; count: number | null };
type Status = { status: "stopped" | "running" | "error"; mode: Mode | null; error: string | null; connection: Connection; history_persistence_available: boolean; history_warning: string | null };
const initialConnection: Connection = { state: "waiting", client_type: null, label: null, ip: null, count: null };
type Details = { mode: Mode; host: string; port: number; url?: string };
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
const getDetails = callable<[mode: Mode, port?: number], Details>("get_connection_details");
type HistoryRow = { key: string; client_type: "native" | "web"; label?: string; ip?: string; first_seen: number; last_seen: number; alias: string; online: boolean; count?: number };
const getHistory = callable<[], HistoryRow[]>("get_client_history");
const setAlias = callable<[key: string, alias: string], HistoryRow[]>("set_client_alias");
const clearHistory = callable<[], HistoryRow[]>("clear_client_history");

function Content() {
  const [history, setHistory] = useState<HistoryRow[]>([]);
  useEffect(() => { void getHistory().then(setHistory).catch(() => setHistory([])); }, []);
  const [mode, setMode] = useState<Mode | null>(null);
  const [trustedNetwork, setTrustedNetwork] = useState(false);
  const [rememberClients, setRememberClients] = useState(false);
  const [status, setStatus] = useState<Status>({ status: "stopped", mode: null, error: null, connection: initialConnection, history_persistence_available: true, history_warning: null });
  const [details, setDetails] = useState<Details | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [dependency, setDependency] = useState<DependencyStatus | null>(null);
  const [dependencyError, setDependencyError] = useState<string | null>(null);
  const [retrying, setRetrying] = useState(false);
  const mounted = useRef(true);
  const locked = useRef(false);
  const dependencyRevision = useRef(0);
  const retryPending = useRef(false);

  useEffect(() => {
    mounted.current = true;
    let active = true;
    let pending = false;
    let dependencyPolling = false;
    const refreshDependency = async () => {
      if (dependencyPolling || retryPending.current) return;
      dependencyPolling = true;
      const revision = dependencyRevision.current;
      try {
        const next = await getDependencyStatus();
        if (active && revision === dependencyRevision.current) {
          setDependency(next);
          setDependencyError(null);
        }
      } catch {
        if (active && revision === dependencyRevision.current) {
          setDependency(null);
          setDependencyError("Could not check MicYou setup. Waiting for the Decky backend…");
        }
      } finally { dependencyPolling = false; }
    };
    const refresh = async () => {
      void refreshDependency();
      if (pending) return;
      pending = true;
      try {
        const next = await getStatus();
        if (active) {
          setStatus(next);
          void getHistory().then(setHistory).catch(() => {});
          if (next.status === "running" && next.mode) {
            const connectionDetails = await getDetails(next.mode);
            if (!active) return;
            setDetails(connectionDetails);
          }
          else setDetails(null);
        }
      } catch (e) { if (active) setError(String(e)); }
      finally { pending = false; }
    };
    void refresh();
    const timer = window.setInterval(refresh, 2000);
    return () => { active = false; mounted.current = false; window.clearInterval(timer); };
  }, []);

  const action = async (fn: () => Promise<Status>) => {
    if (locked.current) return;
    locked.current = true; setBusy(true); setError(null);
    try {
      const next = await fn();
      if (mounted.current) {
        setStatus(next);
        void getHistory().then(setHistory).catch(() => {});
        setDetails(next.status === "running" && next.mode ? await getDetails(next.mode) : null);
        if (next.error) setError(next.error);
      }
    } catch (e) { if (mounted.current) { setError(String(e)); try { setStatus(await getStatus()); } catch { /* preserve primary error */ } } }
    finally { locked.current = false; if (mounted.current) setBusy(false); }
  };
  const running = status.status === "running";
  const dependencyReady = dependency?.phase === "ready" && !retrying;
  const retrySetup = async () => {
    if (busy || running || locked.current || retryPending.current || dependency?.phase !== "error" || !dependency.retryable) return;
    retryPending.current = true;
    dependencyRevision.current++;
    setRetrying(true);
    setDependencyError(null);
    try {
      const next = await retryDependency();
      if (mounted.current) setDependency(next);
    } catch {
      if (mounted.current) setDependencyError("Could not request MicYou setup. Waiting for the Decky backend…");
    } finally {
      retryPending.current = false;
      if (mounted.current) setRetrying(false);
    }
  };
  const activeMode = running ? status.mode : mode;
  const chooseMode = (next: Mode) => {
    setMode(next);
    setTrustedNetwork(false);
    setRememberClients(false);
  };
  const toggleServer = () => {
    if (busy || locked.current) return;
    if (running) { void action(stopServer); return; }
    if (!dependencyReady) return;
    if (!mode || !trustedNetwork) return;
    const saveHistory = rememberClients && status.history_persistence_available;
    setTrustedNetwork(false);
    setRememberClients(false);
    void action(() => startServer(mode, saveHistory));
  };
  const connection = status.connection || initialConnection;
  const connectionLabel = connection.state === "waiting" ? "Waiting for MicYou connection" : connection.state === "unknown" ? "Connection unknown" : connection.client_type === "native" && connection.state === "connected" ? `${connection.label || "MicYou Mobile"} · ${connection.ip || "IP unavailable"}` : connection.client_type === "web" ? connection.count === 0 ? "No browser clients connected" : connection.count === 1 ? "1 browser client connected" : `${connection.count ?? "?"} browser clients connected` : "No client connected";
  return <PanelSection title="Decky Mobile Mic">
    <PanelSectionRow><div role="status" style={{ padding: "8px 12px" }}>{retrying ? "Requesting MicYou setup…" : dependency ? dependencyLabels[dependency.phase] : "Checking MicYou setup…"}</div></PanelSectionRow>
    {(dependencyError || dependency?.error) && <PanelSectionRow><div role="alert" style={{ color: "#ffb4ab", padding: "8px 12px", overflowWrap: "anywhere" }}>{dependencyError || dependency?.error}</div></PanelSectionRow>}
    {!running && dependency?.phase === "error" && dependency.retryable && <PanelSectionRow><ButtonItem layout="below" disabled={busy || retrying} onClick={() => void retrySetup()}>Retry MicYou setup</ButtonItem></PanelSectionRow>}
    <PanelSectionRow><ButtonItem layout="below" disabled={busy || running} onClick={() => chooseMode("wifi")}>MicYou app / Wi-Fi{mode === "wifi" ? " ✓" : ""}</ButtonItem></PanelSectionRow>
    <PanelSectionRow><ButtonItem layout="below" disabled={busy || running} onClick={() => chooseMode("web")}>Phone browser / Web{mode === "web" ? " ✓" : ""}</ButtonItem></PanelSectionRow>
    <PanelSectionRow><div style={{ padding: "8px 12px" }}>
      {activeMode === "wifi" ? "Wi-Fi audio is not encrypted. MicYou does not authenticate phones." : activeMode === "web" ? "Web uses HTTPS with a self-signed certificate. HTTPS and the QR code do not authenticate phones." : "MicYou does not authenticate phones in either mode."}{" "}
      MicYou advertises the server on the local network and may listen on multiple network interfaces. Anyone who can reach the server could send audio. Use only on a trusted network, do not expose it to the internet, and stop it when finished.
    </div></PanelSectionRow>
    {!running && mode !== null && <PanelSectionRow><ToggleField label="I am on a trusted network" checked={trustedNetwork} disabled={busy} onChange={setTrustedNetwork} /></PanelSectionRow>}
    {!running && mode !== null && status.history_persistence_available && <PanelSectionRow><ToggleField label="Save client history for this session" description="Off by default. Saving keeps connection times and, for the MicYou app, the platform and IP address on this device. Existing history is kept until cleared." checked={rememberClients} disabled={busy} onChange={setRememberClients} /></PanelSectionRow>}
    <PanelSectionRow><ButtonItem layout="below" disabled={busy || (!running && (!dependencyReady || mode === null || !trustedNetwork))} onClick={toggleServer}>{busy ? "Please wait…" : running ? "Stop server" : !dependencyReady ? "MicYou setup required" : mode === null ? "Select a connection mode" : `Start ${mode === "wifi" ? "Wi-Fi" : "Web"}`}</ButtonItem></PanelSectionRow>
    <PanelSectionRow><div role="status" style={{ padding: "8px 12px", lineHeight: 1.4 }}>Server process: {busy && status.status !== "running" ? "Starting…" : status.status === "running" ? "Running" : status.status === "error" ? "Error" : "Stopped"}{running && status.mode ? ` (${status.mode})` : ""}.</div></PanelSectionRow>
    <PanelSectionRow><div role="status" style={{ padding: "8px 12px", lineHeight: 1.4 }}>Client: {running ? connectionLabel : "Not available while server is stopped"}. Connected does not mean audio is audible.</div></PanelSectionRow>
    {!status.history_persistence_available && <PanelSectionRow><div role="alert" style={{ color: "#ffb4ab", padding: "8px 12px", overflowWrap: "anywhere" }}>{status.history_warning || "Client history storage is unavailable; history changes will not persist."}</div></PanelSectionRow>}
    <PanelSectionRow><div style={{padding:"8px 12px"}}><b>Client history</b>{history.map(row => <div key={row.key} style={{padding:"6px 0",color:row.online?"#80c080":"#999"}}><span aria-label={row.online?"Online":"Offline"} style={{color:row.online?"#80c080":"#999"}}>●</span> <span>{row.online?"Online":"Offline"}</span> {row.alias || (row.client_type === "web" ? "Browser clients" : `${row.label || "MicYou Mobile"} · ${row.ip || "IP unavailable"}`)}{row.client_type === "web" && status.status === "running" && status.connection.client_type === "web" ? ` (${status.connection.count ?? 0})` : ""}<br/><input aria-label="Client alias" defaultValue={row.alias} maxLength={80} placeholder="Local alias" onBlur={e => void setAlias(row.key,e.currentTarget.value).then(setHistory).catch(e => setError(String(e)))} style={{width:"100%"}}/></div>)}<ButtonItem layout="below" onClick={() => void clearHistory().then(setHistory).catch(e => setError(String(e)))}>Clear client history</ButtonItem></div></PanelSectionRow>
    {running && !details && !error && <PanelSectionRow><div role="status" style={{ padding: "8px 12px" }}>Loading connection details…</div></PanelSectionRow>}
    {running && details && (details.mode === "wifi" ? <PanelSectionRow><div style={{ padding: "8px 12px", overflowWrap: "anywhere" }}><b>MicYou app / Wi-Fi</b><br />{details.host}:{details.port}<br />Open MicYou on your phone on the same LAN; discover the server or enter these details manually.</div></PanelSectionRow> : details.url ? <PanelSectionRow><div style={{ padding: "8px 12px", textAlign: "center", overflowWrap: "anywhere" }}><b>Browser / Web</b><br />{details.url}<br /><div style={{ margin: "10px auto", width: 176, background: "white", padding: 8, display: "inline-block" }}><QRCodeSVG value={details.url} size={160} title={`QR code for browser URL ${details.url}`} aria-label={`QR code for browser URL ${details.url}`} /></div><br />Scan to open the browser client. This QR is not for native MicYou-app pairing.</div></PanelSectionRow> : <PanelSectionRow><div role="alert" style={{ padding: "8px 12px" }}>Web address unavailable; no LAN address could be determined.</div></PanelSectionRow>)}
    {(error || status.error) && <PanelSectionRow><div role="alert" style={{ color: "#ffb4ab", padding: "8px 12px", overflowWrap: "anywhere" }}>{error || status.error}</div></PanelSectionRow>}
  </PanelSection>;
}
export default definePlugin(() => ({ name: "Decky Mobile Mic", titleView: <>Decky Mobile Mic</>, content: <Content />, icon: <FaMicrophone /> }));
