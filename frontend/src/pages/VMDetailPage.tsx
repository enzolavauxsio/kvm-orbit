import React, { useEffect, useState } from "react";
import {
  ArrowLeft,
  Camera,
  Check,
  Code2,
  Copy,
  Disc,
  Download,
  HardDrive,
  Monitor,
  Network,
  Play,
  Power,
  RefreshCw,
  RotateCcw,
  Save,
  Sliders,
  Trash2,
} from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { CloneVMModal } from "../components/CloneVMModal";
import { ConfirmSensitiveModal } from "../components/ConfirmSensitiveModal";
import { GuestAgentPanel } from "../components/GuestAgentPanel";
import { SnapshotSchedulesPanel } from "../components/SnapshotSchedulesPanel";
import { SparklineChart } from "../components/SparklineChart";
import { SPICEConsole } from "../components/SPICEConsole";
import { StatusBadge } from "../components/StatusBadge";
import { VMIdenticon } from "../components/VMIdenticon";
import { VNCConsole } from "../components/VNCConsole";
import { MetricSample, Snapshot, StoragePool, VirtualNetwork, VMDetail } from "../types";

interface Props {
  vmName: string;
  pools: StoragePool[];
  networks: VirtualNetwork[];
  onBack: () => void;
  onOpenVM: (name: string) => void;
  onRefreshParent: () => Promise<void>;
}

