import React, { useCallback, useEffect, useState } from "react";
import { api, getStoredToken } from "./api/client";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { Layout, NavTab } from "./components/Layout";
import { LoginPage } from "./pages/LoginPage";
import { DashboardPage } from "./pages/DashboardPage";
import { VMsPage } from "./pages/VMsPage";
import { VMDetailPage } from "./pages/VMDetailPage";
import { StoragePage } from "./pages/StoragePage";
import { SchedulesPage } from "./pages/SchedulesPage";
import { TemplatesPage } from "./pages/TemplatesPage";
import { NetworksPage } from "./pages/NetworksPage";
import { TopologyPage } from "./pages/TopologyPage";
import { MonitoringPage } from "./pages/MonitoringPage";
import { AuditUsersPage } from "./pages/AuditUsersPage";
import { AlertEvent, HostInfo, LiveVMTelemetry, MetricSample, StoragePool, VirtualNetwork, VMSummary } from "./types";

const AuthenticatedShell: React.FC = () => {
  const { user } = useAuth();
  const [tab, setTab] = useState<NavTab>("dashboard");
  const [selectedVM, setSelectedVM] = useState<string | null>(null);
  const [host, setHost] = useState<HostInfo | null>(null);
  const [vms, setVms] = useState<VMSummary[]>([]);
  const [pools, setPools] = useState<StoragePool[]>([]);
  const [networks, setNetworks] = useState<VirtualNetwork[]>([]);
  const [alerts, setAlerts] = useState<AlertEvent[]>([]);
  const [hostHistory, setHostHistory] = useState<MetricSample[]>([]);
  const [liveVmTelemetry, setLiveVmTelemetry] = useState<Record<string, LiveVMTelemetry>>({});
  const [wsConnected, setWsConnected] = useState(false);
  const [globalError, setGlobalError] = useState("");

  const refreshAll = useCallback(async () => {
    try {
      setGlobalError("");
      const [h, v, p, n, a] = await Promise.all([
        api.getHostInfo(),
        api.listVMs(),
        api.listPools(),
        api.listNetworks(),
        api.listAlertEvents(false),
      ]);
      setHost(h);
      setVms(v);
      setPools(p);
      setNetworks(n);
      setAlerts(a);
      const hist = await api.getMetricHistory("host", h.hostname, 40);
      setHostHistory(hist);
    } catch (err: any) {
      setGlobalError(err.message || "Erreur de communication avec l'hyperviseur KVM");
    }
  }, []);

  useEffect(() => {
    refreshAll();
    const poll = setInterval(refreshAll, 15000);
    return () => clearInterval(poll);
  }, [refreshAll]);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) return;
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${protocol}//${window.location.host}/ws/telemetry?token=${encodeURIComponent(token)}`;
    const ws = new WebSocket(wsUrl);

    ws.onopen = () => setWsConnected(true);
    ws.onclose = () => setWsConnected(false);
    ws.onerror = () => setWsConnected(false);
    ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data);
        if (msg.type === "telemetry" && msg.data) {
          const hostSample = msg.data.host;
          if (hostSample) {
            setHostHistory((prev) => [...prev.slice(-39), hostSample]);
          }
          const vmMap = msg.data.vms || {};
          setLiveVmTelemetry(vmMap);
          setVms((prev) =>
            prev.map((vm) => {
              const live = vmMap[vm.name];
              return live
                ? { ...vm, cpu_percent: live.cpu_percent, memory_percent: live.memory_percent }
                : vm;
            })
          );
          if (Array.isArray(msg.data.alerts) && msg.data.alerts.length > 0) {
            api.listAlertEvents(false).then(setAlerts).catch(() => {});
          }
        }
      } catch {
        // ignore malformed telemetry message
      }
    };

    return () => ws.close();
  }, [user?.username]);

  const unackAlerts = alerts.filter((a) => !a.acknowledged).length;
  const latestHost = hostHistory[hostHistory.length - 1];

  const openVM = (name: string) => {
    setSelectedVM(name);
    setTab("vms");
  };

  return (
    <Layout
      activeTab={tab}
      selectedVM={selectedVM}
      onSelectTab={(next) => {
        setSelectedVM(null);
        setTab(next);
      }}
      onOpenVM={openVM}
      unackAlerts={unackAlerts}
      wsConnected={wsConnected}
      host={host}
      vms={vms}
      pools={pools}
      networks={networks}
      liveCpuPct={latestHost?.cpu_percent}
      liveMemPct={latestHost?.memory_percent}
    >
      {globalError && <div className="alert-banner alert-error">{globalError}</div>}

      {tab === "dashboard" && (
        <DashboardPage
          host={host}
          vms={vms}
          pools={pools}
          hostHistory={hostHistory}
          alerts={alerts}
          onOpenVM={openVM}
          onOpenTopology={() => setTab("topology")}
        />
      )}

      {tab === "vms" &&
        (selectedVM ? (
          <VMDetailPage
            vmName={selectedVM}
            pools={pools}
            networks={networks}
            onBack={() => setSelectedVM(null)}
            onOpenVM={openVM}
            onRefreshParent={refreshAll}
          />
        ) : (
          <VMsPage vms={vms} pools={pools} networks={networks} onRefresh={refreshAll} onOpenVM={openVM} />
        ))}

      {tab === "templates" && (
        <TemplatesPage
          pools={pools}
          networks={networks}
          onRefresh={refreshAll}
          onVMProvisioned={async () => {
            await refreshAll();
            setSelectedVM(null);
            setTab("vms");
          }}
        />
      )}

      {tab === "schedules" && <SchedulesPage vms={vms} onRefresh={refreshAll} />}

      {tab === "storage" && <StoragePage pools={pools} onRefresh={refreshAll} />}

      {tab === "networks" && (
        <NetworksPage
          networks={networks}
          onRefresh={refreshAll}
          onOpenTopology={() => setTab("topology")}
        />
      )}

      {tab === "topology" && (
        <TopologyPage
          liveVmTelemetry={liveVmTelemetry}
          liveHostTelemetry={latestHost}
          onOpenVM={openVM}
          onOpenNetworks={() => setTab("networks")}
          onRefreshParent={refreshAll}
        />
      )}

      {tab === "monitoring" && (
        <MonitoringPage
          host={host}
          vms={vms}
          alerts={alerts}
          onRefreshAlerts={async () => {
            const a = await api.listAlertEvents(false);
            setAlerts(a);
          }}
        />
      )}

      {tab === "audit" && <AuditUsersPage />}
    </Layout>
  );
};

const Root: React.FC = () => {
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="login-grid-bg">
        <span className="mono" style={{ color: "var(--text-secondary)" }}>
          Initialisation KVM Orbit...
        </span>
      </div>
    );
  }
  return user ? <AuthenticatedShell /> : <LoginPage />;
};

export function App() {
  return (
    <AuthProvider>
      <Root />
    </AuthProvider>
  );
}

export default App;
