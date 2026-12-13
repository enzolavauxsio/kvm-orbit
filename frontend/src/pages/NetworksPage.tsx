import React, { useState } from "react";
import { Network, Play, Plus, Share2, Square, Trash2 } from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { ConfirmSensitiveModal } from "../components/ConfirmSensitiveModal";
import { StatusBadge } from "../components/StatusBadge";
import { VirtualNetwork } from "../types";

interface Props {
  networks: VirtualNetwork[];
  onRefresh: () => Promise<void>;
  onOpenTopology?: () => void;
}

export const NetworksPage: React.FC<Props> = ({ networks, onRefresh, onOpenTopology }) => {
  const { hasRole } = useAuth();
  const [name, setName] = useState("");
  const [forwardMode, setForwardMode] = useState<"nat" | "isolated">("nat");
  const [subnetIp, setSubnetIp] = useState("192.168.160.1");
  const [dhcpStart, setDhcpStart] = useState("192.168.160.10");
  const [dhcpEnd, setDhcpEnd] = useState("192.168.160.200");
  const [error, setError] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<string | null>(null);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    try {
      await api.createNetwork({
        name,
        forward_mode: forwardMode,
        subnet_ip: subnetIp,
        netmask: "255.255.255.0",
        dhcp_start: dhcpStart,
        dhcp_end: dhcpEnd,
        autostart: true,
      });
      setName("");
      await onRefresh();
    } catch (err: any) {
      setError(err.message || "Erreur lors de la création du réseau");
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      {error && <div className="alert-banner alert-error">{error}</div>}

      <div className="card" style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 12 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <Network size={18} color="var(--accent-cyan)" />
          <div>
            <h3 className="card-title">Réseaux virtuels libvirt ({networks.length})</h3>
            <div className="mono" style={{ fontSize: "0.74rem", color: "var(--text-muted)" }}>
              Bridges NAT/isolés, plages DHCP et baux actifs attribués aux VMs
            </div>
          </div>
        </div>
        {onOpenTopology && (
          <button type="button" className="btn btn-primary btn-sm" onClick={onOpenTopology}>
            <Share2 size={14} /> Carte Topologie SVG
          </button>
        )}
      </div>

      {hasRole("admin") && (
        <div className="card">
          <div className="card-header">
            <h3 className="card-title">Créer un réseau virtuel libvirt</h3>
          </div>
          <form onSubmit={handleCreate} style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", gap: 10, alignItems: "end" }}>
            <div>
              <label className="form-label">Nom</label>
              <input className="input" placeholder="ex: lan-lab" value={name} onChange={(e) => setName(e.target.value)} required />
            </div>
            <div>
              <label className="form-label">Mode</label>
              <select className="select" value={forwardMode} onChange={(e) => setForwardMode(e.target.value as "nat" | "isolated")}>
                <option value="nat">NAT</option>
                <option value="isolated">Isolé (interne)</option>
              </select>
            </div>
            <div>
              <label className="form-label">Passerelle (/24)</label>
              <input className="input" value={subnetIp} onChange={(e) => setSubnetIp(e.target.value)} />
            </div>
            <div>
              <label className="form-label">DHCP Début</label>
              <input className="input" value={dhcpStart} onChange={(e) => setDhcpStart(e.target.value)} />
            </div>
            <div>
              <label className="form-label">DHCP Fin</label>
              <input className="input" value={dhcpEnd} onChange={(e) => setDhcpEnd(e.target.value)} />
            </div>
            <button type="submit" className="btn btn-primary">
              <Plus size={16} /> Créer réseau
            </button>
          </form>
        </div>
      )}

      {networks.map((net) => (
        <div key={net.name} className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">
                <Network size={15} style={{ verticalAlign: "middle", marginRight: 6, color: "var(--accent-cyan)" }} />
                {net.name} <StatusBadge value={net.active ? "active" : "inactive"} />
              </h3>
              <div style={{ fontSize: "0.82rem", color: "var(--text-secondary)" }}>
                Bridge : <code>{net.bridge || "auto"}</code> · Mode : <strong>{net.forward_mode}</strong> · Sous-réseau : {net.cidr || "—"} · DHCP : {net.dhcp_start} – {net.dhcp_end}
              </div>
            </div>

            <div style={{ display: "flex", gap: 8 }}>
              {net.active ? (
                <button
                  className="btn btn-sm"
                  disabled={!hasRole("operator")}
                  onClick={async () => {
                    await api.stopNetwork(net.name);
                    await onRefresh();
                  }}
                >
                  <Square size={14} /> Arrêter
                </button>
              ) : (
                <button
                  className="btn btn-sm"
                  disabled={!hasRole("operator")}
                  onClick={async () => {
                    await api.startNetwork(net.name);
                    await onRefresh();
                  }}
                >
                  <Play size={14} /> Démarrer
                </button>
              )}
              <button
                className="btn btn-sm btn-danger"
                disabled={!hasRole("admin") || net.name === "default"}
                onClick={() => setDeleteTarget(net.name)}
                title={net.name === "default" ? "Le réseau default est protégé" : "Supprimer"}
              >
                <Trash2 size={14} />
              </button>
            </div>
          </div>

          <div style={{ fontSize: "0.82rem", color: "var(--text-muted)", marginBottom: 8 }}>
            Baux DHCP actifs ({net.leases.length})
          </div>
          {net.leases.length > 0 ? (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>IP</th>
                    <th>MAC</th>
                    <th>Hostname</th>
                    <th>Expiration</th>
                  </tr>
                </thead>
                <tbody>
                  {net.leases.map((l, idx) => (
                    <tr key={idx}>
                      <td>
                        <code>{l.ip_address}</code>
                      </td>
                      <td>
                        <code>{l.mac}</code>
                      </td>
                      <td>{l.hostname || "—"}</td>
                      <td>{l.expiry_time || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div style={{ fontSize: "0.82rem", color: "var(--text-muted)" }}>Aucun bail DHCP actif.</div>
          )}
        </div>
      ))}

      {deleteTarget && (
        <ConfirmSensitiveModal
          title={`Supprimer le réseau '${deleteTarget}'`}
          description="Les VMs connectées à ce réseau perdront leur connectivité virtuelle."
          targetName={deleteTarget}
          actionLabel="Supprimer le réseau"
          onCancel={() => setDeleteTarget(null)}
          onConfirm={async (confirmName) => {
            await api.deleteNetwork(deleteTarget, confirmName);
            setDeleteTarget(null);
            await onRefresh();
          }}
        />
      )}
    </div>
  );
};
