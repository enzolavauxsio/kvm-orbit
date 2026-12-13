import React, { useEffect, useState } from "react";
import { Clock, Pause, Play, Plus, Trash2, Zap } from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { SnapshotSchedule, VMSummary } from "../types";
import { StatusBadge } from "./StatusBadge";

interface Props {
  fixedVmName?: string;
  vms?: VMSummary[];
  onExecuted?: () => Promise<void>;
}

const INTERVAL_PRESETS = [
  { label: "Toutes les 15 min", value: 15 },
  { label: "Toutes les heures (60m)", value: 60 },
  { label: "Toutes les 6 heures", value: 360 },
  { label: "Toutes les 12 heures", value: 720 },
  { label: "Quotidien (24h)", value: 1440 },
];

export const SnapshotSchedulesPanel: React.FC<Props> = ({ fixedVmName, vms = [], onExecuted }) => {
  const { hasRole } = useAuth();
  const [schedules, setSchedules] = useState<SnapshotSchedule[]>([]);
  const [name, setName] = useState("");
  const [vmName, setVmName] = useState(fixedVmName || vms[0]?.name || "");
  const [intervalMinutes, setIntervalMinutes] = useState(360);
  const [retentionCount, setRetentionCount] = useState(5);
  const [prefix, setPrefix] = useState("auto");
  const [busyId, setBusyId] = useState<number | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (fixedVmName) {
      setVmName(fixedVmName);
    } else if (!vmName && vms.length > 0) {
      setVmName(vms[0].name);
    }
  }, [fixedVmName, vms]);

  const loadSchedules = async () => {
    try {
      const list = await api.listSnapshotSchedules(fixedVmName);
      setSchedules(list);
    } catch (err: any) {
      setError(err.message || "Erreur chargement des planifications");
    }
  };

  useEffect(() => {
    loadSchedules();
  }, [fixedVmName]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setNotice("");
    try {
      await api.createSnapshotSchedule({
        name,
        vm_name: fixedVmName || vmName,
        interval_minutes: Number(intervalMinutes),
        retention_count: Number(retentionCount),
        prefix,
        enabled: true,
      });
      setName("");
      setNotice("Planification de sauvegarde créée.");
      await loadSchedules();
    } catch (err: any) {
      setError(err.message || "Erreur lors de la création");
    }
  };

  const handleRunNow = async (sched: SnapshotSchedule) => {
    setError("");
    setNotice("");
    setBusyId(sched.id);
    try {
      const res = await api.runSnapshotScheduleNow(sched.id);
      setNotice(res.schedule?.last_message || "Snapshot planifié exécuté.");
      await loadSchedules();
      if (onExecuted) await onExecuted();
    } catch (err: any) {
      setError(err.message || "Échec lors de l'exécution du snapshot");
      await loadSchedules();
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="card">
      <div className="card-header">
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Clock size={16} color="var(--accent-cyan)" />
          <h3 className="card-title">
            Sauvegardes planifiées & rétention ({schedules.length})
          </h3>
        </div>
      </div>

      {error && <div className="alert-banner alert-error">{error}</div>}
      {notice && <div className="alert-banner alert-info">{notice}</div>}

      {hasRole("operator") && (
        <form
          onSubmit={handleCreate}
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))",
            gap: 10,
            alignItems: "end",
            marginBottom: 14,
            paddingBottom: 14,
            borderBottom: "1px solid var(--border)",
          }}
        >
          <div>
            <label className="form-label">Nom de la règle *</label>
            <input
              className="input"
              required
              placeholder="ex: Backup nuit"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          {!fixedVmName && (
            <div>
              <label className="form-label">VM cible</label>
              <select className="select" value={vmName} onChange={(e) => setVmName(e.target.value)} required>
                {vms.map((v) => (
                  <option key={v.name} value={v.name}>
                    {v.name}
                  </option>
                ))}
              </select>
            </div>
          )}
          <div>
            <label className="form-label">Fréquence</label>
            <select
              className="select"
              value={intervalMinutes}
              onChange={(e) => setIntervalMinutes(Number(e.target.value))}
            >
              {INTERVAL_PRESETS.map((p) => (
                <option key={p.value} value={p.value}>
                  {p.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="form-label">Rétention (garder N)</label>
            <input
              className="input mono"
              type="number"
              min={1}
              max={100}
              value={retentionCount}
              onChange={(e) => setRetentionCount(Number(e.target.value))}
            />
          </div>
          <div>
            <label className="form-label">Préfixe snapshot</label>
            <input
              className="input mono"
              required
              value={prefix}
              onChange={(e) => setPrefix(e.target.value)}
            />
          </div>
          <button type="submit" className="btn btn-primary" disabled={!fixedVmName && !vmName}>
            <Plus size={15} /> Planifier
          </button>
        </form>
      )}

      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Règle</th>
              {!fixedVmName && <th>VM</th>}
              <th>Fréquence / Rétention</th>
              <th>Dernière exécution</th>
              <th>Statut</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {schedules.map((s) => (
              <tr key={s.id}>
                <td>
                  <strong>{s.name}</strong>
                  <div className="mono" style={{ fontSize: "0.72rem", color: "var(--text-muted)" }}>
                    préfixe: {s.prefix}-*
                  </div>
                </td>
                {!fixedVmName && <td className="mono">{s.vm_name}</td>}
                <td className="mono" style={{ fontSize: "0.8rem" }}>
                  toutes les {s.interval_minutes} min · garder {s.retention_count}
                </td>
                <td style={{ fontSize: "0.78rem", color: "var(--text-secondary)" }}>
                  <div>{s.last_run_at ? new Date(s.last_run_at).toLocaleString("fr-FR") : "Jamais exécutée"}</div>
                  {s.last_message && (
                    <div className="mono" style={{ fontSize: "0.71rem", color: "var(--text-muted)" }}>
                      {s.last_message}
                    </div>
                  )}
                </td>
                <td>
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                    <StatusBadge value={s.enabled ? "active" : "shutoff"} />
                    {s.last_status !== "pending" && <StatusBadge value={s.last_status} />}
                  </div>
                </td>
                <td>
                  <div style={{ display: "flex", gap: 6 }}>
                    <button
                      className="btn btn-sm btn-primary"
                      disabled={!hasRole("operator") || busyId === s.id}
                      onClick={() => handleRunNow(s)}
                      title="Exécuter maintenant"
                    >
                      <Zap size={13} /> {busyId === s.id ? "..." : "Exécuter"}
                    </button>
                    <button
                      className="btn btn-sm"
                      disabled={!hasRole("operator")}
                      onClick={async () => {
                        await api.updateSnapshotSchedule(s.id, { enabled: !s.enabled });
                        await loadSchedules();
                      }}
                      title={s.enabled ? "Mettre en pause" : "Activer"}
                    >
                      {s.enabled ? <Pause size={13} /> : <Play size={13} />}
                    </button>
                    <button
                      className="btn btn-sm btn-danger"
                      disabled={!hasRole("operator")}
                      onClick={async () => {
                        await api.deleteSnapshotSchedule(s.id);
                        await loadSchedules();
                      }}
                    >
                      <Trash2 size={13} />
                    </button>
                  </div>
                </td>
              </tr>
            ))}
            {schedules.length === 0 && (
              <tr>
                <td colSpan={fixedVmName ? 5 : 6} style={{ color: "var(--text-muted)" }}>
                  Aucune sauvegarde automatique planifiée.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};
