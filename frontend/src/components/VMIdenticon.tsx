import React from "react";

// Oxide-inspired deterministic geometric identicon generated from resource name
export const VMIdenticon: React.FC<{ name: string; active?: boolean }> = ({ name, active = false }) => {
  let hash = 2166136261;
  for (let i = 0; i < name.length; i++) {
    hash ^= name.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  const color = active ? "var(--accent-cyan)" : "var(--text-muted)";
  const cells: boolean[] = [];
  for (let r = 0; r < 3; r++) {
    const b0 = Boolean((hash >> (r * 3)) & 1);
    const b1 = Boolean((hash >> (r * 3 + 1)) & 1);
    cells.push(b0, b1, b0);
  }

  return (
    <svg
      width={20}
      height={20}
      viewBox="0 0 18 18"
      style={{
        borderRadius: 4,
        background: "var(--bg-card-alt)",
        border: "1px solid var(--border)",
        flexShrink: 0,
      }}
      aria-hidden="true"
    >
      {cells.map((on, idx) => {
        if (!on) return null;
        const x = 3 + (idx % 3) * 4;
        const y = 3 + Math.floor(idx / 3) * 4;
        return <rect key={idx} x={x} y={y} width={3.2} height={3.2} rx={0.6} fill={color} />;
      })}
    </svg>
  );
};
