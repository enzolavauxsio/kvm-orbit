import React, { useEffect, useId, useRef, useState } from "react";
import { SpiceMainConn, sendCtrlAltDel } from "spice-client";
import { Maximize2, Monitor, MonitorOff, Send } from "lucide-react";
import { getStoredToken } from "../api/client";
import { StatusBadge } from "./StatusBadge";

interface Props {
  vmName: string;
  isRunning: boolean;
  spicePort: number | null;
}

export const SPICEConsole: React.FC<Props> = ({ vmName, isRunning, spicePort }) => {
  const rawId = useId();
  const screenId = `spice-screen-${rawId.replace(/[^a-zA-Z0-9_-]/g, "")}`;
  const wrapperRef = useRef<HTMLDivElement | null>(null);
  const connRef = useRef<SpiceMainConn | null>(null);
  const [status, setStatus] = useState<"disconnected" | "connecting" | "connected" | "error">("disconnected");
  const [errorMsg, setErrorMsg] = useState("");

  const disconnect = () => {
    if (connRef.current) {
      try {
        connRef.current.stop();
      } catch {
        // ignore cleanup error
      }
      connRef.current = null;
    }
    const el = document.getElementById(screenId);
    if (el) el.innerHTML = "";
    setStatus("disconnected");
  };

  const connect = () => {
    if (!isRunning || spicePort === null) return;
    disconnect();
    setErrorMsg("");
    setStatus("connecting");

    const token = getStoredToken() || "";
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${protocol}//${window.location.host}/ws/spice/${encodeURIComponent(vmName)}?token=${encodeURIComponent(token)}`;

    try {
      const sc = new SpiceMainConn({
        uri: wsUrl,
        screen_id: screenId,
        onsuccess: () => setStatus("connected"),
        onerror: (err: Error) => {
          setStatus("error");
          setErrorMsg(err?.message || "Erreur de connexion SPICE");
        },
      });
      sc.on("connection_status", (next) => {
        if (next === "connected" || next === "connecting" || next === "disconnected" || next === "error") {
          setStatus(next);
        }
      });
      connRef.current = sc;
    } catch (err: any) {
      setStatus("error");
      setErrorMsg(err?.message || "Impossible d'initialiser le client SPICE");
    }
  };

  useEffect(() => {
    if (!isRunning) {
      disconnect();
    }
    return () => disconnect();
  }, [vmName, isRunning]);

  const badgeValue =
    status === "connected" ? "running" : status === "connecting" ? "paused" : status === "error" ? "error" : "shutoff";

  return (
    <div ref={wrapperRef}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 10, marginBottom: 10 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <StatusBadge value={badgeValue} />
          {spicePort && (
            <span style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
              Tunnel SSH → 127.0.0.1:{spicePort} (SPICE/QXL)
            </span>
          )}
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          {status === "connected" && (
            <>
              <button className="btn btn-sm" onClick={() => connRef.current && sendCtrlAltDel(connRef.current)}>
                <Send size={13} /> Ctrl+Alt+Suppr
              </button>
              <button className="btn btn-sm" onClick={() => wrapperRef.current?.requestFullscreen?.()} title="Plein écran">
                <Maximize2 size={13} />
              </button>
            </>
          )}

          {status === "connected" || status === "connecting" ? (
            <button className="btn btn-sm btn-danger" onClick={disconnect}>
              <MonitorOff size={14} /> Déconnecter
            </button>
          ) : (
            <button className="btn btn-sm btn-primary" disabled={!isRunning || spicePort === null} onClick={connect}>
              <Monitor size={14} /> Connecter SPICE
            </button>
          )}
        </div>
      </div>

      {!isRunning && (
        <div className="alert-banner alert-info" style={{ marginBottom: 0 }}>
          Démarrez la VM pour activer la console graphique SPICE.
        </div>
      )}

      {isRunning && spicePort === null && (
        <div className="alert-banner alert-error" style={{ marginBottom: 0 }}>
          Cette VM n'expose pas de serveur SPICE dans son XML libvirt.
        </div>
      )}

      {errorMsg && <div className="alert-banner alert-error">{errorMsg}</div>}

      <div
        id={screenId}
        style={{
          marginTop: 10,
          width: "100%",
          minHeight: status === "connected" || status === "connecting" ? 520 : 220,
          background: "#020617",
          border: "1px solid var(--border)",
          borderRadius: 10,
          overflow: "auto",
          position: "relative",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          color: "var(--text-muted)",
          fontSize: "0.86rem",
        }}
      >
        {status === "disconnected" && isRunning && spicePort !== null && (
          <span>Cliquez sur « Connecter SPICE » pour afficher l'écran de la VM via SPICE HTML5.</span>
        )}
      </div>
    </div>
  );
};
