import React from "react";
import { BellRing, HardDrive, Server, Share2 } from "lucide-react";
import { AlertEvent, HostInfo, MetricSample, StoragePool, VMSummary } from "../types";
import { SparklineChart } from "../components/SparklineChart";
import { StatusBadge } from "../components/StatusBadge";
import { VMIdenticon } from "../components/VMIdenticon";

interface Props {
  host: HostInfo | null;
  vms: VMSummary[];
  pools: StoragePool[];
  hostHistory: MetricSample[];
  alerts: AlertEvent[];
  onOpenVM: (name: string) => void;
  onOpenTopology?: () => void;
}

function formatUptime(seconds: number): string {
  const d = Math.floor(seconds / 86400);
  const h = Math.floor((seconds % 86400) / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  return `${d}j ${h}h ${m}m`;
}

export const DashboardPage: React.FC<Props> = ({
  host,
  vms,
  pools,
  hostHistory,
  alerts,
  onOpenVM,
  onOpenTopology,
}) => {
  const cpuSeries = hostHistory.map((s) => s.cpu_percent);
  const memSeries = hostHistory.map((s) => s.memory_percent);
  const usedRamMb = host ? Math.max(0, host.memory_total_mb - host.memory_free_mb) : 0;
  const allocatedVmRamMb = vms.filter((v) => v.state === "running").reduce((acc, v) => acc + v.memory_mb, 0);
  const totalRamMb = host?.memory_total_mb || 1;
  const vmRamPct = Math.min(100, (allocatedVmRamMb / totalRamMb) * 100);
  const hostOverheadPct = Math.min(100 - vmRamPct, Math.max(0, (usedRamMb / totalRamMb) * 100 - vmRamPct));
  const ramPct = host && host.memory_total_mb > 0 ? Math.round((usedRamMb / host.memory_total_mb) * 100) : 0;
  const unack = alerts.filter((a) => !a.acknowledged);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      {/* Hardware Node Identity Strip (Oxide / Proxmox summary bar) */}
      <div className="card" style={{ padding: "12px 16px" }}>
        <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "center", gap: 12 }}>
          <div>
            <div className="stat-label">Nœud Hyperviseur KVM</div>
            <div style={{ display: "flex", alignItems: "center", gap: 10, marginTop: 4 }}>
              <span className={`led ${host?.connected ? "led-on" : "led-off"}`} />
              <strong className="mono" style={{ fontSize: "1.05rem" }}>
                {host?.hostname || "Connexion..."}
              </strong>
              <span className="badge badge-neutral">{host?.architecture || "x86_64"}</span>
              <span className="badge badge-info">{host?.driver_mode || "ssh"}</span>
            </div>
          </div>

          <div className="mono" style={{ display: "flex", gap: 22, flexWrap: "wrap", fontSize: "0.78rem", color: "var(--text-secondary)" }}>
            <div>
              <div className="stat-label">CPU Physique</div>
              <strong style={{ color: "var(--text-primary)" }}>{host ? `${host.cpu_cores} cores` : "—"}</strong>
            </div>
            <div>
              <div className="stat-label">RAM Totale</div>
              <strong style={{ color: "var(--text-primary)" }}>{host ? `${host.memory_total_mb} MiB` : "—"}</strong>
            </div>
            <div>
              <div className="stat-label">VMs Actives</div>
              <strong style={{ color: "var(--accent)" }}>
                {vms.filter((v) => v.state === "running").length} / {vms.length}
              </strong>
            </div>
            <div>
              <div className="stat-label">Uptime</div>
              <strong style={{ color: "var(--text-primary)" }}>{host ? formatUptime(host.uptime_seconds) : "—"}</strong>
            </div>
            {onOpenTopology && (
              <button type="button" className="btn btn-sm" onClick={onOpenTopology}>
                <Share2 size={14} /> Topologie SVG
              </button>
            )}
          </div>
        </div>

        {/* Segmented RAM Allocation Strip */}
        <div style={{ marginTop: 12 }}>
          <div className="mono" style={{ display: "flex", justifyContent: "space-between", fontSize: "0.72rem", color: "var(--text-muted)", marginBottom: 4 }}>
            <span>ALLOCATION MÉMOIRE ({usedRamMb} / {host?.memory_total_mb ?? 0} MiB — {ramPct}%)</span>
            <span>VMs: {allocatedVmRamMb} MiB · Libre: {host?.memory_free_mb ?? 0} MiB</span>
          </div>
          <div style={{ height: 9, background: "var(--bg-input)", border: "1px solid var(--border)", borderRadius: 4, display: "flex", overflow: "hidden" }}>
            <div style={{ width: `${vmRamPct}%`, background: "linear-gradient(90deg, #ff9e44, #ff2e93)" }} title="RAM allouée aux VMs actives" />
            <div style={{ width: `${hostOverheadPct}%`, background: "#00f0ff" }} title="Système hôte & cache" />
          </div>
        </div>
      </div>

      <div className="grid-2">
        <SparklineChart title="Charge CPU Hyperviseur" values={cpuSeries} unit="%" color="var(--accent-cyan)" maxVal={100} />
        <SparklineChart title="Consommation RAM Hôte" values={memSeries} unit="%" color="var(--accent)" maxVal={100} />
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <h3 className="card-title">
              <Server size={15} style={{ verticalAlign: "middle", marginRight: 6, color: "var(--accent-cyan)" }} />
              Inventaire des instances ({vms.length})
            </h3>
            <span className="mono" style={{ fontSize: "0.72rem", color: "var(--text-muted)" }}>
              {host?.libvirt_uri || "qemu:///system"}
            </span>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Instance</th>
                  <th>État</th>
                  <th>vCPU / RAM</th>
                  <th>CPU live</th>
                </tr>
              </thead>
              <tbody>
                {vms.map((vm) => (
                  <tr key={vm.name} style={{ cursor: "pointer" }} onClick={() => onOpenVM(vm.name)}>
                    <td>
                      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                        <VMIdenticon name={vm.name} active={vm.state === "running"} />
                        <strong className="mono">{vm.name}</strong>
                      </div>
                    </td>
                    <td>
                      <StatusBadge value={vm.state} />
                    </td>
                    <td className="mono" style={{ fontSize: "0.8rem" }}>
                      {vm.vcpus}c · {vm.memory_mb} MiB
                    </td>
                    <td className="mono" style={{ fontSize: "0.8rem" }}>
                      {vm.cpu_percent.toFixed(1)}%
                    </td>
                  </tr>
                ))}
                {vms.length === 0 && (
                  <tr>
                    <td colSpan={4} style={{ color: "var(--text-muted)" }}>
                      Aucune VM détectée sur cet hyperviseur.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <h3 className="card-title">
              <HardDrive size={15} style={{ verticalAlign: "middle", marginRight: 6, color: "var(--accent-cyan)" }} />
              Pools de stockage & Alertes
            </h3>
            <span className="mono" style={{ fontSize: "0.72rem", color: "var(--text-muted)" }}>
              {pools.length} pools
            </span>
          </div>
          {pools.map((p) => (
            <div key={p.name} style={{ marginBottom: 12 }}>
              <div className="mono" style={{ display: "flex", justifyContent: "space-between", fontSize: "0.78rem", marginBottom: 4 }}>
                <span>
                  <strong>{p.name}</strong> <span style={{ color: "var(--text-muted)" }}>({p.path})</span>
                </span>
                <span>
                  {p.allocation_gb}/{p.capacity_gb} GiB ({p.usage_percent}%)
                </span>
              </div>
              <div className="progress-track">
                <div
                  className="progress-fill"
                  style={{
                    width: `${Math.min(100, p.usage_percent)}%`,
                    background: p.usage_percent > 85 ? "var(--danger)" : "var(--accent)",
                  }}
                />
              </div>
            </div>
          ))}

          <div style={{ marginTop: 16, borderTop: "1px solid var(--border)", paddingTop: 12 }}>
            <div className="stat-label" style={{ marginBottom: 8, display: "flex", alignItems: "center", gap: 6 }}>
              <BellRing size={13} color={unack.length > 0 ? "var(--danger)" : "var(--success)"} />
              Alertes actives ({unack.length})
            </div>
            {unack.slice(0, 4).map((a) => (
              <div key={a.id} className="alert-banner alert-error mono" style={{ marginBottom: 6, padding: "7px 10px", fontSize: "0.78rem" }}>
                {a.message}
              </div>
            ))}
            {unack.length === 0 && (
              <div className="mono" style={{ fontSize: "0.78rem", color: "var(--success)" }}>
                ● Système nominal — aucune alerte active.
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
