import React, { useEffect, useRef, useState } from "react";
import RFB from "@novnc/novnc";
import { Keyboard, Maximize2, Monitor, MonitorOff, Send } from "lucide-react";
import { getStoredToken } from "../api/client";
import { StatusBadge } from "./StatusBadge";

interface Props {
  vmName: string;
  isRunning: boolean;
  vncPort: number | null;
}

type KeymapMode = "azerty_to_us" | "direct";

interface USKeyMapping {
  code: string;
  shift?: boolean;
  keysym: number;
}

// Maps typed characters (e.g. from a French AZERTY host keyboard) to US QWERTY scancodes
// so typing works accurately even on fresh Linux ISOs/TTYs/BIOS running in US layout.
const CHAR_TO_US_KEY: Record<string, USKeyMapping> = (() => {
  const map: Record<string, USKeyMapping> = {};
  for (let i = 0; i < 26; i++) {
    const lower = String.fromCharCode(97 + i);
    const upper = String.fromCharCode(65 + i);
    const code = `Key${upper}`;
    map[lower] = { code, shift: false, keysym: lower.charCodeAt(0) };
    map[upper] = { code, shift: true, keysym: upper.charCodeAt(0) };
  }
  const digits = [
    ["0", ")"],
    ["1", "!"],
    ["2", "@"],
    ["3", "#"],
    ["4", "$"],
    ["5", "%"],
    ["6", "^"],
    ["7", "&"],
    ["8", "*"],
    ["9", "("],
  ];
  for (const [d, s] of digits) {
    map[d] = { code: `Digit${d}`, shift: false, keysym: d.charCodeAt(0) };
    map[s] = { code: `Digit${d}`, shift: true, keysym: s.charCodeAt(0) };
  }
  const punct: [string, string, boolean][] = [
    [" ", "Space", false],
    ["-", "Minus", false],
    ["_", "Minus", true],
    ["=", "Equal", false],
    ["+", "Equal", true],
    ["[", "BracketLeft", false],
    ["{", "BracketLeft", true],
    ["]", "BracketRight", false],
    ["}", "BracketRight", true],
    ["\\", "Backslash", false],
    ["|", "Backslash", true],
    [";", "Semicolon", false],
    [":", "Semicolon", true],
    ["'", "Quote", false],
    ['"', "Quote", true],
    ["`", "Backquote", false],
    ["~", "Backquote", true],
    [",", "Comma", false],
    ["<", "Comma", true],
    [".", "Period", false],
    [">", "Period", true],
    ["/", "Slash", false],
    ["?", "Slash", true],
  ];
  for (const [ch, code, shift] of punct) {
    map[ch] = { code, shift, keysym: ch.charCodeAt(0) };
  }
  return map;
})();

function sendCharAsUSKey(rfb: RFB, ch: string) {
  const mapping = CHAR_TO_US_KEY[ch];
  if (!mapping) return false;
  if (mapping.shift) {
    rfb.sendKey(0xffe1, "ShiftLeft", true);
  }
  rfb.sendKey(mapping.keysym, mapping.code, true);
  rfb.sendKey(mapping.keysym, mapping.code, false);
  if (mapping.shift) {
    rfb.sendKey(0xffe1, "ShiftLeft", false);
  }
  return true;
}

