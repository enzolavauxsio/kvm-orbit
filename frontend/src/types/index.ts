export type Role = "admin" | "operator" | "viewer";

export interface User {
  id: number;
  username: string;
  full_name: string;
  role: Role;
  is_active: boolean;
  created_at: string;
  using_default_password?: boolean;
}

export interface SecurityStatus {
  using_default_password: boolean;
  default_accounts_at_risk: { username: string; role: Role }[];
  jwt_default_secret: boolean;
}

export interface HostInfo {
  hostname: string;
  driver_mode: string;
  libvirt_uri: string;
  hypervisor_version: string;
  architecture: string;
  cpu_model: string;
  cpu_cores: number;
  memory_total_mb: number;
  memory_free_mb: number;
  uptime_seconds: number;
  connected: boolean;
  active_vms: number;
  total_vms: number;
}

export interface VMDisk {
  device: string;
  device_type?: string;
  source: string;
  format: string;
  bus: string;
}

export interface VMInterface {
  mac: string;
  network: string;
  model: string;
  ip_address: string | null;
}

export interface VMSummary {
  name: string;
  uuid: string;
  state: string;
  vcpus: number;
  memory_mb: number;
  autostart: boolean;
  cpu_percent: number;
  memory_percent: number;
  networks: string[];
}

export interface VMDetail extends VMSummary {
  os_type: string;
  architecture: string;
  description: string;
  disks: VMDisk[];
  interfaces: VMInterface[];
  vnc_port: number | null;
  spice_port?: number | null;
  xml: string;
}

export interface Snapshot {
  name: string;
  state: string;
  created_at: string;
  description: string;
  is_current: boolean;
}

export interface StorageVolume {
  name: string;
  path: string;
  format: string;
  capacity_gb: number;
  allocation_gb: number;
}

export interface StoragePool {
  name: string;
  state: string;
  autostart: boolean;
  path: string;
  capacity_gb: number;
  allocation_gb: number;
  available_gb: number;
  usage_percent: number;
  volumes: StorageVolume[];
}

export interface DHCPLease {
  mac: string;
  ip_address: string;
  hostname: string;
  expiry_time: string;
}

export interface VirtualNetwork {
  name: string;
  uuid: string;
  active: boolean;
  autostart: boolean;
  persistent: boolean;
  bridge: string;
  forward_mode: string;
  cidr: string;
  dhcp_start: string;
  dhcp_end: string;
  leases: DHCPLease[];
}

export interface MetricSample {
  timestamp: string;
  scope: string;
  target_name: string;
  state?: string;
  cpu_percent: number;
  memory_used_mb: number;
  memory_total_mb: number;
  memory_percent: number;
  disk_read_kbps: number;
  disk_write_kbps: number;
  net_rx_kbps: number;
  net_tx_kbps: number;
}

export interface AlertRule {
  id: number;
  name: string;
  scope: "host" | "vm" | "pool";
  metric: "cpu_percent" | "memory_percent" | "pool_percent";
  threshold: number;
  severity: "info" | "warning" | "critical";
  enabled: boolean;
}

export interface AlertEvent {
  id: number;
  rule_id: number;
  rule_name: string;
  target_name: string;
  severity: string;
  metric: string;
  value: number;
  threshold: number;
  message: string;
  acknowledged: boolean;
  acknowledged_by: string;
  created_at: string;
}

export interface AuditLogEntry {
  id: number;
  timestamp: string;
  username: string;
  role: string;
  action: string;
  target_type: string;
  target_id: string;
  status: string;
  details: string;
  client_ip: string;
}

export interface VMTemplate {
  id: number;
  name: string;
  display_name: string;
  os_family: string;
  description: string;
  base_image_url: string;
  base_image_volume: string;
  default_vcpus: number;
  default_memory_mb: number;
  default_disk_gb: number;
  default_username: string;
  default_packages: string;
  is_builtin: boolean;
  created_at: string;
}

export interface SnapshotSchedule {
  id: number;
  name: string;
  vm_name: string;
  interval_minutes: number;
  retention_count: number;
  prefix: string;
  enabled: boolean;
  last_run_at: string | null;
  next_run_at: string;
  last_status: string;
  last_message: string;
  created_by: string;
  created_at: string;
}

export interface WebhookEndpoint {
  id: number;
  name: string;
  provider: "discord" | "slack" | "generic";
  masked_url: string;
  min_severity: "info" | "warning" | "critical";
  enabled: boolean;
  last_status: string;
  last_error: string;
  last_sent_at: string | null;
  created_at: string;
}

export interface LiveVMTelemetry {
  cpu_percent: number;
  memory_percent: number;
  net_rx_kbps: number;
  net_tx_kbps: number;
  disk_read_kbps: number;
  disk_write_kbps: number;
}

export interface TopologyHost {
  hostname: string;
  driver_mode: string;
  hypervisor_version: string;
  cpu_cores: number;
  memory_total_mb: number;
  memory_free_mb: number;
  cpu_percent: number;
  memory_percent: number;
  connected: boolean;
  active_vms: number;
  total_vms: number;
}

export interface TopologyNetwork {
  name: string;
  uuid: string;
  active: boolean;
  autostart: boolean;
  bridge: string;
  forward_mode: string;
  cidr: string;
  dhcp_start: string;
  dhcp_end: string;
  leases: DHCPLease[];
  vm_count: number;
  synthetic: boolean;
}

export interface TopologyVMInterface {
  mac: string;
  network: string;
  model: string;
  ip_address: string | null;
}

export interface TopologyVM {
  name: string;
  uuid: string;
  state: string;
  vcpus: number;
  memory_mb: number;
  autostart: boolean;
  cpu_percent: number;
  memory_percent: number;
  net_rx_kbps: number;
  net_tx_kbps: number;
  disk_read_kbps: number;
  disk_write_kbps: number;
  vnc_port: number | null;
  spice_port: number | null;
  interfaces: TopologyVMInterface[];
}

export interface TopologyLink {
  id: string;
  source_type: "host" | "network";
  source_id: string;
  target_type: "network" | "vm";
  target_id: string;
  label: string;
  mac: string;
  ip_address: string | null;
  model: string;
  active: boolean;
  net_rx_kbps: number | null;
  net_tx_kbps: number | null;
}

export interface TopologyForward {
  id: string;
  network: string;
  ingress: string;
  protocol: string;
  host_port: number;
  target_ip: string;
  guest_port: number;
}

export interface NetworkTopology {
  host: TopologyHost;
  networks: TopologyNetwork[];
  vms: TopologyVM[];
  links: TopologyLink[];
  forwards: TopologyForward[];
}

export interface GuestFilesystem {
  name: string;
  mountpoint: string;
  fs_type: string;
  total_gb: number;
  used_gb: number;
  usage_percent: number;
}

export interface GuestInterface {
  name: string;
  mac: string;
  ip_addresses: string[];
}

export interface GuestAgentInfo {
  vm_name: string;
  vm_state: string;
  available: boolean;
  reason: string;
  hostname: string;
  os_name: string;
  os_pretty_name: string;
  kernel_release: string;
  kernel_version: string;
  uptime_seconds: number | null;
  memory_total_mb: number | null;
  memory_available_mb: number | null;
  memory_used_percent: number | null;
  filesystems: GuestFilesystem[];
  interfaces: GuestInterface[];
  users: string[];
}

export interface GuestExecResult {
  vm_name: string;
  pid: number;
  exited: boolean;
  exit_code: number | null;
  stdout: string;
  stderr: string;
  duration_ms: number;
}
