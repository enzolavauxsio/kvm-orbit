import React, { useMemo, useRef, useState } from "react";
import { LiveVMTelemetry, NetworkTopology, TopologyForward, TopologyNetwork, TopologyVM } from "../types";

export interface SelectedTopologyNode {
  type: "host" | "network" | "vm";
  id: string;
}

interface Props {
  topology: NetworkTopology;
  liveVmTelemetry: Record<string, LiveVMTelemetry>;
  liveHostTelemetry?: { cpu_percent?: number; memory_percent?: number };
  selectedNode: SelectedTopologyNode | null;
  onSelectNode: (node: SelectedTopologyNode | null) => void;
  onOpenVM: (name: string) => void;
  onlyRunning: boolean;
  searchQuery: string;
  animateTraffic: boolean;
  zoom: number;
  pan: { x: number; y: number };
  onZoomChange: (nextZoom: number) => void;
  onPanChange: (nextPan: { x: number; y: number }) => void;
  svgRef?: React.RefObject<SVGSVGElement>;
}

const MODE_LABELS: Record<string, string> = {
  nat: "NAT",
  isolated: "ISOLÉ",
  route: "ROUTÉ",
  bridge: "BRIDGE",
  direct: "MACVTAP",
};

function truncate(text: string, maxLen: number): string {
  return text.length > maxLen ? `${text.slice(0, maxLen - 1)}…` : text;
}

function cubicPath(x1: number, y1: number, x2: number, y2: number): string {
  const midY = (y1 + y2) / 2;
  return `M ${x1} ${y1} C ${x1} ${midY}, ${x2} ${midY}, ${x2} ${y2}`;
}

