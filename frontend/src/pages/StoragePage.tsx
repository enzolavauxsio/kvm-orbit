import React, { useEffect, useState } from "react";
import { Database, HardDrive, Plus, Trash2 } from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { ConfirmSensitiveModal } from "../components/ConfirmSensitiveModal";
import { StatusBadge } from "../components/StatusBadge";
import { StoragePool } from "../types";

interface Props {
  pools: StoragePool[];
  onRefresh: () => Promise<void>;
}

export const StoragePage: React.FC<Props> = ({ pools, onRefresh }) => {
  const { hasRole } = useAuth();
  const [selectedPool, setSelectedPool] = useState(pools[0]?.name || "default");
  const [volName, setVolName] = useState("");
  const [capacityGb, setCapacityGb] = useState(10);
  const [format, setFormat] = useState<"qcow2" | "raw">("qcow2");
  const [error, setError] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<{ pool: string; vol: string } | null>(null);

  useEffect(() => {
    if (pools.length > 0 && !pools.some((p) => p.name === selectedPool)) {
      setSelectedPool(pools[0].name);
    }
  }, [pools, selectedPool]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    try {
      const normalized = volName.endsWith(`.${format}`) ? volName : `${volName}.${format}`;
      await api.createVolume(selectedPool, { name: normalized, capacity_gb: Number(capacityGb), format });
      setVolName("");
      await onRefresh();
    } catch (err: any) {
      setError(err.message || "Erreur lors de la création du volume");
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      {error && <div className="alert-banner alert-error">{error}</div>}

      {hasRole("admin") && (
        <div className="card">
          <div className="card-header">
            <h3 className="card-title">
              <Database size={15} style={{ verticalAlign: "middle", marginRight: 6, color: "var(--accent-cyan)" }} />
              Créer un volume disque
            </h3>
          </div>
          <form onSubmit={handleCreate} style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "flex-end" }}>
            <div>
              <label className="form-label">Pool</label>
              <select className="select" value={selectedPool} onChange={(e) => setSelectedPool(e.target.value)}>
                {pools.map((p) => (
                  <option key={p.name} value={p.name}>
                    {p.name} ({p.available_gb} Go libres)
                  </option>
                ))}
              </select>
            </div>
            <div style={{ flex: 1, minWidth: 200 }}>
              <label className="form-label">Nom du volume</label>
              <input
                className="input"
                placeholder="ex: data-disk-01"
                value={volName}
                onChange={(e) => setVolName(e.target.value)}
                required
              />
            </div>
            <div style={{ width: 120 }}>
              <label className="form-label">Taille (Go)</label>
              <input
                className="input"
                type="number"
                min={1}
                value={capacityGb}
                onChange={(e) => setCapacityGb(Number(e.target.value))}
              />
            </div>
            <div style={{ width: 120 }}>
              <label className="form-label">Format</label>
              <select className="select" value={format} onChange={(e) => setFormat(e.target.value as "qcow2" | "raw")}>
                <option value="qcow2">qcow2</option>
                <option value="raw">raw</option>
              </select>
            </div>
            <button type="submit" className="btn btn-primary">
              <Plus size={16} /> Créer volume
            </button>
          </form>
        </div>
      )}

      {pools.map((pool) => (
        <div key={pool.name} className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">
                <HardDrive size={15} style={{ verticalAlign: "middle", marginRight: 6, color: "var(--accent-cyan)" }} />
                Pool : {pool.name} <StatusBadge value={pool.state} />
              </h3>
              <div className="mono" style={{ fontSize: "0.78rem", color: "var(--text-muted)", marginTop: 2 }}>
                Chemin : {pool.path || "—"} · Alloué : {pool.allocation_gb} Go / {pool.capacity_gb} Go (Libre : {pool.available_gb} Go)
              </div>
            </div>
            <strong className="mono">{pool.usage_percent}%</strong>
          </div>

          <div className="progress-track" style={{ marginBottom: 14 }}>
            <div
              className="progress-fill"
              style={{
                width: `${Math.min(100, pool.usage_percent)}%`,
                background: pool.usage_percent > 85 ? "var(--danger)" : "var(--accent)",
              }}
            />
          </div>

          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Volume</th>
                  <th>Format</th>
                  <th>Capacité</th>
                  <th>Alloué</th>
                  <th>Chemin</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {pool.volumes.map((v) => (
                  <tr key={v.name}>
                    <td>
                      <strong className="mono">{v.name}</strong>
                    </td>
                    <td className="mono">{v.format}</td>
                    <td className="mono">{v.capacity_gb} Go</td>
                    <td className="mono">{v.allocation_gb} Go</td>
                    <td className="mono" style={{ fontSize: "0.76rem", color: "var(--text-secondary)" }}>{v.path}</td>
                    <td>
                      <button
                        className="btn btn-sm btn-danger"
                        disabled={!hasRole("admin")}
                        onClick={() => setDeleteTarget({ pool: pool.name, vol: v.name })}
                      >
                        <Trash2 size={14} /> Supprimer
                      </button>
                    </td>
                  </tr>
                ))}
                {pool.volumes.length === 0 && (
                  <tr>
                    <td colSpan={6} style={{ color: "var(--text-muted)" }}>
                      Aucun volume dans ce pool.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      ))}

      {deleteTarget && (
        <ConfirmSensitiveModal
          title={`Supprimer le volume '${deleteTarget.vol}'`}
          description="Attention : la suppression d'un volume efface définitivement son image disque sur l'hyperviseur."
          targetName={deleteTarget.vol}
          actionLabel="Supprimer le volume"
          onCancel={() => setDeleteTarget(null)}
          onConfirm={async (confirmName) => {
            await api.deleteVolume(deleteTarget.pool, deleteTarget.vol, confirmName);
            setDeleteTarget(null);
            await onRefresh();
          }}
        />
      )}
    </div>
  );
};
