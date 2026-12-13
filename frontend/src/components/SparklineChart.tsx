import React from "react";

interface Props {
  title: string;
  values: number[];
  unit?: string;
  color?: string;
  maxVal?: number;
}

export const SparklineChart: React.FC<Props> = ({
  title,
  values,
  unit = "%",
  color = "var(--accent-cyan)",
  maxVal,
}) => {
  const width = 440;
  const height = 118;
  const padL = 34;
  const padR = 8;
  const padY = 10;
  const safeValues = values.length > 0 ? values : [0];
  const computedMax = maxVal ?? Math.max(10, ...safeValues) * 1.15;
  const latest = safeValues[safeValues.length - 1] ?? 0;
  const peak = Math.max(...safeValues);

  const plotW = width - padL - padR;
  const plotH = height - 2 * padY;

  const points = safeValues.map((v, idx) => {
    const x =
      safeValues.length === 1
        ? padL + plotW
        : padL + (idx / (safeValues.length - 1)) * plotW;
    const y = padY + plotH - (Math.min(computedMax, Math.max(0, v)) / computedMax) * plotH;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });

  const areaPoints = `${padL},${padY + plotH} ${points.join(" ")} ${padL + plotW},${padY + plotH}`;

  return (
    <div className="card">
      <div className="card-header" style={{ marginBottom: 8 }}>
        <div>
          <div className="stat-label">{title}</div>
          <div className="mono" style={{ fontSize: "0.72rem", color: "var(--text-muted)", marginTop: 2 }}>
            MAX {peak.toFixed(1)} {unit} · {safeValues.length} pts
          </div>
        </div>
        <span className="mono" style={{ fontSize: "1.15rem", fontWeight: 700, color }}>
          {latest.toFixed(1)} {unit}
        </span>
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} style={{ width: "100%", height: 118, display: "block" }}>
        {[0, 0.5, 1].map((frac, idx) => {
          const y = padY + plotH * (1 - frac);
          const label = Math.round(computedMax * frac);
          return (
            <g key={idx}>
              <line x1={padL} y1={y} x2={width - padR} y2={y} stroke="var(--border)" strokeDasharray={frac === 0 ? undefined : "3 3"} />
              <text x={padL - 5} y={y + 3} textAnchor="end" fill="var(--text-muted)" fontSize="9" fontFamily="monospace">
                {label}
              </text>
            </g>
          );
        })}
        <polygon points={areaPoints} fill={color} fillOpacity={0.12} />
        <polyline fill="none" stroke={color} strokeWidth={1.8} strokeLinejoin="round" points={points.join(" ")} />
      </svg>
    </div>
  );
};