export const VMDetailPage: React.FC<Props> = ({
  vmName,
  pools,
  networks,
  onBack,
  onOpenVM,
  onRefreshParent,
}) => {
  const { hasRole } = useAuth();
  const [vm, setVm] = useState<VMDetail | null>(null);
  const [snapshots, setSnapshots] = useState<Snapshot[]>([]);
  const [history, setHistory] = useState<MetricSample[]>([]);
  const [snapName, setSnapName] = useState("");
  const [snapDesc, setSnapDesc] = useState("");
  const [snapQuiesce, setSnapQuiesce] = useState(false);
  const [revertTarget, setRevertTarget] = useState<string | null>(null);
  const [showClone, setShowClone] = useState(false);
  const [showXml, setShowXml] = useState(false);
  const [xmlCopied, setXmlCopied] = useState(false);
  const [consoleTab, setConsoleTab] = useState<"vnc" | "spice">("vnc");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  // Hardware editor states
  const [editVcpus, setEditVcpus] = useState(1);
  const [editMemoryMb, setEditMemoryMb] = useState(1024);
  const [editAutostart, setEditAutostart] = useState(false);
  const [diskPool, setDiskPool] = useState(pools[0]?.name || "default");
  const [diskVol, setDiskVol] = useState("");
  const [diskCapGb, setDiskCapGb] = useState(5);
  const [diskBus, setDiskBus] = useState<"virtio" | "sata" | "scsi">("virtio");
  const [cdromIso, setCdromIso] = useState("");
  const [nicNetwork, setNicNetwork] = useState(networks[0]?.name || "default");
  const [nicModel, setNicModel] = useState<"virtio" | "e1000" | "rtl8139">("virtio");
  const [hwBusy, setHwBusy] = useState(false);

  const loadAll = async (syncEditor = false) => {
    try {
      const [detail, snaps, hist] = await Promise.all([
        api.getVM(vmName),
        api.listSnapshots(vmName),
        api.getMetricHistory("vm", vmName, 40),
      ]);
      setVm(detail);
      if (syncEditor) {
        setEditVcpus(detail.vcpus);
        setEditMemoryMb(detail.memory_mb);
        setEditAutostart(detail.autostart);
        const cdrom = detail.disks.find((d: any) => d.device_type === "cdrom" || d.device === "sda");
        setCdromIso(cdrom?.source || "");
      }
      if (detail.vnc_port === null && detail.spice_port) {
        setConsoleTab("spice");
      }
      setSnapshots(snaps);
      setHistory(hist);
    } catch (err: any) {
      setError(err.message || "Erreur de chargement de la VM");
    }
  };

  useEffect(() => {
    loadAll(true);
    const timer = setInterval(() => loadAll(false), 5000);
    return () => clearInterval(timer);
  }, [vmName]);

  const handleCreateSnapshot = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    try {
      await api.createSnapshot(vmName, {
        name: snapName,
        description: snapDesc,
        quiesce: snapQuiesce && vm?.state === "running",
      });
      setSnapName("");
      setSnapDesc("");
      setSnapQuiesce(false);
      await loadAll(false);
    } catch (err: any) {
      setError(err.message || "Impossible de créer le snapshot");
    }
  };

  const runHwMutation = async (fn: () => Promise<any>, successMsg: string) => {
    setError("");
    setNotice("");
    setHwBusy(true);
    try {
      await fn();
      setNotice(successMsg);
      await loadAll(true);
      await onRefreshParent();
    } catch (err: any) {
      setError(err.message || "Erreur lors de la modification matérielle");
    } finally {
      setHwBusy(false);
    }
  };

  const availableIsos = pools.flatMap((p) =>
    p.volumes.filter((v) => v.name.toLowerCase().endsWith(".iso")).map((v) => v.path)
  );
  const selectedPoolVolumes = pools.find((p) => p.name === diskPool)?.volumes || [];
  const isShutoff = vm?.state === "shutoff";

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 10 }}>
        <button className="btn" onClick={onBack}>
          <ArrowLeft size={16} /> Retour aux VMs
        </button>
        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <button
            className="btn btn-sm"
            disabled={hwBusy}
            onClick={() => loadAll(false)}
            title="Rafraîchir l'état"
          >
            <RefreshCw size={14} /> Actualiser
          </button>
          {vm && hasRole("operator") && vm.state === "shutoff" && (
            <button
              className="btn btn-sm btn-primary"
              disabled={hwBusy}
              onClick={() => runHwMutation(() => api.startVM(vm.name), `VM '${vm.name}' démarrée.`)}
            >
              <Play size={14} /> Démarrer
            </button>
          )}
          {vm && hasRole("operator") && vm.state === "running" && (
            <button
              className="btn btn-sm"
              disabled={hwBusy}
              onClick={() => runHwMutation(() => api.shutdownVM(vm.name), `Signal d'arrêt ACPI envoyé à '${vm.name}'.`)}
            >
              <Power size={14} /> Arrêter
            </button>
          )}
          {vm && hasRole("admin") && (
            <button
              className="btn btn-sm"
              disabled={!isShutoff}
              onClick={() => setShowClone(true)}
              title={isShutoff ? "Cloner cette VM" : "Arrêtez la VM pour la cloner"}
            >
              <Copy size={14} /> Cloner la VM
            </button>
          )}
          {vm && <StatusBadge value={vm.state} />}
        </div>
      </div>

      {error && <div className="alert-banner alert-error">{error}</div>}
      {notice && <div className="alert-banner alert-info">{notice}</div>}

      {vm && (
        <>
          <div className="card">
            <div className="card-header">
              <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                <VMIdenticon name={vm.name} active={vm.state === "running"} />
                <div>
                  <h2 className="mono" style={{ margin: 0, fontSize: "1.15rem" }}>
                    {vm.name}
                  </h2>
                  <div className="mono" style={{ fontSize: "0.75rem", color: "var(--text-muted)", marginTop: 2 }}>
                    UUID {vm.uuid} · {vm.architecture} ({vm.os_type}) · VNC :{vm.vnc_port || "—"} · SPICE :{vm.spice_port || "—"}
                  </div>
                </div>
              </div>
              <div className="mono" style={{ fontSize: "0.86rem" }}>
                <strong>{vm.vcpus} vCPU</strong> · <strong>{vm.memory_mb} MiB</strong>
              </div>
            </div>
            {vm.description && <p style={{ color: "var(--text-secondary)", margin: 0 }}>{vm.description}</p>}
          </div>

          {hasRole("operator") && (
            <div className="card">
              <div className="card-header">
                <h3 className="card-title">
                  <Monitor size={15} style={{ verticalAlign: "middle", marginRight: 6, color: "var(--accent-cyan)" }} />
                  Console graphique
                </h3>
                <div style={{ display: "flex", gap: 6 }}>
                  <button
                    className={`btn btn-sm ${consoleTab === "vnc" ? "btn-primary" : ""}`}
                    onClick={() => setConsoleTab("vnc")}
                  >
                    noVNC {vm.vnc_port ? `(:${vm.vnc_port})` : ""}
                  </button>
                  <button
                    className={`btn btn-sm ${consoleTab === "spice" ? "btn-primary" : ""}`}
                    onClick={() => setConsoleTab("spice")}
                  >
                    SPICE {vm.spice_port ? `(:${vm.spice_port})` : ""}
                  </button>
                </div>
              </div>
              {consoleTab === "vnc" ? (
                <VNCConsole vmName={vm.name} isRunning={vm.state === "running"} vncPort={vm.vnc_port} />
              ) : (
                <SPICEConsole vmName={vm.name} isRunning={vm.state === "running"} spicePort={vm.spice_port ?? null} />
              )}
            </div>
          )}

          {/* Hardware Editing Card */}
          {hasRole("admin") && (
            <div className="card">
              <div className="card-header">
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <Sliders size={16} color="var(--accent-cyan)" />
                  <h3 className="card-title">Ressources & Lecteur CD-ROM</h3>
                </div>
                {!isShutoff && (
                  <span className="badge badge-warning">Arrêtez la VM (shutoff) pour modifier CPU/RAM/ISO</span>
                )}
              </div>

              <div className="grid-2" style={{ gap: 16 }}>
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    runHwMutation(
                      () =>
                        api.updateVMResources(vmName, {
                          vcpus: isShutoff ? Number(editVcpus) : undefined,
                          memory_mb: isShutoff ? Number(editMemoryMb) : undefined,
                          autostart: editAutostart,
                        }),
                      "Ressources mises à jour."
                    );
                  }}
                  style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "flex-end" }}
                >
                  <div style={{ width: 95 }}>
                    <label className="form-label">vCPU</label>
                    <input
                      className="input mono"
                      type="number"
                      min={1}
                      max={64}
                      disabled={!isShutoff || hwBusy}
                      value={editVcpus}
                      onChange={(e) => setEditVcpus(Number(e.target.value))}
                    />
                  </div>
                  <div style={{ width: 130 }}>
                    <label className="form-label">RAM (MiB)</label>
                    <input
                      className="input mono"
                      type="number"
                      min={256}
                      step={256}
                      disabled={!isShutoff || hwBusy}
                      value={editMemoryMb}
                      onChange={(e) => setEditMemoryMb(Number(e.target.value))}
                    />
                  </div>
                  <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: "0.82rem", paddingBottom: 8, cursor: "pointer" }}>
                    <input
                      type="checkbox"
                      checked={editAutostart}
                      disabled={hwBusy}
                      onChange={(e) => setEditAutostart(e.target.checked)}
                    />
                    Autostart
                  </label>
                  <button type="submit" className="btn btn-primary btn-sm" disabled={hwBusy}>
                    <Save size={14} /> Appliquer
                  </button>
                </form>

                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    runHwMutation(() => api.setCDROM(vmName, cdromIso), cdromIso ? "ISO montée sur sda." : "ISO éjectée.");
                  }}
                  style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "flex-end" }}
                >
                  <div style={{ flex: 1, minWidth: 210 }}>
                    <label className="form-label">
                      <Disc size={12} style={{ verticalAlign: "middle", marginRight: 4 }} />
                      ISO CD-ROM (sda)
                    </label>
                    {availableIsos.length > 0 && (
                      <select
                        className="select"
                        style={{ marginBottom: 6, padding: "5px 8px", fontSize: "0.78rem" }}
                        disabled={!isShutoff || hwBusy}
                        value={availableIsos.includes(cdromIso) ? cdromIso : ""}
                        onChange={(e) => setCdromIso(e.target.value)}
                      >
                        <option value="">-- Choisir une ISO ou saisir --</option>
                        {availableIsos.map((p) => (
                          <option key={p} value={p}>
                            {p}
                          </option>
                        ))}
                      </select>
                    )}
                    <input
                      className="input mono"
                      disabled={!isShutoff || hwBusy}
                      value={cdromIso}
                      onChange={(e) => setCdromIso(e.target.value)}
                      placeholder="/home/tp/..."
                    />
                  </div>
                  <button type="submit" className="btn btn-sm btn-primary" disabled={!isShutoff || hwBusy}>
                    Monter ISO
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={!isShutoff || hwBusy}
                    onClick={() => runHwMutation(() => api.setCDROM(vmName, ""), "ISO éjectée du lecteur CD-ROM.")}
                  >
                    Éjecter
                  </button>
                </form>
              </div>
            </div>
          )}

          <div className="grid-2">
            <SparklineChart
              title="CPU VM (%)"
              values={history.map((h) => h.cpu_percent)}
              unit="%"
              color="var(--accent-cyan)"
              maxVal={100}
            />
            <SparklineChart
              title="Débit Disque + Réseau (Ko/s)"
              values={history.map((h) => h.disk_read_kbps + h.disk_write_kbps + h.net_rx_kbps + h.net_tx_kbps)}
              unit="Ko/s"
              color="var(--accent)"
            />
          </div>

          <GuestAgentPanel vmName={vm.name} vmState={vm.state} />

          <div className="grid-2">
            <div className="card">
              <div className="card-header">
                <h3 className="card-title">
                  <HardDrive size={15} style={{ verticalAlign: "middle", marginRight: 6, color: "var(--accent-cyan)" }} />
                  Disques & CD-ROM ({vm.disks.length})
                </h3>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Device</th>
                      <th>Bus / Format</th>
                      <th>Source</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {vm.disks.map((d, i) => (
                      <tr key={i}>
                        <td className="mono">{d.device}</td>
                        <td className="mono" style={{ fontSize: "0.78rem" }}>
                          {d.bus} / {d.format}
                        </td>
                        <td className="mono" style={{ fontSize: "0.74rem", color: "var(--text-secondary)" }}>
                          {d.source || "— (vide)"}
                        </td>
                        <td>
                          {hasRole("admin") && d.device !== "vda" && d.device_type !== "cdrom" && (
                            <button
                              className="btn btn-sm btn-danger"
                              disabled={!isShutoff || hwBusy}
                              onClick={() =>
                                runHwMutation(() => api.detachDisk(vmName, d.device), `Disque ${d.device} détaché.`)
                              }
                            >
                              Détacher
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {hasRole("admin") && (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    runHwMutation(
                      () =>
                        api.attachDisk(vmName, {
                          pool_name: diskPool,
                          vol_name: diskVol,
                          capacity_gb: Number(diskCapGb),
                          bus: diskBus,
                        }),
                      "Disque attaché à la VM."
                    );
                  }}
                  style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 12, paddingTop: 12, borderTop: "1px solid var(--border)", alignItems: "flex-end" }}
                >
                  <div>
                    <label className="form-label">Pool</label>
                    <select className="select" disabled={!isShutoff || hwBusy} value={diskPool} onChange={(e) => { setDiskPool(e.target.value); setDiskVol(""); }}>
                      {pools.map((p) => (
                        <option key={p.name} value={p.name}>{p.name}</option>
                      ))}
                    </select>
                  </div>
                  <div style={{ flex: 1, minWidth: 150 }}>
                    <label className="form-label">Volume existant (ou nouveau)</label>
                    <select className="select" disabled={!isShutoff || hwBusy} value={diskVol} onChange={(e) => setDiskVol(e.target.value)}>
                      <option value="">-- Créer un nouveau qcow2 --</option>
                      {selectedPoolVolumes.map((v) => (
                        <option key={v.name} value={v.name}>{v.name}</option>
                      ))}
                    </select>
                  </div>
                  {!diskVol && (
                    <div style={{ width: 85 }}>
                      <label className="form-label">Go</label>
                      <input className="input mono" type="number" min={1} disabled={!isShutoff || hwBusy} value={diskCapGb} onChange={(e) => setDiskCapGb(Number(e.target.value))} />
                    </div>
                  )}
                  <div style={{ width: 90 }}>
                    <label className="form-label">Bus</label>
                    <select className="select" disabled={!isShutoff || hwBusy} value={diskBus} onChange={(e) => setDiskBus(e.target.value as any)}>
                      <option value="virtio">virtio</option>
                      <option value="sata">sata</option>
                      <option value="scsi">scsi</option>
                    </select>
                  </div>
                  <button type="submit" className="btn btn-sm btn-primary" disabled={!isShutoff || hwBusy}>
                    Attacher disque
                  </button>
                </form>
              )}
            </div>

            <div className="card">
              <div className="card-header">
                <h3 className="card-title">
                  <Network size={15} style={{ verticalAlign: "middle", marginRight: 6, color: "var(--accent-cyan)" }} />
                  Interfaces réseau ({vm.interfaces.length})
                </h3>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Réseau</th>
                      <th>MAC</th>
                      <th>IP</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {vm.interfaces.map((iface, i) => (
                      <tr key={i}>
                        <td className="mono">{iface.network}</td>
                        <td>
                          <code>{iface.mac}</code>
                        </td>
                        <td className="mono" style={{ fontSize: "0.78rem" }}>{iface.ip_address || "DHCP / non détectée"}</td>
                        <td>
                          {hasRole("admin") && iface.mac && (
                            <button
                              className="btn btn-sm btn-danger"
                              disabled={!isShutoff || hwBusy}
                              onClick={() =>
                                runHwMutation(
                                  () => api.detachInterface(vmName, iface.mac),
                                  `Interface ${iface.mac} détachée.`
                                )
                              }
                            >
                              Détacher
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {hasRole("admin") && (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    runHwMutation(
                      () => api.attachInterface(vmName, { network_name: nicNetwork, model: nicModel }),
                      `Interface réseau attachée sur ${nicNetwork}.`
                    );
                  }}
                  style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 12, paddingTop: 12, borderTop: "1px solid var(--border)", alignItems: "flex-end" }}
                >
                  <div style={{ flex: 1, minWidth: 140 }}>
                    <label className="form-label">Réseau virtuel</label>
                    <select className="select" disabled={!isShutoff || hwBusy} value={nicNetwork} onChange={(e) => setNicNetwork(e.target.value)}>
                      {networks.map((n) => (
                        <option key={n.name} value={n.name}>{n.name}</option>
                      ))}
                    </select>
                  </div>
                  <div style={{ width: 105 }}>
                    <label className="form-label">Modèle</label>
                    <select className="select" disabled={!isShutoff || hwBusy} value={nicModel} onChange={(e) => setNicModel(e.target.value as any)}>
                      <option value="virtio">virtio</option>
                      <option value="e1000">e1000</option>
                      <option value="rtl8139">rtl8139</option>
                    </select>
                  </div>
                  <button type="submit" className="btn btn-sm btn-primary" disabled={!isShutoff || hwBusy}>
                    Ajouter NIC
                  </button>
                </form>
              )}
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <h3 className="card-title">
                <Camera size={15} style={{ verticalAlign: "middle", marginRight: 6, color: "var(--accent-cyan)" }} />
                Snapshots ({snapshots.length})
              </h3>
            </div>

            {hasRole("operator") && (
              <form
                onSubmit={handleCreateSnapshot}
                style={{ display: "flex", gap: 10, marginBottom: 16, flexWrap: "wrap" }}
              >
                <input
                  className="input"
                  style={{ maxWidth: 220 }}
                  placeholder="Nom du snapshot (ex: pre-upgrade)"
                  value={snapName}
                  onChange={(e) => setSnapName(e.target.value)}
                  required
                />
                <input
                  className="input"
                  style={{ flex: 1, minWidth: 220 }}
                  placeholder="Description..."
                  value={snapDesc}
                  onChange={(e) => setSnapDesc(e.target.value)}
                />
                <label
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 6,
                    fontSize: "0.82rem",
                    cursor: vm.state === "running" ? "pointer" : "not-allowed",
                    opacity: vm.state === "running" ? 1 : 0.55,
                  }}
                  title="Geler temporairement les systèmes de fichiers via QEMU Guest Agent avant le snapshot"
                >
                  <input
                    type="checkbox"
                    checked={snapQuiesce && vm.state === "running"}
                    disabled={vm.state !== "running"}
                    onChange={(e) => setSnapQuiesce(e.target.checked)}
                  />
                  Geler FS (fsfreeze / QGA)
                </label>
                <button type="submit" className="btn btn-primary">
                  <Camera size={15} /> Créer un snapshot
                </button>
              </form>
            )}

            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Nom</th>
                    <th>État</th>
                    <th>Date</th>
                    <th>Description</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {snapshots.map((s) => (
                    <tr key={s.name}>
                      <td>
                        <strong>{s.name}</strong>{" "}
                        {s.is_current && <span className="badge badge-info">courant</span>}
                      </td>
                      <td>
                        <StatusBadge value={s.state} />
                      </td>
                      <td style={{ fontSize: "0.8rem", color: "var(--text-secondary)" }}>
                        {s.created_at ? new Date(s.created_at).toLocaleString("fr-FR") : "—"}
                      </td>
                      <td>{s.description || "—"}</td>
                      <td>
                        <div style={{ display: "flex", gap: 6 }}>
                          <button
                            className="btn btn-sm"
                            disabled={!hasRole("operator")}
                            onClick={() => setRevertTarget(s.name)}
                          >
                            <RotateCcw size={14} /> Restaurer
                          </button>
                          <button
                            className="btn btn-sm btn-danger"
                            disabled={!hasRole("operator")}
                            onClick={async () => {
                              await api.deleteSnapshot(vmName, s.name);
                              await loadAll(false);
                            }}
                          >
                            <Trash2 size={14} />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                  {snapshots.length === 0 && (
                    <tr>
                      <td colSpan={5} style={{ color: "var(--text-muted)" }}>
                        Aucun snapshot pour cette VM.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>

          <SnapshotSchedulesPanel fixedVmName={vm.name} onExecuted={() => loadAll(false)} />

          <div className="card">
            <div className="card-header" style={{ flexWrap: "wrap", gap: 8 }}>
              <h3 className="card-title">
                <Code2 size={15} style={{ verticalAlign: "middle", marginRight: 6, color: "var(--accent-cyan)" }} />
                Définition XML Libvirt
              </h3>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={async () => {
                    try {
                      await navigator.clipboard.writeText(vm.xml);
                      setXmlCopied(true);
                      setTimeout(() => setXmlCopied(false), 2000);
                    } catch {
                      setError("Copie presse-papiers impossible dans ce navigateur.");
                    }
                  }}
                >
                  {xmlCopied ? <Check size={14} /> : <Copy size={14} />}
                  {xmlCopied ? "Copié !" : "Copier XML"}
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => {
                    const blob = new Blob([vm.xml], { type: "application/xml;charset=utf-8" });
                    const url = URL.createObjectURL(blob);
                    const a = document.createElement("a");
                    a.href = url;
                    a.download = `${vm.name}.xml`;
                    document.body.appendChild(a);
                    a.click();
                    a.remove();
                    URL.revokeObjectURL(url);
                  }}
                >
                  <Download size={14} /> Exporter XML
                </button>
                <button type="button" className="btn btn-sm" onClick={() => setShowXml(!showXml)}>
                  {showXml ? "Masquer XML" : "Afficher XML"}
                </button>
              </div>
            </div>
            {showXml && <pre className="code-block">{vm.xml}</pre>}
          </div>
        </>
      )}

      {revertTarget && (
        <ConfirmSensitiveModal
          title={`Restaurer le snapshot '${revertTarget}'`}
          description="La restauration ramène la VM à l'état exact du snapshot. Les modifications non sauvegardées seront perdues."
          targetName={revertTarget}
          actionLabel="Restaurer ce snapshot"
          onCancel={() => setRevertTarget(null)}
          onConfirm={async (confirmName) => {
            await api.revertSnapshot(vmName, revertTarget, confirmName);
            setRevertTarget(null);
            await loadAll(true);
          }}
        />
      )}

      {showClone && vm && (
        <CloneVMModal
          sourceVMName={vm.name}
          onCancel={() => setShowClone(false)}
          onCloned={async (newName) => {
            setShowClone(false);
            await onRefreshParent();
            onOpenVM(newName);
          }}
        />
      )}
    </div>
  );
};
