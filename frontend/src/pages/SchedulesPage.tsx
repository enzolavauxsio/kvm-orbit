import React from "react";
import { SnapshotSchedulesPanel } from "../components/SnapshotSchedulesPanel";
import { VMSummary } from "../types";

interface Props {
  vms: VMSummary[];
  onRefresh: () => Promise<void>;
}

export const SchedulesPage: React.FC<Props> = ({ vms, onRefresh }) => {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <SnapshotSchedulesPanel vms={vms} onExecuted={onRefresh} />
    </div>
  );
};
