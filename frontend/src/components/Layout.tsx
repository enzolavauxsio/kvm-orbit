import React, { useEffect, useState } from "react";
import {
  Activity,
  ChevronRight,
  Clock,
  HardDrive,
  Layers,
  LogOut,
  Moon,
  Network,
  Server,
  Share2,
  Shield,
  Sun,
  TerminalSquare,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { HostInfo, StoragePool, VirtualNetwork, VMSummary } from "../types";
import { StatusBadge } from "./StatusBadge";
import { VMIdenticon } from "./VMIdenticon";

export type NavTab = "dashboard" | "vms" | "templates" | "schedules" | "storage" | "networks" | "topology" | "monitoring" | "audit";

interface Props {
  activeTab: NavTab;
  selectedVM: string | null;
  onSelectTab: (tab: NavTab) => void;
  onOpenVM: (name: string) => void;
  unackAlerts: number;
  wsConnected: boolean;
  host: HostInfo | null;
  vms: VMSummary[];
  pools: StoragePool[];
  networks: VirtualNetwork[];
  liveCpuPct?: number;
  liveMemPct?: number;
  children: React.ReactNode;
}

const TAB_LABELS: Record<NavTab, string> = {
  dashboard: "Vue d'ensemble",
  vms: "Machines Virtuelles",
  templates: "Templates Cloud-Init",
  schedules: "Sauvegardes Planifiées",
  storage: "Stockage & Volumes",
  networks: "Réseaux Virtuels",
  topology: "Topologie Réseau",
  monitoring: "Supervision & Alertes",
  audit: "Audit & RBAC",
};

export const Layout: React.FC<Props> = ({
  activeTab,
  selectedVM,
  onSelectTab,
  onOpenVM,
  unackAlerts,
  wsConnected,
  host,
  vms,
  pools,
  networks,
  liveCpuPct,
  liveMemPct,
  children,
}) => {
  const { user, logout } = useAuth();
  const [theme, setTheme] = useState<"dark" | "light">(() => {
    return (localStorage.getItem("kvm_orbit_theme") as "dark" | "light") || "dark";
  });

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("kvm_orbit_theme", theme);
  }, [theme]);

  const items: { id: NavTab; label: string; icon: React.ReactNode; badge?: number }[] = [
    { id: "dashboard", label: "Vue d'ensemble", icon: <Server size={16} /> },
    { id: "vms", label: "Machines Virtuelles", icon: <TerminalSquare size={16} />, badge: vms.length || undefined },
    { id: "templates", label: "Templates Cloud-Init", icon: <Layers size={16} /> },
    { id: "schedules", label: "Sauvegardes Planifiées", icon: <Clock size={16} /> },
    { id: "storage", label: "Stockage & Volumes", icon: <HardDrive size={16} /> },
    { id: "networks", label: "Réseaux Virtuels", icon: <Network size={16} /> },
    { id: "topology", label: "Topologie Réseau", icon: <Share2 size={16} /> },
    { id: "monitoring", label: "Supervision & Alertes", icon: <Activity size={16} />, badge: unackAlerts || undefined },
    { id: "audit", label: "Audit & RBAC", icon: <Shield size={16} /> },
  ];

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-left">
            <div className="brand-mark">VI</div>
            <div>
              <div className="brand-title">KVM ORBIT</div>
              <div className="brand-sub-vice">Vice Edition</div>
            </div>
          </div>
          <span className="brand-tag">{host?.driver_mode?.toUpperCase() || "SSH"}</span>
        </div>

        <div className="sidebar-scroll">
          <div>
            <div className="sidebar-section-label">Navigation</div>
            <nav className="nav-list">
              {items.map((item) => (
                <button
                  key={item.id}
                  className={`nav-item ${activeTab === item.id && !selectedVM ? "active" : ""}`}
                  onClick={() => onSelectTab(item.id)}
                >
                  <span className="nav-item-left">
                    {item.icon}
                    <span>{item.label}</span>
                  </span>
                  {item.badge !== undefined && item.badge > 0 ? (
                    <span className={`badge ${item.id === "monitoring" ? "badge-danger" : "badge-neutral"}`}>
                      {item.badge}
                    </span>
                  ) : null}
                </button>
              ))}
            </nav>
          </div>

          {/* Proxmox / Incus style live resource tree */}
          <div>
            <div className="sidebar-section-label">Arborescence Hyperviseur</div>
            <div className="tree-box">
              <div className="tree-node-header">
                <span className={`led ${host?.connected ? "led-on" : "led-off"}`} />
                <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {host?.hostname || "kvm-host"}
                </span>
              </div>

              <div className="tree-branch">
                {vms.map((vm) => (
                  <button
                    key={vm.name}
                    className={`tree-leaf ${activeTab === "vms" && selectedVM === vm.name ? "active" : ""}`}
                    onClick={() => onOpenVM(vm.name)}
                    title={`${vm.name} (${vm.state})`}
                  >
                    <span style={{ display: "flex", alignItems: "center", gap: 6, minWidth: 0 }}>
                      <VMIdenticon name={vm.name} active={vm.state === "running"} />
                      <span className="mono" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                        {vm.name}
                      </span>
                    </span>
                    <span
                      className={`led ${
                        vm.state === "running" ? "led-on" : vm.state === "paused" ? "led-warn" : "led-off"
                      }`}
                    />
                  </button>
                ))}

                {pools.map((pool) => (
                  <button
                    key={`pool-${pool.name}`}
                    className="tree-leaf"
                    onClick={() => onSelectTab("storage")}
                    title={`Pool ${pool.name} (${pool.usage_percent}%)`}
                  >
                    <span style={{ display: "flex", alignItems: "center", gap: 6, color: "var(--text-muted)" }}>
                      <HardDrive size={12} />
                      <span className="mono">{pool.name}</span>
                    </span>
                    <span className="mono" style={{ fontSize: "0.7rem", color: "var(--text-muted)" }}>
                      {pool.usage_percent}%
                    </span>
                  </button>
                ))}

                {networks.map((net) => (
                  <button
                    key={`net-${net.name}`}
                    className="tree-leaf"
                    onClick={() => onSelectTab("networks")}
                    title={`Réseau ${net.name} (${net.bridge})`}
                  >
                    <span style={{ display: "flex", alignItems: "center", gap: 6, color: "var(--text-muted)" }}>
                      <Network size={12} />
                      <span className="mono">{net.name}</span>
                    </span>
                    <span className={`led ${net.active ? "led-on" : "led-off"}`} />
                  </button>
                ))}
              </div>
            </div>
          </div>
        </div>

        <div style={{ borderTop: "1px solid var(--border)", padding: "12px 14px" }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 8 }}>
            <div>
              <div className="mono" style={{ fontSize: "0.82rem", fontWeight: 600 }}>
                {user?.username}
              </div>
              <div style={{ fontSize: "0.72rem", color: "var(--text-muted)" }}>{user?.full_name || "Session JWT"}</div>
            </div>
            <StatusBadge value={user?.role || "viewer"} />
          </div>
          <button className="btn btn-sm" style={{ width: "100%", justifyContent: "center" }} onClick={logout}>
            <LogOut size={14} /> Déconnexion
          </button>
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <div className="breadcrumb">
            <span>kvm</span>
            <ChevronRight size={13} />
            <span>{host?.hostname || "node"}</span>
            <ChevronRight size={13} />
            <strong>{TAB_LABELS[activeTab]}</strong>
            {selectedVM && (
              <>
                <ChevronRight size={13} />
                <strong style={{ color: "var(--accent)" }}>{selectedVM}</strong>
              </>
            )}
          </div>

          <div className="topbar-metrics">
            {liveCpuPct !== undefined && (
              <span>
                CPU <strong style={{ color: "var(--text-primary)" }}>{liveCpuPct.toFixed(1)}%</strong>
              </span>
            )}
            {liveMemPct !== undefined && (
              <span>
                RAM <strong style={{ color: "var(--text-primary)" }}>{liveMemPct.toFixed(1)}%</strong>
              </span>
            )}
            <span
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 6,
                color: wsConnected ? "var(--success)" : "var(--warning)",
              }}
            >
              <span className={`led ${wsConnected ? "led-on" : "led-warn"}`} />
              {wsConnected ? "LIVE" : "SYNC..."}
            </span>
            <button
              className="btn btn-sm"
              onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
              title={theme === "dark" ? "Passer au thème clair (Cockpit Paper)" : "Passer au thème sombre (Rack Obsidian)"}
            >
              {theme === "dark" ? <Sun size={14} /> : <Moon size={14} />}
            </button>
          </div>
        </header>

        <main className="page-content">
          {user?.using_default_password && activeTab !== "audit" && (
            <div
              className="alert-banner"
              style={{
                marginBottom: 16,
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: 12,
                flexWrap: "wrap",
                background: "rgba(255, 158, 68, 0.14)",
                border: "1px solid rgba(255, 158, 68, 0.5)",
                color: "var(--warning)",
              }}
            >
              <span>
                <strong>Sécurité :</strong> votre compte <code>{user.username}</code> utilise encore un mot de passe initial par défaut.
              </span>
              <button className="btn btn-sm btn-primary" onClick={() => onSelectTab("audit")}>
                Changer mon mot de passe
              </button>
            </div>
          )}
          {children}
        </main>
      </div>
    </div>
  );
};
