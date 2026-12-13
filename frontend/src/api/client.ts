const API_BASE = "/api/v1";

export function getStoredToken(): string | null {
  return localStorage.getItem("kvm_orbit_token");
}

export function setStoredToken(token: string | null): void {
  if (token) {
    localStorage.setItem("kvm_orbit_token", token);
  } else {
    localStorage.removeItem("kvm_orbit_token");
  }
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string> | undefined),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (res.status === 204) {
    return undefined as T;
  }

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new ApiError(res.status, data.detail || `Erreur HTTP ${res.status}`);
  }
  return data as T;
}

export const api = {
  login: (username: string, password: string) =>
    request<{ access_token: string; user: any }>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
  me: () => request<any>("/auth/me"),
  changePassword: (current_password: string, new_password: string) =>
    request<{ message: string; using_default_password: boolean }>("/auth/change-password", {
      method: "POST",
      body: JSON.stringify({ current_password, new_password }),
    }),
  getSecurityStatus: () => request<any>("/auth/security-status"),
  listUsers: () => request<any[]>("/auth/users"),
  createUser: (payload: any) =>
    request<any>("/auth/users", { method: "POST", body: JSON.stringify(payload) }),
  updateUserRole: (id: number, payload: { role: string; is_active: boolean }) =>
    request<any>(`/auth/users/${id}`, { method: "PATCH", body: JSON.stringify(payload) }),

  getHostInfo: () => request<any>("/host/info"),

  listVMs: () => request<any[]>("/vms"),
  getVM: (name: string) => request<any>(`/vms/${encodeURIComponent(name)}`),
  createVM: (payload: any) =>
    request<any>("/vms", { method: "POST", body: JSON.stringify(payload) }),
  provisionVM: (payload: any) =>
    request<any>("/vms/provision", { method: "POST", body: JSON.stringify(payload) }),
  listTemplates: () => request<any[]>("/templates"),
  createTemplate: (payload: any) =>
    request<any>("/templates", { method: "POST", body: JSON.stringify(payload) }),
  deleteTemplate: (templateName: string) =>
    request<void>(`/templates/${encodeURIComponent(templateName)}`, { method: "DELETE" }),
  prepareTemplate: (templateName: string, poolName = "default") =>
    request<any>(`/templates/${encodeURIComponent(templateName)}/prepare?pool_name=${encodeURIComponent(poolName)}`, {
      method: "POST",
    }),
  updateVMResources: (vmName: string, payload: { vcpus?: number; memory_mb?: number; autostart?: boolean }) =>
    request<any>(`/vms/${encodeURIComponent(vmName)}/resources`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  attachDisk: (
    vmName: string,
    payload: { pool_name: string; vol_name?: string; capacity_gb?: number; bus?: string }
  ) =>
    request<any>(`/vms/${encodeURIComponent(vmName)}/disks`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  detachDisk: (vmName: string, device: string) =>
    request<any>(`/vms/${encodeURIComponent(vmName)}/disks/${encodeURIComponent(device)}`, {
      method: "DELETE",
    }),
  setCDROM: (vmName: string, iso_path: string) =>
    request<any>(`/vms/${encodeURIComponent(vmName)}/cdrom`, {
      method: "POST",
      body: JSON.stringify({ iso_path }),
    }),
  attachInterface: (vmName: string, payload: { network_name: string; model?: string }) =>
    request<any>(`/vms/${encodeURIComponent(vmName)}/interfaces`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  detachInterface: (vmName: string, mac: string) =>
    request<any>(`/vms/${encodeURIComponent(vmName)}/interfaces/${encodeURIComponent(mac)}`, {
      method: "DELETE",
    }),
  cloneVM: (vmName: string, payload: { new_name: string; description?: string; linked_clone?: boolean }) =>
    request<any>(`/vms/${encodeURIComponent(vmName)}/clone`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  startVM: (name: string) => request<any>(`/vms/${encodeURIComponent(name)}/start`, { method: "POST" }),
  shutdownVM: (name: string) => request<any>(`/vms/${encodeURIComponent(name)}/shutdown`, { method: "POST" }),
  rebootVM: (name: string) => request<any>(`/vms/${encodeURIComponent(name)}/reboot`, { method: "POST" }),
  suspendVM: (name: string) => request<any>(`/vms/${encodeURIComponent(name)}/suspend`, { method: "POST" }),
  resumeVM: (name: string) => request<any>(`/vms/${encodeURIComponent(name)}/resume`, { method: "POST" }),
  forceOffVM: (name: string, confirm_name: string) =>
    request<any>(`/vms/${encodeURIComponent(name)}/destroy`, {
      method: "POST",
      body: JSON.stringify({ confirm_name }),
    }),
  deleteVM: (name: string, confirm_name: string, delete_storage: boolean) =>
    request<void>(`/vms/${encodeURIComponent(name)}/delete`, {
      method: "POST",
      body: JSON.stringify({ confirm_name, delete_storage }),
    }),

  listSnapshots: (vmName: string) => request<any[]>(`/vms/${encodeURIComponent(vmName)}/snapshots`),
  createSnapshot: (vmName: string, payload: { name: string; description: string; quiesce?: boolean }) =>
    request<any>(`/vms/${encodeURIComponent(vmName)}/snapshots`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getGuestAgentInfo: (vmName: string) =>
    request<any>(`/vms/${encodeURIComponent(vmName)}/guest-agent`),
  execGuestCommand: (vmName: string, command: string, timeout_seconds = 15) =>
    request<any>(`/vms/${encodeURIComponent(vmName)}/guest-agent/exec`, {
      method: "POST",
      body: JSON.stringify({ command, timeout_seconds }),
    }),
  revertSnapshot: (vmName: string, snapName: string, confirm_name: string) =>
    request<any>(`/vms/${encodeURIComponent(vmName)}/snapshots/${encodeURIComponent(snapName)}/revert`, {
      method: "POST",
      body: JSON.stringify({ confirm_name }),
    }),
  deleteSnapshot: (vmName: string, snapName: string) =>
    request<void>(`/vms/${encodeURIComponent(vmName)}/snapshots/${encodeURIComponent(snapName)}`, {
      method: "DELETE",
    }),

  listPools: () => request<any[]>("/storage/pools"),
  createVolume: (poolName: string, payload: { name: string; capacity_gb: number; format: string }) =>
    request<any>(`/storage/pools/${encodeURIComponent(poolName)}/volumes`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deleteVolume: (poolName: string, volName: string, confirm_name: string) =>
    request<void>(`/storage/pools/${encodeURIComponent(poolName)}/volumes/${encodeURIComponent(volName)}/delete`, {
      method: "POST",
      body: JSON.stringify({ confirm_name }),
    }),

  listNetworks: () => request<any[]>("/networks"),
  getNetworkTopology: () => request<any>("/networks/topology"),
  createNetwork: (payload: any) =>
    request<any>("/networks", { method: "POST", body: JSON.stringify(payload) }),
  startNetwork: (name: string) => request<any>(`/networks/${encodeURIComponent(name)}/start`, { method: "POST" }),
  stopNetwork: (name: string) => request<any>(`/networks/${encodeURIComponent(name)}/stop`, { method: "POST" }),
  deleteNetwork: (name: string, confirm_name: string) =>
    request<void>(`/networks/${encodeURIComponent(name)}/delete`, {
      method: "POST",
      body: JSON.stringify({ confirm_name }),
    }),

  getLatestTelemetry: () => request<any>("/monitoring/latest"),
  getMetricHistory: (scope: string, targetName?: string, limit = 60) => {
    const params = new URLSearchParams({ scope, limit: String(limit) });
    if (targetName) params.set("target_name", targetName);
    return request<any[]>(`/monitoring/history?${params.toString()}`);
  },
  collectNow: () => request<any>("/monitoring/collect-now", { method: "POST" }),
  listAlertRules: () => request<any[]>("/alerts/rules"),
  createAlertRule: (payload: any) =>
    request<any>("/alerts/rules", { method: "POST", body: JSON.stringify(payload) }),
  deleteAlertRule: (id: number) => request<void>(`/alerts/rules/${id}`, { method: "DELETE" }),
  listAlertEvents: (unacknowledgedOnly = false) =>
    request<any[]>(`/alerts/events?unacknowledged_only=${unacknowledgedOnly}`),
  acknowledgeAlert: (id: number) =>
    request<any>(`/alerts/events/${id}/acknowledge`, { method: "POST" }),
  listWebhooks: () => request<any[]>("/alerts/webhooks"),
  createWebhook: (payload: {
    name: string;
    provider: "discord" | "slack" | "generic";
    url: string;
    min_severity: "info" | "warning" | "critical";
    enabled: boolean;
  }) => request<any>("/alerts/webhooks", { method: "POST", body: JSON.stringify(payload) }),
  updateWebhook: (
    id: number,
    payload: { provider?: string; url?: string; min_severity?: string; enabled?: boolean }
  ) => request<any>(`/alerts/webhooks/${id}`, { method: "PATCH", body: JSON.stringify(payload) }),
  testWebhook: (id: number) => request<any>(`/alerts/webhooks/${id}/test`, { method: "POST" }),
  deleteWebhook: (id: number) => request<void>(`/alerts/webhooks/${id}`, { method: "DELETE" }),

  listAuditLogs: (params: Record<string, string> = {}) => {
    const qs = new URLSearchParams(params).toString();
    return request<any[]>(`/audit/logs${qs ? `?${qs}` : ""}`);
  },
  downloadAuditExport: async (format: "csv" | "json", params: Record<string, string> = {}) => {
    const qs = new URLSearchParams({ ...params, format }).toString();
    const token = getStoredToken();
    const res = await fetch(`${API_BASE}/audit/export?${qs}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new ApiError(res.status, data.detail || `Erreur export HTTP ${res.status}`);
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `kvm-orbit-audit.${format}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
  listSavedConfigs: () => request<any[]>("/audit/configs"),

  listSnapshotSchedules: (vmName?: string) => {
    const qs = vmName ? `?vm_name=${encodeURIComponent(vmName)}` : "";
    return request<any[]>(`/schedules/snapshots${qs}`);
  },
  createSnapshotSchedule: (payload: {
    name: string;
    vm_name: string;
    interval_minutes: number;
    retention_count: number;
    prefix: string;
    enabled: boolean;
  }) =>
    request<any>("/schedules/snapshots", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateSnapshotSchedule: (
    id: number,
    payload: { enabled?: boolean; interval_minutes?: number; retention_count?: number }
  ) =>
    request<any>(`/schedules/snapshots/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  runSnapshotScheduleNow: (id: number) =>
    request<any>(`/schedules/snapshots/${id}/run`, { method: "POST" }),
  deleteSnapshotSchedule: (id: number) =>
    request<void>(`/schedules/snapshots/${id}`, { method: "DELETE" }),
};
