import React, { useCallback, useEffect, useState } from "react";
import { Cpu, HardDrive, RefreshCw, Terminal } from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { StatusBadge } from "./StatusBadge";
import { GuestAgentInfo, GuestExecResult } from "../types";

interface Props {
  vmName: string;
  vmState: string;
}

const PRESET_COMMANDS = [
  { label: "Uptime", cmd: "uptime" },
  { label: "Disques", cmd: "df -h" },
  { label: "Mémoire", cmd: "free -m" },
  { label: "Réseau", cmd: "ip -brief a" },
  { label: "Services", cmd: "systemctl --failed || rc-status" },
];

function formatUptime(sec: number | null): string {
  if (sec === null || sec < 0) return "—";
  const d = Math.floor(sec / 86400);
  const h = Math.floor((sec % 86400) / 3600);
  const m = Math.floor((sec % 3600) / 60);
  return d > 0 ? `${d}j ${h}h ${m}m` : `${h}h ${m}m`;
}

export const GuestAgentPanel: React.FC<Props> = ({ vmName, vmState }) => {
  const { hasRole } = useAuth();
  const [info, setInfo] = useState<GuestAgentInfo | null>(null);
  const [loading, setLoading] = useState(false);
  const [command, setCommand] = useState("uname -a");
  const [execBusy, setExecBusy] = useState(false);
  const [execResult, setExecResult] = useState<GuestExecResult | null>(null);
  const [error, setError] = useState("");

  const loadInfo = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await api.getGuestAgentInfo(vmName);
      setInfo(data);
    } catch (err: any) {
      setError(err.message || "Erreur interrogation QEMU Guest Agent");
    } finally {
      setLoading(false);
    }
  }, [vmName]);

  useEffect(() => {
    loadInfo();
  }, [loadInfo, vmState]);

  const handleExec = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!command.trim()) return;
    setExecBusy(true);
    setError("");
    try {
      const res = await api.execGuestCommand(vmName, command.trim(), 15);
      setExecResult(res);
    } catch (err: any) {
      setError(err.message || "Échec exécution guest-exec");
    } finally {
      setExecBusy(false);
    }
  };

  return (
    <div className="card" data-testid="guest-agent-panel">
      <div className="card-header">
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Cpu size={16} color="var(--accent-cyan)" />
          <h3 className="card-title">QEMU Guest Agent (OS Invité)</h3>
          {info && (
            <StatusBadge value={info.available ? "active" : "inactive"} />
          )}
        </div>
        <button className="btn btn-sm" onClick={loadInfo} disabled={loading}>
          <RefreshCw size={14} /> {loading ? "Lecture..." : "Actualiser"}
        </button>
      </div>

      {error && <div className="alert-banner alert-error" style={{ marginBottom: 12 }}>{error}</div>}

      {info && !info.available && (
        <div
          className="alert-banner alert-warning"
          style={{ color: "var(--text-secondary)", marginBottom: 0 }}
        >
          <div style={{ color: "var(--warning)", fontWeight: 600, marginBottom: 6 }}>
            {info.reason || "QEMU Guest Agent non connecté."}
          </div>
          <div>
            Dans la VM Linux, installez et démarrez l'agent pour activer la télémétrie interne, <code>guest-exec</code> et <code>fsfreeze</code> :
          </div>
          <pre className="code-block" style={{ marginTop: 8, marginBottom: 0 }}>
            {"# Debian / Ubuntu\nsudo apt update && sudo apt install -y qemu-guest-agent && sudo systemctl enable --now qemu-guest-agent\n# Alpine\napk add qemu-guest-agent && rc-update add qemu-guest-agent default && rc-service qemu-guest-agent start"}
          </pre>
        </div>
      )}

      {info && info.available && (
        <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          {/* OS & Runtime Metadata */}
          <div className="grid-4">
            <div className="card" style={{ padding: 10 }}>
              <div className="metric-label">Système invité</div>
              <div style={{ fontWeight: 600, fontSize: "0.86rem" }}>
                {info.os_pretty_name || info.os_name || "Linux"}
              </div>
              <div className="mono" style={{ fontSize: "0.74rem", color: "var(--text-muted)" }}>
                {info.kernel_release || "—"}
              </div>
            </div>

            <div className="card" style={{ padding: 10 }}>
              <div className="metric-label">Hostname & Uptime</div>
              <div className="mono" style={{ fontWeight: 600, fontSize: "0.86rem" }}>
                {info.hostname || vmName}
              </div>
              <div className="mono" style={{ fontSize: "0.74rem", color: "var(--accent-cyan)" }}>
                Uptime : {formatUptime(info.uptime_seconds)}
              </div>
            </div>

            <div className="card" style={{ padding: 10 }}>
              <div className="metric-label">RAM OS réelle</div>
              {info.memory_total_mb !== null && info.memory_used_percent !== null ? (
                <>
                  <div className="mono" style={{ fontWeight: 600, fontSize: "0.86rem" }}>
                    {info.memory_used_percent.toFixed(1)}% utilisés
                  </div>
                  <div className="progress-track" style={{ marginTop: 4, marginBottom: 4 }}>
                    <div
                      className="progress-fill"
                      style={{
                        width: `${Math.min(100, info.memory_used_percent)}%`,
                        background: info.memory_used_percent > 85 ? "var(--danger)" : "var(--accent-cyan)",
                      }}
                    />
                  </div>
                  <div className="mono" style={{ fontSize: "0.72rem", color: "var(--text-muted)" }}>
                    Libre : {info.memory_available_mb} / {info.memory_total_mb} Mo
                  </div>
                </>
              ) : (
                <div style={{ fontSize: "0.8rem", color: "var(--text-muted)" }}>Indisponible</div>
              )}
            </div>

            <div className="card" style={{ padding: 10 }}>
              <div className="metric-label">Sessions actives</div>
              <div className="mono" style={{ fontSize: "0.82rem" }}>
                {info.users.length > 0 ? info.users.join(", ") : "Aucune session TTY"}
              </div>
            </div>
          </div>

          {/* Mounted Filesystems & Interfaces */}
          <div className="grid-2">
            <div>
              <div className="form-label">
                <HardDrive size={12} style={{ verticalAlign: "middle", marginRight: 4 }} />
                Partitions montées ({info.filesystems.length})
              </div>
              {info.filesystems.length === 0 ? (
                <div style={{ fontSize: "0.8rem", color: "var(--text-muted)" }}>Aucun point de montage remonté.</div>
              ) : (
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Point</th>
                        <th>FS</th>
                        <th>Utilisation</th>
                      </tr>
                    </thead>
                    <tbody>
                      {info.filesystems.map((fs, i) => (
                        <tr key={i}>
                          <td>
                            <code>{fs.mountpoint}</code>{" "}
                            <span style={{ fontSize: "0.72rem", color: "var(--text-muted)" }}>({fs.name})</span>
                          </td>
                          <td>{fs.fs_type || "—"}</td>
                          <td style={{ minWidth: 150 }}>
                            <div className="mono" style={{ fontSize: "0.75rem" }}>
                              {fs.used_gb} / {fs.total_gb} Go ({fs.usage_percent}%)
                            </div>
                            <div className="progress-track" style={{ marginTop: 3 }}>
                              <div
                                className="progress-fill"
                                style={{
                                  width: `${Math.min(100, fs.usage_percent)}%`,
                                  background:
                                    fs.usage_percent > 88
                                      ? "var(--danger)"
                                      : fs.usage_percent > 75
                                      ? "var(--warning)"
                                      : "var(--success)",
                                }}
                              />
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            <div>
              <div className="form-label">Interfaces vues par l'OS ({info.interfaces.length})</div>
              {info.interfaces.length === 0 ? (
                <div style={{ fontSize: "0.8rem", color: "var(--text-muted)" }}>Aucune interface détectée.</div>
              ) : (
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Interface</th>
                        <th>MAC</th>
                        <th>Adresses IP</th>
                      </tr>
                    </thead>
                    <tbody>
                      {info.interfaces.map((iface, i) => (
                        <tr key={i}>
                          <td><code>{iface.name}</code></td>
                          <td className="mono" style={{ fontSize: "0.76rem" }}>{iface.mac || "—"}</td>
                          <td className="mono" style={{ fontSize: "0.76rem", color: "var(--accent-cyan)" }}>
                            {iface.ip_addresses.length > 0 ? iface.ip_addresses.join(", ") : "—"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>

          {/* Remote Diagnostic Command Execution (admin only) */}
          {hasRole("admin") && (
            <div style={{ borderTop: "1px solid var(--border)", paddingTop: 12 }}>
              <div className="form-label" style={{ display: "flex", alignItems: "center", gap: 6 }}>
                <Terminal size={13} color="var(--accent)" />
                Diagnostic à distance (<code>guest-exec</code> · audité)
              </div>

              <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 8 }}>
                {PRESET_COMMANDS.map((p) => (
                  <button
                    key={p.label}
                    type="button"
                    className="btn btn-sm"
                    onClick={() => setCommand(p.cmd)}
                  >
                    {p.label}
                  </button>
                ))}
              </div>

              <form onSubmit={handleExec} style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <input
                  className="input mono"
                  style={{ flex: 1, minWidth: 260 }}
                  value={command}
                  onChange={(e) => setCommand(e.target.value)}
                  placeholder="ex: systemctl status nginx"
                  required
                />
                <button type="submit" className="btn btn-primary btn-sm" disabled={execBusy}>
                  <Terminal size={14} /> {execBusy ? "Exécution..." : "Exécuter"}
                </button>
              </form>

              {execResult && (
                <div style={{ marginTop: 10 }}>
                  <div style={{ display: "flex", gap: 8, alignItems: "center", marginBottom: 6, fontSize: "0.78rem" }}>
                    <StatusBadge value={execResult.exit_code === 0 ? "success" : "error"} />
                    <span className="mono">
                      exit {execResult.exit_code ?? "?"} · pid {execResult.pid} · {execResult.duration_ms} ms
                    </span>
                  </div>
                  {(execResult.stdout || execResult.stderr) && (
                    <pre className="code-block" style={{ margin: 0 }}>
                      {execResult.stdout}
                      {execResult.stderr ? `\n[stderr]\n${execResult.stderr}` : ""}
                    </pre>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