export const TopologyGraph: React.FC<Props> = ({
  topology,
  liveVmTelemetry,
  liveHostTelemetry,
  selectedNode,
  onSelectNode,
  onOpenVM,
  onlyRunning,
  searchQuery,
  animateTraffic,
  zoom,
  pan,
  onZoomChange,
  onPanChange,
  svgRef,
}) => {
  const dragState = useRef<{ active: boolean; startX: number; startY: number; origX: number; origY: number }>({
    active: false,
    startX: 0,
    startY: 0,
    origX: 0,
    origY: 0,
  });
  const [dragging, setDragging] = useState(false);

  const visibleVms = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return topology.vms.filter((vm) => {
      if (onlyRunning && vm.state !== "running") return false;
      if (!q) return true;
      if (vm.name.toLowerCase().includes(q)) return true;
      return vm.interfaces.some(
        (iface) =>
          iface.network.toLowerCase().includes(q) ||
          iface.mac.toLowerCase().includes(q) ||
          (iface.ip_address || "").toLowerCase().includes(q)
      );
    });
  }, [topology.vms, onlyRunning, searchQuery]);

  const visibleNetworks = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return topology.networks;
    const connectedNetNames = new Set<string>();
    visibleVms.forEach((vm) => vm.interfaces.forEach((i) => connectedNetNames.add(i.network)));
    return topology.networks.filter(
      (net) =>
        net.name.toLowerCase().includes(q) ||
        net.bridge.toLowerCase().includes(q) ||
        net.cidr.toLowerCase().includes(q) ||
        connectedNetNames.has(net.name)
    );
  }, [topology.networks, visibleVms, searchQuery]);

  const layout = useMemo(() => {
    const cols = Math.max(visibleNetworks.length, visibleVms.length, 2);
    const canvasWidth = Math.max(960, cols * 240 + 120);
    const canvasHeight = 610;

    const hostBox = {
      w: 330,
      h: 94,
      x: canvasWidth / 2 - 165,
      y: 34,
    };

    const netW = 224;
    const netH = 94;
    const netY = 216;
    const netPositions = new Map<string, { x: number; y: number; w: number; h: number; cx: number; net: TopologyNetwork }>();
    const netSpacing = canvasWidth / Math.max(visibleNetworks.length, 1);
    visibleNetworks.forEach((net, idx) => {
      const cx = netSpacing * (idx + 0.5);
      netPositions.set(net.name, { x: cx - netW / 2, y: netY, w: netW, h: netH, cx, net });
    });

    const vmW = 214;
    const vmH = 128;
    const vmY = 426;
    const vmPositions = new Map<string, { x: number; y: number; w: number; h: number; cx: number; vm: TopologyVM }>();
    const vmSpacing = canvasWidth / Math.max(visibleVms.length, 1);
    visibleVms.forEach((vm, idx) => {
      const cx = vmSpacing * (idx + 0.5);
      vmPositions.set(vm.name, { x: cx - vmW / 2, y: vmY, w: vmW, h: vmH, cx, vm });
    });

    return { canvasWidth, canvasHeight, hostBox, netPositions, vmPositions };
  }, [visibleNetworks, visibleVms]);

  const forwardsByIp = useMemo(() => {
    const map = new Map<string, TopologyForward[]>();
    topology.forwards.forEach((fwd) => {
      const list = map.get(fwd.target_ip) || [];
      list.push(fwd);
      map.set(fwd.target_ip, list);
    });
    return map;
  }, [topology.forwards]);

  const hostCpu = liveHostTelemetry?.cpu_percent ?? topology.host.cpu_percent;
  const hostMem = liveHostTelemetry?.memory_percent ?? topology.host.memory_percent;

  const handlePointerDown = (e: React.PointerEvent<SVGSVGElement>) => {
    if ((e.target as Element).closest(".topology-node")) return;
    dragState.current = {
      active: true,
      startX: e.clientX,
      startY: e.clientY,
      origX: pan.x,
      origY: pan.y,
    };
    setDragging(true);
  };

  const handlePointerMove = (e: React.PointerEvent<SVGSVGElement>) => {
    if (!dragState.current.active) return;
    const dx = e.clientX - dragState.current.startX;
    const dy = e.clientY - dragState.current.startY;
    onPanChange({ x: dragState.current.origX + dx, y: dragState.current.origY + dy });
  };

  const endDrag = () => {
    if (dragState.current.active) {
      dragState.current.active = false;
      setDragging(false);
    }
  };

  const handleWheel = (e: React.WheelEvent<SVGSVGElement>) => {
    e.preventDefault();
    const factor = e.deltaY < 0 ? 0.1 : -0.1;
    const next = Math.min(1.8, Math.max(0.55, Number((zoom + factor).toFixed(2))));
    onZoomChange(next);
  };

  const hostCenterX = layout.hostBox.x + layout.hostBox.w / 2;
  const hostBottomY = layout.hostBox.y + layout.hostBox.h;

  // Group NIC links per VM to offset multi-NIC attachment points cleanly
  const vmLinkIndices = useMemo(() => {
    const counts = new Map<string, number>();
    const totalByVm = new Map<string, number>();
    topology.links
      .filter((l) => l.source_type === "network")
      .forEach((l) => {
        totalByVm.set(l.target_id, (totalByVm.get(l.target_id) || 0) + 1);
      });
    return { counts, totalByVm };
  }, [topology.links]);

  const renderedVmLinkOffset = new Map<string, number>();

  return (
    <div className="topology-canvas-wrap">
      <svg
        ref={svgRef}
        className={`topology-svg ${dragging ? "dragging" : ""}`}
        viewBox={`0 0 ${layout.canvasWidth} ${layout.canvasHeight}`}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={endDrag}
        onPointerLeave={endDrag}
        onWheel={handleWheel}
        onClick={(e) => {
          if (!(e.target as Element).closest(".topology-node")) {
            onSelectNode(null);
          }
        }}
      >
        <defs>
          <linearGradient id="viceHostBar" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#ff9e44" />
            <stop offset="50%" stopColor="#ff2e93" />
            <stop offset="100%" stopColor="#00f0ff" />
          </linearGradient>
        </defs>

        <g transform={`translate(${pan.x}, ${pan.y}) scale(${zoom})`}>
          {/* Layer 1 -> 2 Links: Host to Networks */}
          {Array.from(layout.netPositions.values()).map((np) => {
            const path = cubicPath(hostCenterX, hostBottomY, np.cx, np.y);
            const active = np.net.active;
            return (
              <g key={`edge-host-${np.net.name}`}>
                <path
                  d={path}
                  fill="none"
                  stroke={active ? "var(--accent)" : "var(--border-strong)"}
                  strokeWidth={active ? 2.4 : 1.5}
                  strokeOpacity={active ? 0.78 : 0.45}
                  strokeDasharray={active ? undefined : "5 5"}
                  className={active && animateTraffic ? "topology-flow-active" : undefined}
                />
                <g transform={`translate(${(hostCenterX + np.cx) / 2}, ${(hostBottomY + np.y) / 2})`}>
                  <rect
                    x={-48}
                    y={-11}
                    width={96}
                    height={22}
                    rx={4}
                    fill="var(--bg-card)"
                    stroke={active ? "var(--border-strong)" : "var(--border)"}
                  />
                  <text
                    textAnchor="middle"
                    y={4}
                    fill="var(--text-secondary)"
                    fontSize={10}
                    fontFamily="var(--font-mono)"
                  >
                    {truncate(np.net.bridge || np.net.forward_mode, 13)}
                  </text>
                </g>
              </g>
            );
          })}

          {/* Layer 2 -> 3 Links: Networks to VMs */}
          {topology.links
            .filter((l) => l.source_type === "network")
            .map((link) => {
              const np = layout.netPositions.get(link.source_id);
              const vp = layout.vmPositions.get(link.target_id);
              if (!np || !vp) return null;

              const seen = renderedVmLinkOffset.get(vp.vm.name) || 0;
              renderedVmLinkOffset.set(vp.vm.name, seen + 1);
              const total = vmLinkIndices.totalByVm.get(vp.vm.name) || 1;
              const offsetX = total > 1 ? (seen - (total - 1) / 2) * 34 : 0;

              const x1 = np.cx;
              const y1 = np.y + np.h;
              const x2 = vp.cx + offsetX;
              const y2 = vp.y;

              const totalKbps = (link.net_rx_kbps ?? 0) + (link.net_tx_kbps ?? 0);
              const active = vp.vm.state === "running" && np.net.active;
              const strokeWidth = active ? (totalKbps > 5 ? 3.2 : 2.2) : 1.4;

              return (
                <g key={link.id}>
                  <path
                    d={cubicPath(x1, y1, x2, y2)}
                    fill="none"
                    stroke={active ? "var(--accent-cyan)" : "var(--border-strong)"}
                    strokeWidth={strokeWidth}
                    strokeOpacity={active ? 0.85 : 0.4}
                    strokeDasharray={active ? undefined : "4 5"}
                    className={active && animateTraffic ? "topology-flow-active" : undefined}
                  />
                  <g transform={`translate(${(x1 + x2) / 2}, ${(y1 + y2) / 2})`}>
                    <rect
                      x={-62}
                      y={-12}
                      width={124}
                      height={24}
                      rx={4}
                      fill="var(--bg-card)"
                      stroke={active ? "var(--accent-cyan)" : "var(--border)"}
                      strokeOpacity={active ? 0.65 : 0.7}
                    />
                    <text
                      textAnchor="middle"
                      y={3}
                      fill={active ? "var(--text-primary)" : "var(--text-muted)"}
                      fontSize={10}
                      fontFamily="var(--font-mono)"
                    >
                      {truncate(link.ip_address || link.mac || link.model, 17)}
                    </text>
                  </g>
                </g>
              );
            })}

          {/* Tier 1: Hypervisor Host Node */}
          <g
            data-testid="topology-host"
            aria-label={`Hôte ${topology.host.hostname}`}
            className="topology-node"
            transform={`translate(${layout.hostBox.x}, ${layout.hostBox.y})`}
            onClick={() => onSelectNode({ type: "host", id: topology.host.hostname })}
          >
            <rect
              width={layout.hostBox.w}
              height={layout.hostBox.h}
              rx={8}
              fill="var(--bg-card)"
              stroke={
                selectedNode?.type === "host"
                  ? "var(--accent)"
                  : "var(--border-strong)"
              }
              strokeWidth={selectedNode?.type === "host" ? 2.5 : 1.5}
            />
            <rect width={layout.hostBox.w} height={4} rx={2} fill="url(#viceHostBar)" />
            <circle cx={20} cy={28} r={5} fill={topology.host.connected ? "var(--success)" : "var(--danger)"} />
            <text x={32} y={32} fill="var(--text-primary)" fontSize={14} fontWeight={700} fontFamily="var(--font-sans)">
              {truncate(topology.host.hostname, 24)}
            </text>
            <rect x={layout.hostBox.w - 84} y={16} width={70} height={20} rx={4} fill="var(--accent-soft)" />
            <text
              x={layout.hostBox.w - 49}
              y={30}
              textAnchor="middle"
              fill="var(--accent)"
              fontSize={10}
              fontWeight={700}
              fontFamily="var(--font-mono)"
            >
              {topology.host.driver_mode.toUpperCase()}
            </text>
            <text x={18} y={56} fill="var(--text-secondary)" fontSize={11.5} fontFamily="var(--font-mono)">
              CPU {hostCpu.toFixed(1)}% · RAM {hostMem.toFixed(1)}% ({topology.host.cpu_cores} vCores)
            </text>
            <text x={18} y={76} fill="var(--text-muted)" fontSize={11} fontFamily="var(--font-sans)">
              VMs actives : {topology.host.active_vms}/{topology.host.total_vms}
              {topology.forwards.length > 0 ? ` · ${topology.forwards.length} NAT forward(s)` : ""}
            </text>
          </g>

          {/* Tier 2: Virtual Networks */}
          {Array.from(layout.netPositions.values()).map((np) => {
            const isSel = selectedNode?.type === "network" && selectedNode.id === np.net.name;
            return (
              <g
                key={np.net.name}
                data-testid={`topology-net-${np.net.name}`}
                aria-label={`Réseau ${np.net.name}`}
                className="topology-node"
                transform={`translate(${np.x}, ${np.y})`}
                onClick={() => onSelectNode({ type: "network", id: np.net.name })}
              >
                <rect
                  width={np.w}
                  height={np.h}
                  rx={8}
                  fill="var(--bg-card-alt)"
                  stroke={isSel ? "var(--accent)" : np.net.active ? "var(--border-strong)" : "var(--border)"}
                  strokeWidth={isSel ? 2.5 : 1.4}
                />
                <circle cx={16} cy={24} r={4.5} fill={np.net.active ? "var(--success)" : "var(--text-muted)"} />
                <text x={28} y={28} fill="var(--text-primary)" fontSize={13} fontWeight={700} fontFamily="var(--font-sans)">
                  {truncate(np.net.name, 14)}
                </text>
                <rect x={np.w - 72} y={13} width={60} height={19} rx={4} fill="rgba(0, 240, 255, 0.14)" />
                <text
                  x={np.w - 42}
                  y={26}
                  textAnchor="middle"
                  fill="var(--accent-cyan)"
                  fontSize={9.5}
                  fontWeight={700}
                  fontFamily="var(--font-mono)"
                >
                  {MODE_LABELS[np.net.forward_mode] || np.net.forward_mode.toUpperCase()}
                </text>
                <text x={14} y={52} fill="var(--text-secondary)" fontSize={11} fontFamily="var(--font-mono)">
                  {truncate(np.net.cidr || `bridge: ${np.net.bridge || "—"}`, 25)}
                </text>
                <text x={14} y={73} fill="var(--text-muted)" fontSize={10.5} fontFamily="var(--font-sans)">
                  {np.net.vm_count} VM · {np.net.leases.length} bail(x) DHCP
                </text>
              </g>
            );
          })}

          {/* Tier 3: Virtual Machines */}
          {Array.from(layout.vmPositions.values()).map((vp) => {
            const vm = vp.vm;
            const isSel = selectedNode?.type === "vm" && selectedNode.id === vm.name;
            const live = liveVmTelemetry[vm.name];
            const cpu = live ? live.cpu_percent : vm.cpu_percent;
            const rx = live ? live.net_rx_kbps : vm.net_rx_kbps;
            const tx = live ? live.net_tx_kbps : vm.net_tx_kbps;
            const primaryIp = vm.interfaces.find((i) => i.ip_address)?.ip_address;
            const forwards = primaryIp ? forwardsByIp.get(primaryIp) || [] : [];
            const running = vm.state === "running";
            const ledColor = running ? "var(--success)" : vm.state === "paused" ? "var(--warning)" : "var(--text-muted)";

            return (
              <g
                key={vm.name}
                data-testid={`topology-vm-${vm.name}`}
                aria-label={`VM ${vm.name}`}
                className="topology-node"
                transform={`translate(${vp.x}, ${vp.y})`}
                onClick={() => onSelectNode({ type: "vm", id: vm.name })}
                onDoubleClick={() => onOpenVM(vm.name)}
              >
                <rect
                  width={vp.w}
                  height={vp.h}
                  rx={8}
                  fill="var(--bg-card)"
                  stroke={isSel ? "var(--accent)" : running ? "var(--accent-cyan)" : "var(--border)"}
                  strokeWidth={isSel ? 2.6 : running ? 1.6 : 1.2}
                  strokeOpacity={isSel ? 1 : running ? 0.72 : 0.85}
                />
                <circle cx={16} cy={24} r={4.5} fill={ledColor} />
                <text x={28} y={28} fill="var(--text-primary)" fontSize={13} fontWeight={700} fontFamily="var(--font-sans)">
                  {truncate(vm.name, 16)}
                </text>
                {vm.interfaces.length > 1 && (
                  <>
                    <rect x={vp.w - 58} y={13} width={46} height={18} rx={4} fill="rgba(181, 101, 255, 0.18)" />
                    <text
                      x={vp.w - 35}
                      y={25}
                      textAnchor="middle"
                      fill="var(--purple)"
                      fontSize={9.5}
                      fontWeight={700}
                      fontFamily="var(--font-mono)"
                    >
                      {vm.interfaces.length} NIC
                    </text>
                  </>
                )}
                <text x={14} y={50} fill="var(--text-secondary)" fontSize={11} fontFamily="var(--font-mono)">
                  {vm.vcpus} vCPU · {(vm.memory_mb / 1024).toFixed(1)} Go · {vm.state}
                </text>
                <text x={14} y={70} fill={running ? "var(--accent-cyan)" : "var(--text-muted)"} fontSize={11} fontFamily="var(--font-mono)">
                  {running ? `CPU ${cpu.toFixed(1)}% · ${(rx + tx).toFixed(1)} Ko/s` : "Interface inactive"}
                </text>
                <text x={14} y={91} fill="var(--text-muted)" fontSize={10.5} fontFamily="var(--font-mono)">
                  {truncate(primaryIp || vm.interfaces[0]?.mac || "Sans NIC", 24)}
                </text>
                {forwards.length > 0 && (
                  <>
                    <rect x={12} y={100} width={vp.w - 24} height={19} rx={4} fill="rgba(255, 158, 68, 0.16)" />
                    <text
                      x={18}
                      y={113}
                      fill="var(--warning)"
                      fontSize={9.8}
                      fontWeight={600}
                      fontFamily="var(--font-mono)"
                    >
                      {truncate(
                        forwards.map((f) => `:${f.host_port}→${f.guest_port}`).join(" "),
                        26
                      )}
                    </text>
                  </>
                )}
              </g>
            );
          })}
        </g>
      </svg>
    </div>
  );
};
