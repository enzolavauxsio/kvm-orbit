import React, { useState } from "react";
import { Copy, Monitor, Pause, Play, Plus, Power, RotateCw, Search, Square, Trash2 } from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { CloneVMModal } from "../components/CloneVMModal";
import { ConfirmSensitiveModal } from "../components/ConfirmSensitiveModal";
import { CreateVMModal } from "../components/CreateVMModal";
import { StatusBadge } from "../components/StatusBadge";
import { VMIdenticon } from "../components/VMIdenticon";
import { StoragePool, VirtualNetwork, VMSummary } from "../types";

interface Props {
  vms: VMSummary[];
  pools: StoragePool[];
  networks: VirtualNetwork[];
  onRefresh: () => Promise<void>;
  onOpenVM: (name: string) => void;
}

export const VMsPage: React.FC<Props> = ({ vms, pools, networks, onRefresh, onOpenVM }) => {
  const { hasRole } = useAuth();
  const [search, setSearch] = useState("");
  const [stateFilter, setStateFilter] = useState("all");
  const [showCreate, setShowCreate] = useState(false);
  const [busyVM, setBusyVM] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [sensitiveTarget, setSensitiveTarget] = useState<{
    mode: "delete" | "destroy";
    vmName: string;
  } | null>(null);
  const [cloneSource, setCloneSource] = useState<string | null>(null);

  const filtered = vms.filter((vm) => {
    const matchName = vm.name.toLowerCase().includes(search.toLowerCase());
    const matchState = stateFilter === "all" || vm.state === stateFilter;
    return matchName && matchState;
  });

  const runAction = async (vmName: string, fn: () => Promise<any>) => {
    setError("");
    setBusyVM(vmName);
    try {
      await fn();
      await onRefresh();
    } catch (err: any) {
      setError(err.message || "Erreur d'exécution");
    } finally {
      setBusyVM(null);
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div className="card" style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 12 }}>
        <div style={{ display: "flex", gap: 10, flex: 1, minWidth: 260, alignItems: "center", flexWrap: "wrap" }}>
          <div style={{ position: "relative", flex: "1 1 220px", maxWidth: 280 }}>
            <Search size={14} style={{ position: "absolute", left: 10, top: "50%", transform: "translateY(-50%)", color: "var(--text-muted)" }} />
            <input
              className="input"
              style={{ paddingLeft: 32 }}
              placeholder="Rechercher une VM..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <select className="select" style={{ maxWidth: 195 }} value={stateFilter} onChange={(e) => setStateFilter(e.target.value)}>
            <option value="all">Tous les états ({vms.length})</option>
            <option value="running">En cours (running)</option>
            <option value="shutoff">Arrêtée (shutoff)</option>
            <option value="paused">En pause (paused)</option>
          </select>
          <span className="badge badge-neutral">
            {filtered.length} / {vms.length} VMs
          </span>
        </div>

        <button className="btn btn-primary" disabled={!hasRole("admin")} onClick={() => setShowCreate(true)}>
          <Plus size={16} /> Nouvelle VM
        </button>
      </div>

      {error && <div className="alert-banner alert-error">{error}</div>}

      <div className="card">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Nom</th>
                <th>État</th>
                <th>Ressources</th>
                <th>CPU / RAM live</th>
                <th>Réseaux</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((vm) => {
                const isRunning = vm.state === "running";
                const isPaused = vm.state === "paused";
                const isOff = vm.state === "shutoff";
                const busy = busyVM === vm.name;

                return (
                  <tr key={vm.name}>
                    <td>
                      <div style={{ display: "flex", alignItems: "center", gap: 9 }}>
                        <VMIdenticon name={vm.name} active={isRunning} />
                        <div>
                          <button
                            onClick={() => onOpenVM(vm.name)}
                            className="mono"
                            style={{
                              background: "none",
                              border: "none",
                              padding: 0,
                              color: "var(--accent)",
                              fontWeight: 600,
                              cursor: "pointer",
                              fontSize: "0.9rem",
                            }}
                          >
                            {vm.name}
                          </button>
                          <div className="mono" style={{ fontSize: "0.7rem", color: "var(--text-muted)" }}>
                            {vm.uuid}
                          </div>
                        </div>
                      </div>
                    </td>
                    <td>
                      <StatusBadge value={vm.state} />
                    </td>
                    <td className="mono" style={{ fontSize: "0.82rem" }}>
                      {vm.vcpus} vCPU · {vm.memory_mb} MiB
                    </td>
                    <td className="mono" style={{ fontSize: "0.82rem" }}>
                      {vm.cpu_percent.toFixed(1)}% · {vm.memory_percent.toFixed(1)}%
                    </td>
                    <td className="mono" style={{ fontSize: "0.8rem" }}>
                      {vm.networks.join(", ") || "—"}
                    </td>
                    <td>
                      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                        {isOff && (
                          <>
                            <button
                              className="btn btn-sm"
                              disabled={!hasRole("operator") || busy}
                              onClick={() => runAction(vm.name, () => api.startVM(vm.name))}
                              title="Démarrer"
                            >
                              <Play size={14} /> Démarrer
                            </button>
                            <button
                              className="btn btn-sm"
                              disabled={!hasRole("admin") || busy}
                              onClick={() => setCloneSource(vm.name)}
                              title="Cloner la VM"
                            >
                              <Copy size={14} /> Cloner
                            </button>
                          </>
                        )}
                        {isRunning && (
                          <>
                            <button
                              className="btn btn-sm btn-primary"
                              disabled={!hasRole("operator") || busy}
                              onClick={() => onOpenVM(vm.name)}
                              title="Ouvrir la console noVNC & détails"
                            >
                              <Monitor size={14} /> Console
                            </button>
                            <button
                              className="btn btn-sm"
                              disabled={!hasRole("operator") || busy}
                              onClick={() => runAction(vm.name, () => api.shutdownVM(vm.name))}
                              title="Arrêt propre ACPI"
                            >
                              <Power size={14} /> Arrêt
                            </button>
                            <button
                              className="btn btn-sm"
                              disabled={!hasRole("operator") || busy}
                              onClick={() => runAction(vm.name, () => api.rebootVM(vm.name))}
                              title="Redémarrer"
                            >
                              <RotateCw size={14} />
                            </button>
                            <button
                              className="btn btn-sm"
                              disabled={!hasRole("operator") || busy}
                              onClick={() => runAction(vm.name, () => api.suspendVM(vm.name))}
                              title="Mettre en pause"
                            >
                              <Pause size={14} />
                            </button>
                            <button
                              className="btn btn-sm btn-danger"
                              disabled={!hasRole("operator") || busy}
                              onClick={() => setSensitiveTarget({ mode: "destroy", vmName: vm.name })}
                              title="Arrêt forcé (Destroy)"
                            >
                              <Square size={14} /> Arrêt forcé
                            </button>
                          </>
                        )}
                        {isPaused && (
                          <button
                            className="btn btn-sm"
                            disabled={!hasRole("operator") || busy}
                            onClick={() => runAction(vm.name, () => api.resumeVM(vm.name))}
                          >
                            <Play size={14} /> Reprendre
                          </button>
                        )}
                        <button
                          className="btn btn-sm btn-danger"
                          disabled={!hasRole("admin") || busy}
                          onClick={() => setSensitiveTarget({ mode: "delete", vmName: vm.name })}
                          title="Supprimer la VM"
                        >
                          <Trash2 size={14} />
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
              {filtered.length === 0 && (
                <tr>
                  <td colSpan={6} style={{ color: "var(--text-muted)" }}>
                    Aucune machine virtuelle ne correspond au filtre.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {showCreate && (
        <CreateVMModal
          pools={pools}
          networks={networks}
          onClose={() => setShowCreate(false)}
          onCreated={async () => {
            setShowCreate(false);
            await onRefresh();
          }}
        />
      )}

      {sensitiveTarget && (
        <ConfirmSensitiveModal
          title={
            sensitiveTarget.mode === "delete"
              ? `Supprimer la VM '${sensitiveTarget.vmName}'`
              : `Arrêt forcé de '${sensitiveTarget.vmName}'`
          }
          description={
            sensitiveTarget.mode === "delete"
              ? "Cette action supprime la définition libvirt de la VM et ses métadonnées de snapshots."
              : "L'arrêt forcé (virsh destroy) coupe l'alimentation virtuelle brutalement, comme un débranchement électrique."
          }
          targetName={sensitiveTarget.vmName}
          actionLabel={sensitiveTarget.mode === "delete" ? "Supprimer définitivement" : "Forcer l'arrêt"}
          showDeleteStorage={sensitiveTarget.mode === "delete"}
          onCancel={() => setSensitiveTarget(null)}
          onConfirm={async (confirmName, deleteStorage) => {
            if (sensitiveTarget.mode === "delete") {
              await api.deleteVM(sensitiveTarget.vmName, confirmName, deleteStorage);
            } else {
              await api.forceOffVM(sensitiveTarget.vmName, confirmName);
            }
            setSensitiveTarget(null);
            await onRefresh();
          }}
        />
      )}

      {cloneSource && (
        <CloneVMModal
          sourceVMName={cloneSource}
          onCancel={() => setCloneSource(null)}
          onCloned={async (newName) => {
            setCloneSource(null);
            await onRefresh();
            onOpenVM(newName);
          }}
        />
      )}
    </div>
  );
};
