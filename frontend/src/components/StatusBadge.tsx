import React from "react";

export const StatusBadge: React.FC<{ value: string }> = ({ value }) => {
  const norm = value.toLowerCase();
  let cls = "badge-neutral";
  let dotColor = "var(--text-muted)";
  if (["running", "active", "success", "true"].includes(norm)) {
    cls = "badge-success";
    dotColor = "var(--success)";
  } else if (["paused", "warning", "shutting_down"].includes(norm)) {
    cls = "badge-warning";
    dotColor = "var(--warning)";
  } else if (["crashed", "error", "denied", "critical"].includes(norm)) {
    cls = "badge-danger";
    dotColor = "var(--danger)";
  } else if (["info", "admin"].includes(norm)) {
    cls = "badge-info";
    dotColor = "var(--accent)";
  }

  return (
    <span className={`badge ${cls}`}>
      <span style={{ width: 6, height: 6, borderRadius: "50%", background: dotColor }} />
      {value}
    </span>
  );
};
