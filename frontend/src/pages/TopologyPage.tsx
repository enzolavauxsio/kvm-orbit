import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  Download,
  ExternalLink,
  FileJson,
  Network,
  Play,
  RefreshCw,
  RotateCcw,
  Server,
  Square,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { StatusBadge } from "../components/StatusBadge";
import { SelectedTopologyNode, TopologyGraph } from "../components/TopologyGraph";
import { LiveVMTelemetry, NetworkTopology } from "../types";

interface Props {
  liveVmTelemetry: Record<string, LiveVMTelemetry>;
  liveHostTelemetry?: { cpu_percent?: number; memory_percent?: number };
  onOpenVM: (name: string) => void;
  onOpenNetworks: () => void;
  onRefreshParent: () => Promise<void>;
}

const CSS_VARS = [
  "--bg-card",
  "--bg-card-alt",
  "--bg-input",
  "--border",
  "--border-strong",
  "--text-primary",
  "--text-secondary",
  "--text-muted",
  "--accent",
  "--accent-cyan",
  "--accent-soft",
  "--success",
  "--warning",
  "--danger",
  "--purple",
  "--font-sans",
  "--font-mono",
];

function triggerDownload(filename: string, content: string, mimeType: string) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

function exportSvgStandalone(svgEl: SVGSVGElement | null): boolean {
  if (!svgEl) return false;
  const clone = svgEl.cloneNode(true) as SVGSVGElement;
  const computed = getComputedStyle(document.documentElement);
  const varDefs = CSS_VARS.map((v) => `${v}: ${computed.getPropertyValue(v).trim() || "#160d2a"};`).join(" ");
  const style = document.createElementNS("http://www.w3.org/2000/svg", "style");
  style.textContent = `:root { ${varDefs} } svg { background: ${computed.getPropertyValue("--bg-input").trim() || "#090412"}; }`;
  clone.insertBefore(style, clone.firstChild);

  const serializer = new XMLSerializer();
  triggerDownload("kvm-orbit-topology.svg", serializer.serializeToString(clone), "image/svg+xml;charset=utf-8");
  return true;
}

