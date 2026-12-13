import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { GuestAgentPanel } from "../components/GuestAgentPanel";
import { api } from "../api/client";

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
    getGuestAgentInfo: vi.fn(),
    execGuestCommand: vi.fn(),
  },
}));

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("GuestAgentPanel", () => {
  it("displays OS, memory, filesystems, and runs guest-exec diagnostic command when connected", async () => {
    vi.mocked(api.getGuestAgentInfo).mockResolvedValueOnce({
      vm_name: "deb13",
      vm_state: "running",
      available: true,
      reason: "",
      hostname: "deb13",
      os_name: "debian",
      os_pretty_name: "Debian GNU/Linux 12 (bookworm)",
      kernel_release: "6.1.0-28-amd64",
      kernel_version: "#1 SMP",
      uptime_seconds: 3725,
      memory_total_mb: 1000,
      memory_available_mb: 580,
      memory_used_percent: 42.0,
      filesystems: [
        { name: "/dev/vda1", mountpoint: "/", fs_type: "ext4", total_gb: 20.0, used_gb: 3.4, usage_percent: 17.0 },
      ],
      interfaces: [{ name: "eth0", mac: "52:54:00:b5:dd:36", ip_addresses: ["192.168.122.246/24"] }],
      users: ["debian"],
    });

    vi.mocked(api.execGuestCommand).mockResolvedValueOnce({
      vm_name: "deb13",
      pid: 901,
      exited: true,
      exit_code: 0,
      stdout: "Linux deb13 6.1.0-28-amd64\n",
      stderr: "",
      duration_ms: 24,
    });

    render(<GuestAgentPanel vmName="deb13" vmState="running" />);

    await waitFor(() => {
      expect(screen.getByText("Debian GNU/Linux 12 (bookworm)")).toBeInTheDocument();
    });

    expect(screen.getByText("42.0% utilisés")).toBeInTheDocument();
    expect(screen.getByText("/dev/vda1", { exact: false })).toBeInTheDocument();
    expect(screen.getByText("192.168.122.246/24")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Exécuter/i }));

    await waitFor(() => {
      expect(api.execGuestCommand).toHaveBeenCalledWith("deb13", "uname -a", 15);
    });
    expect(screen.getByText(/Linux deb13 6\.1\.0-28-amd64/)).toBeInTheDocument();
    expect(screen.getByText(/exit 0 · pid 901/)).toBeInTheDocument();
  });

  it("displays setup instructions when agent is unavailable", async () => {
    vi.mocked(api.getGuestAgentInfo).mockResolvedValueOnce({
      vm_name: "deb13",
      vm_state: "running",
      available: false,
      reason: "Le QEMU Guest Agent ne répond pas dans l'invité.",
      hostname: "",
      os_name: "",
      os_pretty_name: "",
      kernel_release: "",
      kernel_version: "",
      uptime_seconds: null,
      memory_total_mb: null,
      memory_available_mb: null,
      memory_used_percent: null,
      filesystems: [],
      interfaces: [],
      users: [],
    });

    render(<GuestAgentPanel vmName="deb13" vmState="running" />);

    await waitFor(() => {
      expect(screen.getByText(/Le QEMU Guest Agent ne répond pas/)).toBeInTheDocument();
    });
    expect(screen.getByText(/apt install -y qemu-guest-agent/)).toBeInTheDocument();
  });
});