export const VNCConsole: React.FC<Props> = ({ vmName, isRunning, vncPort }) => {
  const screenRef = useRef<HTMLDivElement | null>(null);
  const wrapperRef = useRef<HTMLDivElement | null>(null);
  const rfbRef = useRef<RFB | null>(null);
  const [status, setStatus] = useState<"disconnected" | "connecting" | "connected" | "error">("disconnected");
  const [viewOnly, setViewOnly] = useState(false);
  const [keymapMode, setKeymapMode] = useState<KeymapMode>("azerty_to_us");
  const [textToType, setTextToType] = useState("");
  const [errorMsg, setErrorMsg] = useState("");

  const disconnect = () => {
    if (rfbRef.current) {
      try {
        rfbRef.current.disconnect();
      } catch {
        // ignore cleanup error
      }
      rfbRef.current = null;
    }
    setStatus("disconnected");
  };

  const connect = () => {
    if (!screenRef.current || !isRunning) return;
    disconnect();
    setErrorMsg("");
    setStatus("connecting");

    const token = getStoredToken() || "";
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${protocol}//${window.location.host}/ws/vnc/${encodeURIComponent(vmName)}?token=${encodeURIComponent(token)}`;

    try {
      const rfb = new RFB(screenRef.current, wsUrl, { wsProtocols: ["binary"] });
      rfb.scaleViewport = true;
      rfb.resizeSession = false;
      rfb.viewOnly = viewOnly;
      rfb.focusOnClick = true;

      rfb.addEventListener("connect", () => setStatus("connected"));
      rfb.addEventListener("disconnect", (e: CustomEvent<any>) => {
        rfbRef.current = null;
        if (e.detail && e.detail.clean === false) {
          setStatus("error");
          setErrorMsg("Connexion VNC interrompue.");
        } else {
          setStatus("disconnected");
        }
      });

      rfbRef.current = rfb;
    } catch (err: any) {
      setStatus("error");
      setErrorMsg(err?.message || "Impossible d'initialiser le client noVNC");
    }
  };

  useEffect(() => {
    if (rfbRef.current) {
      rfbRef.current.viewOnly = viewOnly;
    }
  }, [viewOnly]);

  // Intercept host AZERTY characters in capture phase when targeting a US QWERTY guest
  useEffect(() => {
    const container = screenRef.current;
    if (!container || status !== "connected" || keymapMode !== "azerty_to_us" || viewOnly) {
      return;
    }

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.metaKey) return;
      const isAltGr = e.getModifierState("AltGraph") || (e.ctrlKey && e.altKey);
      if (e.ctrlKey && !isAltGr) return;

      // Ignore standalone Shift/AltGr presses when translating characters
      if (["Shift", "Control", "Alt", "AltGraph"].includes(e.key)) {
        if (e.key === "AltGraph" || e.code === "AltRight") {
          e.preventDefault();
          e.stopPropagation();
        }
        return;
      }

      if (e.key.length === 1 && CHAR_TO_US_KEY[e.key] && rfbRef.current) {
        e.preventDefault();
        e.stopPropagation();
        sendCharAsUSKey(rfbRef.current, e.key);
      }
    };

    const onKeyUp = (e: KeyboardEvent) => {
      if (e.key === "AltGraph" || e.code === "AltRight") {
        e.preventDefault();
        e.stopPropagation();
        return;
      }
      if (e.key.length === 1 && CHAR_TO_US_KEY[e.key] && !(e.ctrlKey && !e.altKey)) {
        e.preventDefault();
        e.stopPropagation();
      }
    };

    container.addEventListener("keydown", onKeyDown, { capture: true });
    container.addEventListener("keyup", onKeyUp, { capture: true });
    return () => {
      container.removeEventListener("keydown", onKeyDown, { capture: true });
      container.removeEventListener("keyup", onKeyUp, { capture: true });
    };
  }, [status, keymapMode, viewOnly]);

  useEffect(() => {
    if (!isRunning) {
      disconnect();
    }
    return () => disconnect();
  }, [vmName, isRunning]);

  const handleSendText = (e: React.FormEvent) => {
    e.preventDefault();
    if (!rfbRef.current || !textToType) return;
    for (const ch of textToType) {
      sendCharAsUSKey(rfbRef.current, ch);
    }
    setTextToType("");
    rfbRef.current.focus();
  };

  const badgeValue =
    status === "connected" ? "running" : status === "connecting" ? "paused" : status === "error" ? "error" : "shutoff";

  return (
    <div ref={wrapperRef}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 10, marginBottom: 10 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <StatusBadge value={badgeValue} />
          {vncPort && (
            <span style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
              Tunnel SSH → 127.0.0.1:{vncPort}
            </span>
          )}
          <div style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <Keyboard size={14} color="#94a3b8" />
            <select
              className="select"
              style={{ width: "auto", padding: "4px 8px", fontSize: "0.78rem" }}
              value={keymapMode}
              onChange={(e) => setKeymapMode(e.target.value as KeymapMode)}
              title="Choisissez 'AZERTY -> Guest US' pour les ISO/TTY par défaut, ou 'Direct' si l'OS invité est déjà configuré en français."
            >
              <option value="azerty_to_us">Clavier : AZERTY FR → Guest US (ISO/TTY)</option>
              <option value="direct">Clavier : Direct / Guest déjà en FR</option>
            </select>
          </div>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <label style={{ display: "flex", alignItems: "center", gap: 5, fontSize: "0.8rem", color: "var(--text-secondary)", cursor: "pointer" }}>
            <input type="checkbox" checked={viewOnly} onChange={(e) => setViewOnly(e.target.checked)} />
            Lecture seule
          </label>

          {status === "connected" && (
            <>
              <button className="btn btn-sm" onClick={() => rfbRef.current?.sendCtrlAltDel()}>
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
            <button className="btn btn-sm btn-primary" disabled={!isRunning || vncPort === null} onClick={connect}>
              <Monitor size={14} /> Connecter noVNC
            </button>
          )}
        </div>
      </div>

      {status === "connected" && !viewOnly && (
        <form onSubmit={handleSendText} style={{ display: "flex", gap: 8, marginBottom: 10 }}>
          <input
            className="input"
            style={{ padding: "6px 10px", fontSize: "0.82rem" }}
            placeholder="Coller / envoyer une commande ou un mot de passe dans la VM (ex: setup-keymap fr fr-azerty)..."
            value={textToType}
            onChange={(e) => setTextToType(e.target.value)}
          />
          <button type="submit" className="btn btn-sm">
            Envoyer
          </button>
        </form>
      )}

      {!isRunning && (
        <div className="alert-banner alert-info" style={{ marginBottom: 0 }}>
          Démarrez la VM pour activer la console graphique noVNC.
        </div>
      )}

      {isRunning && vncPort === null && (
        <div className="alert-banner alert-error" style={{ marginBottom: 0 }}>
          Cette VM n'expose pas de serveur VNC dans son XML libvirt. Utilisez l'onglet SPICE si disponible.
        </div>
      )}

      {errorMsg && <div className="alert-banner alert-error">{errorMsg}</div>}

      <div
        ref={screenRef}
        style={{
          marginTop: 10,
          width: "100%",
          height: status === "connected" || status === "connecting" ? 520 : 220,
          background: "#020617",
          border: "1px solid var(--border)",
          borderRadius: 10,
          overflow: "hidden",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          color: "var(--text-muted)",
          fontSize: "0.86rem",
        }}
      >
        {status === "disconnected" && isRunning && vncPort !== null && (
          <span>Cliquez sur « Connecter noVNC » pour afficher l'écran de la VM.</span>
        )}
      </div>
    </div>
  );
};