export const TopologyPage: React.FC<Props> = ({
  liveVmTelemetry,
  liveHostTelemetry,
  onOpenVM,
  onOpenNetworks,
  onRefreshParent,
}) => {
  const { hasRole } = useAuth();
  const [topology, setTopology] = useState<NetworkTopology | null>(null);
  const [selectedNode, setSelectedNode] = useState<SelectedTopologyNode | null>(null);
  const [onlyRunning, setOnlyRunning] = useState(false);
  const [animateTraffic, setAnimateTraffic] = useState(true);
  const [searchQuery, setSearchQuery] = useState("");
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [busyAction, setBusyAction] = useState(false);
  const [exportNotice, setExportNotice] = useState("");
  const [error, setError] = useState("");
  const svgRef = useRef<SVGSVGElement>(null);

  const loadTopology = useCallback(async () => {
    try {
      setError("");
      const data = await api.getNetworkTopology();
      setTopology(data);
      setSelectedNode((prev) => prev || { type: "host", id: data.host.hostname });
    } catch (err: any) {
      setTopology(null);
      setError(err.message || "Erreur lors du chargement de la topologie");
    }
  }, []);

  useEffect(() => {
    loadTopology();
    const timer = setInterval(loadTopology, 15000);
    return () => clearInterval(timer);
  }, [loadTopology]);

  const totalLiveThroughput = useMemo(() => {
    if (!topology) return 0;
    return topology.vms.reduce((acc, vm) => {
      if (vm.state !== "running") return acc;
      const live = liveVmTelemetry[vm.name];
      return acc + (live ? live.net_rx_kbps + live.net_tx_kbps : vm.net_rx_kbps + vm.net_tx_kbps);
    }, 0);
  }, [topology, liveVmTelemetry]);

  const selectedVM = useMemo(
    () => (selectedNode?.type === "vm" && topology ? topology.vms.find((v) => v.name === selectedNode.id) || null : null),
    [topology, selectedNode]
  );

  const selectedNetwork = useMemo(
    () =>
      selectedNode?.type === "network" && topology
        ? topology.networks.find((n) => n.name === selectedNode.id) || null
        : null,
    [topology, selectedNode]
  );

  const handleVmPower = async (vmName: string, action: "start" | "shutdown") => {
    setBusyAction(true);
    setError("");
    try {
      if (action === "start") await api.startVM(vmName);
      else await api.shutdownVM(vmName);
      await Promise.all([loadTopology(), onRefreshParent()]);
    } catch (err: any) {
      setError(err.message || "Erreur action VM");
    } finally {
      setBusyAction(false);
    }
  };

  if (!topology) {
    return error ? (
      <div className="alert-banner alert-error">{error}</div>
    ) : (
      <div className="card">Chargement de la topologie réseau SVG...</div>
    );
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      {error && <div className="alert-banner alert-error">{error}</div>}
      {exportNotice && <div className="alert-banner alert-success">{exportNotice}</div>}

      {/* KPI Strip */}
      <div className="grid-4">
        <div className="card">
          <div className="metric-label">Hyperviseur</div>
          <div className="metric-value" style={{ fontSize: "1.15rem" }}>
            {topology.host.hostname}
          </div>
          <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
            Driver {topology.host.driver_mode.toUpperCase()}
          </div>
        </div>
        <div className="card">
          <div className="metric-label">Réseaux actifs</div>
          <div className="metric-value">
            {topology.networks.filter((n) => n.active).length} / {topology.networks.length}
          </div>
          <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
            {topology.forwards.length} redirection(s) de ports
          </div>
        </div>
        <div className="card">
          <div className="metric-label">VMs actives</div>
          <div className="metric-value">
            {topology.vms.filter((v) => v.state === "running").length} / {topology.vms.length}
          </div>
          <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
            {topology.links.filter((l) => l.source_type === "network").length} interfaces virtuelles
          </div>
        </div>
        <div className="card">
          <div className="metric-label">Trafic réseau live</div>
          <div className="metric-value" style={{ color: "var(--accent-cyan)" }}>
            {totalLiveThroughput.toFixed(1)} Ko/s
          </div>
          <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>Cumul RX + TX temps réel</div>
        </div>
      </div>

      {/* Controls Toolbar */}
      <div
        className="card"
        style={{
          display: "flex",
          gap: 10,
          alignItems: "center",
          justifyContent: "space-between",
          flexWrap: "wrap",
          padding: "12px 16px",
        }}
      >
        <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
          <input
            className="input"
            style={{ width: 240 }}
            placeholder="Filtrer VM, IP, MAC, réseau..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
          />
          <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: "0.84rem", cursor: "pointer" }}>
            <input
              type="checkbox"
              checked={onlyRunning}
              onChange={(e) => setOnlyRunning(e.target.checked)}
            />
            En cours uniquement
          </label>
          <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: "0.84rem", cursor: "pointer" }}>
            <input
              type="checkbox"
              checked={animateTraffic}
              onChange={(e) => setAnimateTraffic(e.target.checked)}
            />
            Flux animés
          </label>
        </div>

        <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
          <button className="btn btn-sm" onClick={() => setZoom((z) => Math.max(0.55, Number((z - 0.15).toFixed(2))))} title="Dézoomer">
            <ZoomOut size={14} />
          </button>
          <span className="mono" style={{ fontSize: "0.78rem", minWidth: 44, textAlign: "center" }}>
            {Math.round(zoom * 100)}%
          </span>
          <button className="btn btn-sm" onClick={() => setZoom((z) => Math.min(1.8, Number((z + 0.15).toFixed(2))))} title="Zoomer">
            <ZoomIn size={14} />
          </button>
          <button
            className="btn btn-sm"
            onClick={() => {
              setZoom(1);
              setPan({ x: 0, y: 0 });
            }}
            title="Réinitialiser la vue"
          >
            <RotateCcw size={14} /> Centrer
          </button>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => {
              if (exportSvgStandalone(svgRef.current)) {
                setExportNotice("Carte topologie exportée (kvm-orbit-topology.svg).");
              }
            }}
          >
            <Download size={14} /> Exporter SVG
          </button>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => {
              triggerDownload("kvm-orbit-topology.json", JSON.stringify(topology, null, 2), "application/json;charset=utf-8");
              setExportNotice("Topologie exportée en JSON (kvm-orbit-topology.json).");
            }}
          >
            <FileJson size={14} /> Exporter JSON
          </button>
          <button type="button" className="btn btn-sm btn-primary" onClick={loadTopology}>
            <RefreshCw size={14} /> Actualiser
          </button>
        </div>
      </div>

      {/* Main Graph + Inspector */}
      <div className="topology-shell">
        <TopologyGraph
          topology={topology}
          liveVmTelemetry={liveVmTelemetry}
          liveHostTelemetry={liveHostTelemetry}
          selectedNode={selectedNode}
          onSelectNode={setSelectedNode}
          onOpenVM={onOpenVM}
          onlyRunning={onlyRunning}
          searchQuery={searchQuery}
          animateTraffic={animateTraffic}
          zoom={zoom}
          pan={pan}
          onZoomChange={setZoom}
          onPanChange={setPan}
          svgRef={svgRef}
        />

        <aside className="card" data-testid="topology-inspector" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          {selectedVM ? (
            <>
              <div className="card-header" style={{ marginBottom: 4 }}>
                <h3 className="card-title">{selectedVM.name}</h3>
                <StatusBadge value={selectedVM.state} />
              </div>
              <div className="mono" style={{ fontSize: "0.78rem", color: "var(--text-secondary)" }}>
                {selectedVM.vcpus} vCPU · {selectedVM.memory_mb} Mo RAM
              </div>
              {(() => {
                const live = liveVmTelemetry[selectedVM.name];
                const cpu = live ? live.cpu_percent : selectedVM.cpu_percent;
                const mem = live ? live.memory_percent : selectedVM.memory_percent;
                const rx = live ? live.net_rx_kbps : selectedVM.net_rx_kbps;
                const tx = live ? live.net_tx_kbps : selectedVM.net_tx_kbps;
                return (
                  <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, fontSize: "0.8rem" }}>
                    <div className="card" style={{ padding: 10 }}>
                      <div className="metric-label">CPU / RAM</div>
                      <div className="mono">
                        {cpu.toFixed(1)}% / {mem.toFixed(1)}%
                      </div>
                    </div>
                    <div className="card" style={{ padding: 10 }}>
                      <div className="metric-label">RX / TX</div>
                      <div className="mono" style={{ color: "var(--accent-cyan)" }}>
                        {rx.toFixed(1)} / {tx.toFixed(1)} Ko/s
                      </div>
                    </div>
                  </div>
                );
              })()}

              <div>
                <div className="form-label">Interfaces réseau ({selectedVM.interfaces.length})</div>
                {selectedVM.interfaces.map((iface, i) => (
                  <div
                    key={i}
                    style={{
                      padding: "8px 10px",
                      border: "1px solid var(--border)",
                      borderRadius: 6,
                      marginBottom: 6,
                      fontSize: "0.78rem",
                    }}
                  >
                    <div>
                      <strong>{iface.network}</strong> · {iface.model}
                    </div>
                    <div className="mono" style={{ color: "var(--text-secondary)" }}>
                      MAC : {iface.mac || "—"}
                    </div>
                    <div className="mono" style={{ color: "var(--accent-cyan)" }}>
                      IP : {iface.ip_address || "Non attribuée / VM éteinte"}
                    </div>
                  </div>
                ))}
              </div>

              {(() => {
                const ips = new Set(selectedVM.interfaces.map((i) => i.ip_address).filter(Boolean));
                const fwds = topology.forwards.filter((f) => ips.has(f.target_ip));
                if (fwds.length === 0) return null;
                return (
                  <div>
                    <div className="form-label">Redirections de ports</div>
                    {fwds.map((f) => (
                      <div key={f.id || `${f.host_port}-${f.guest_port}`} className="mono" style={{ fontSize: "0.78rem", color: "var(--warning)" }}>
                        {f.protocol.toUpperCase()} {f.ingress}:{f.host_port} → {f.target_ip}:{f.guest_port}
                      </div>
                    ))}
                  </div>
                );
              })()}

              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 4 }}>
                {hasRole("operator") &&
                  (selectedVM.state === "running" ? (
                    <button
                      className="btn btn-sm"
                      disabled={busyAction}
                      onClick={() => handleVmPower(selectedVM.name, "shutdown")}
                    >
                      <Square size={14} /> Arrêter
                    </button>
                  ) : (
                    <button
                      className="btn btn-sm"
                      disabled={busyAction}
                      onClick={() => handleVmPower(selectedVM.name, "start")}
                    >
                      <Play size={14} /> Démarrer
                    </button>
                  ))}
                <button className="btn btn-sm btn-primary" onClick={() => onOpenVM(selectedVM.name)}>
                  <ExternalLink size={14} /> Ouvrir la fiche VM
                </button>
              </div>
            </>
          ) : selectedNetwork ? (
            <>
              <div className="card-header" style={{ marginBottom: 4 }}>
                <h3 className="card-title">
                  <Network size={16} style={{ verticalAlign: "middle", marginRight: 6 }} />
                  {selectedNetwork.name}
                </h3>
                <StatusBadge value={selectedNetwork.active ? "active" : "inactive"} />
              </div>
              <div style={{ fontSize: "0.82rem", color: "var(--text-secondary)" }}>
                <div>
                  Mode : <strong>{selectedNetwork.forward_mode}</strong> · Bridge : <code>{selectedNetwork.bridge || "—"}</code>
                </div>
                <div>Sous-réseau : <code>{selectedNetwork.cidr || "Externe"}</code></div>
                {selectedNetwork.dhcp_start && (
                  <div>
                    Plage DHCP : <code>{selectedNetwork.dhcp_start} – {selectedNetwork.dhcp_end}</code>
                  </div>
                )}
              </div>

              <div>
                <div className="form-label">Baux DHCP actifs ({selectedNetwork.leases.length})</div>
                {selectedNetwork.leases.length === 0 ? (
                  <div style={{ fontSize: "0.8rem", color: "var(--text-muted)" }}>Aucun bail DHCP actif.</div>
                ) : (
                  selectedNetwork.leases.map((lease, idx) => (
                    <div key={idx} className="mono" style={{ fontSize: "0.76rem", padding: "4px 0", borderBottom: "1px solid var(--border)" }}>
                      {lease.ip_address} · {lease.mac} {lease.hostname ? `(${lease.hostname})` : ""}
                    </div>
                  ))
                )}
              </div>

              <div>
                <div className="form-label">VMs raccordées</div>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  {topology.vms
                    .filter((v) => v.interfaces.some((i) => i.network === selectedNetwork.name))
                    .map((v) => (
                      <button key={v.name} className="btn btn-sm" onClick={() => onOpenVM(v.name)}>
                        {v.name}
                      </button>
                    ))}
                </div>
              </div>

              <button className="btn btn-sm btn-primary" onClick={onOpenNetworks}>
                Gérer les réseaux
              </button>
            </>
          ) : (
            <>
              <div className="card-header" style={{ marginBottom: 4 }}>
                <h3 className="card-title">
                  <Server size={16} style={{ verticalAlign: "middle", marginRight: 6 }} />
                  {topology.host.hostname}
                </h3>
                <StatusBadge value={topology.host.connected ? "active" : "error"} />
              </div>
              <div style={{ fontSize: "0.82rem", color: "var(--text-secondary)" }}>
                <div>{topology.host.hypervisor_version || "QEMU/KVM"}</div>
                <div className="mono" style={{ marginTop: 4 }}>
                  CPU {(liveHostTelemetry?.cpu_percent ?? topology.host.cpu_percent).toFixed(1)}% · RAM{" "}
                  {(liveHostTelemetry?.memory_percent ?? topology.host.memory_percent).toFixed(1)}%
                </div>
              </div>
              <div style={{ fontSize: "0.8rem", color: "var(--text-muted)" }}>
                <Activity size={13} style={{ verticalAlign: "middle", marginRight: 5 }} />
                Cliquez sur un réseau ou une VM dans la carte (double-clic sur une VM pour ouvrir sa console).
              </div>
              {topology.forwards.length > 0 && (
                <div>
                  <div className="form-label">Redirections de ports actives ({topology.forwards.length})</div>
                  {topology.forwards.map((f) => (
                    <div key={f.id || `${f.host_port}-${f.target_ip}`} className="mono" style={{ fontSize: "0.76rem", color: "var(--warning)" }}>
                      {f.ingress}:{f.host_port}/{f.protocol} → {f.target_ip}:{f.guest_port}
                    </div>
                  ))}
                </div>
              )}
            </>
          )}
        </aside>
      </div>

      <div className="topology-legend">
        <span className="topology-legend-item">
          <span className="topology-legend-dot" style={{ background: "var(--accent)" }} />
          Hôte hyperviseur / lien actif
        </span>
        <span className="topology-legend-item">
          <span className="topology-legend-dot" style={{ background: "var(--accent-cyan)" }} />
          VM active & flux temps réel
        </span>
        <span className="topology-legend-item">
          <span className="topology-legend-dot" style={{ background: "var(--success)" }} />
          État actif (running)
        </span>
        <span className="topology-legend-item">
          <span className="topology-legend-dot" style={{ background: "var(--warning)" }} />
          Redirection de ports (:host → guest)
        </span>
        <span className="topology-legend-item">
          <span className="topology-legend-dot" style={{ background: "var(--text-muted)" }} />
          Arrêtée / inactif · Double-clic VM = ouvrir console
        </span>
      </div>
    </div>
  );
};
