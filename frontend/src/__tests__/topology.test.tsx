import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { TopologyPage } from "../pages/TopologyPage";
import { NetworkTopology } from "../types";

const MOCK_TOPOLOGY: NetworkTopology = {
  host: {
    hostname: "tp-Virtual-Machine",
    driver_mode: "libvirt",
    hypervisor_version: "libvirt 8.0 / QEMU 6.2",
    cpu_cores: 4,
    memory_total_mb: 8192,
    memory_free_mb: 4096,
    cpu_percent: 12.5,
    memory_percent: 45.0,
    connected: true,
    active_vms: 1,
    total_vms: 2,
  },
  networks: [
    {
      name: "default",
      uuid: "net-uuid-1",
      active: true,
      autostart: true,
      bridge: "virbr0",
      forward_mode: "nat",
      cidr: "192.168.122.1/24",
      dhcp_start: "192.168.122.2",
      dhcp_end: "192.168.122.254",
      leases: [{ mac: "52:54:00:b5:dd:36", ip_address: "192.168.122.42", hostname: "deb13", expiry_time: "" }],
      vm_count: 2,
      synthetic: false,
    },
  ],
  vms: [
    {
      name: "deb13",
      uuid: "vm-uuid-1",
      state: "running",
      vcpus: 2,
      memory_mb: 1024,
      autostart: true,
      cpu_percent: 8.4,
      memory_percent: 51.2,
      net_rx_kbps: 14.2,
      net_tx_kbps: 3.1,
      disk_read_kbps: 0,
      disk_write_kbps: 0,
      vnc_port: 5900,
      spice_port: 5901,
      interfaces: [
        {
          mac: "52:54:00:b5:dd:36",
          network: "default",
          model: "virtio",
          ip_address: "192.168.122.42",
        },
      ],
    },
    {
      name: "alpine",
      uuid: "vm-uuid-2",
      state: "shutoff",
      vcpus: 1,
      memory_mb: 512,
      autostart: false,
      cpu_percent: 0,
      memory_percent: 0,
      net_rx_kbps: 0,
      net_tx_kbps: 0,
      disk_read_kbps: 0,
      disk_write_kbps: 0,
      vnc_port: null,
      spice_port: null,
      interfaces: [
        {
          mac: "52:54:00:11:22:33",
          network: "default",
          model: "virtio",
          ip_address: null,
        },
      ],
    },
  ],
  links: [
    {
      id: "host->default",
      source_type: "host",
      source_id: "tp-Virtual-Machine",
      target_type: "network",
      target_id: "default",
      label: "virbr0",
      mac: "",
      ip_address: null,
      model: "nat",
      active: true,
      net_rx_kbps: 0,
      net_tx_kbps: 0,
    },
    {
      id: "default->deb13:52:54:00:b5:dd:36",
      source_type: "network",
      source_id: "default",
      target_type: "vm",
      target_id: "deb13",
      label: "192.168.122.42",
      mac: "52:54:00:b5:dd:36",
      ip_address: "192.168.122.42",
      model: "virtio",
      active: true,
      net_rx_kbps: 14.2,
      net_tx_kbps: 3.1,
    },
    {
      id: "default->alpine:52:54:00:11:22:33",
      source_type: "network",
      source_id: "default",
      target_type: "vm",
      target_id: "alpine",
      label: "52:54:00:11:22:33",
      mac: "52:54:00:11:22:33",
      ip_address: null,
      model: "virtio",
      active: false,
      net_rx_kbps: 0,
      net_tx_kbps: 0,
    },
  ],
  forwards: [
    {
      id: "fwd-1",
      network: "default",
      ingress: "eth0",
      protocol: "tcp",
      host_port: 8088,
      target_ip: "192.168.122.42",
      guest_port: 80,
    },
  ],
};

vi.mock("../context/AuthContext", () => ({
  useAuth: () => ({
    user: { id: 1, username: "admin", full_name: "Admin", role: "admin", is_active: true, created_at: "" },
    loading: false,
    login: vi.fn(),
    logout: vi.fn(),
    refreshMe: vi.fn(),
    hasRole: () => true,
  }),
}));

vi.mock("../api/client", () => ({
  api: {
    getNetworkTopology: vi.fn(async () => MOCK_TOPOLOGY),
    startVM: vi.fn(async () => ({})),
    shutdownVM: vi.fn(async () => ({})),
  },
}));

afterEach(() => {
  cleanup();
});

describe("TopologyPage", () => {
  it("renders host, network, and VM nodes, updates inspector on click, and filters running VMs", async () => {
    const onOpenVM = vi.fn();
    const onOpenNetworks = vi.fn();
    const onRefreshParent = vi.fn().mockResolvedValue(undefined);

    render(
      <TopologyPage
        liveVmTelemetry={{}}
        onOpenVM={onOpenVM}
        onOpenNetworks={onOpenNetworks}
        onRefreshParent={onRefreshParent}
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId("topology-host")).toBeInTheDocument();
    });

    expect(screen.getByTestId("topology-net-default")).toBeInTheDocument();
    expect(screen.getByTestId("topology-vm-deb13")).toBeInTheDocument();
    expect(screen.getByTestId("topology-vm-alpine")).toBeInTheDocument();

    // Select VM deb13 and verify inspector displays IP, MAC, and opens VM detail on button click
    fireEvent.click(screen.getByTestId("topology-vm-deb13"));
    const inspector = screen.getByTestId("topology-inspector");
    expect(inspector).toHaveTextContent("192.168.122.42");
    expect(inspector).toHaveTextContent("52:54:00:b5:dd:36");
    expect(inspector).toHaveTextContent("8088");

    fireEvent.click(screen.getByRole("button", { name: /Ouvrir la fiche VM/i }));
    expect(onOpenVM).toHaveBeenCalledWith("deb13");

    // Toggle "En cours uniquement" hides shutoff VM alpine
    const runningToggle = screen.getByLabelText("En cours uniquement");
    fireEvent.click(runningToggle);
    expect(screen.queryByTestId("topology-vm-alpine")).not.toBeInTheDocument();
    expect(screen.getByTestId("topology-vm-deb13")).toBeInTheDocument();
  });
});
