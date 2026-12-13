import React, { useState } from "react";
import { Eye, EyeOff, Lock, Shield } from "lucide-react";
import { useAuth } from "../context/AuthContext";

const DEMO_ACCOUNTS = [
  { username: "admin", password: "admin123", role: "admin" },
  { username: "operator", password: "operator123", role: "operator" },
  { username: "viewer", password: "viewer123", role: "viewer" },
];

export const LoginPage: React.FC = () => {
  const { login } = useAuth();
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("admin123");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      await login(username, password);
    } catch (err: any) {
      setError(err.message || "Échec de connexion");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="login-grid-bg">
      <div className="card" style={{ width: "100%", maxWidth: 440, padding: 24, borderTop: "3px solid var(--accent)" }}>
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            paddingBottom: 14,
            borderBottom: "1px solid var(--border)",
            marginBottom: 18,
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
            <div className="brand-mark" style={{ width: 42, height: 42, fontSize: "1.4rem" }}>
              VI
            </div>
            <div>
              <div className="vice-display" style={{ fontSize: "1.45rem", lineHeight: 1 }}>
                KVM ORBIT
              </div>
              <div className="vice-script" style={{ fontSize: "0.86rem", color: "var(--accent-cyan)", textShadow: "0 0 8px rgba(0,240,255,0.4)" }}>
                Vice City Hypervisor
              </div>
            </div>
          </div>
          <span className="badge badge-info">LEONIDA</span>
        </div>

        {error && <div className="alert-banner alert-error">{error}</div>}

        <form onSubmit={handleSubmit}>
          <div className="form-group">
            <label className="form-label">Identifiant opérateur</label>
            <input className="input mono" value={username} onChange={(e) => setUsername(e.target.value)} required />
          </div>
          <div className="form-group">
            <label className="form-label">Mot de passe</label>
            <div style={{ position: "relative" }}>
              <input
                className="input mono"
                style={{ paddingRight: 38 }}
                type={showPassword ? "text" : "password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
              <button
                type="button"
                onClick={() => setShowPassword(!showPassword)}
                title={showPassword ? "Masquer" : "Afficher"}
                style={{
                  position: "absolute",
                  right: 6,
                  top: "50%",
                  transform: "translateY(-50%)",
                  background: "transparent",
                  border: "none",
                  color: "var(--text-muted)",
                  cursor: "pointer",
                  padding: 4,
                  display: "inline-flex",
                }}
              >
                {showPassword ? <EyeOff size={15} /> : <Eye size={15} />}
              </button>
            </div>
          </div>
          <button
            type="submit"
            className="btn btn-primary"
            style={{ width: "100%", justifyContent: "center", padding: "9px 14px", marginTop: 4 }}
            disabled={loading}
          >
            <Lock size={14} /> {loading ? "Authentification..." : "Ouvrir la session"}
          </button>
        </form>

        <div
          className="mono"
          style={{
            marginTop: 18,
            padding: "10px 12px",
            background: "var(--bg-card-alt)",
            border: "1px solid var(--border)",
            borderRadius: 5,
            fontSize: "0.74rem",
            color: "var(--text-secondary)",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 6, color: "var(--text-muted)", marginBottom: 8 }}>
            <Shield size={12} /> COMPTES RBAC INITIAUX (CLIQUEZ POUR PRÉ-REMPLIR)
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            {DEMO_ACCOUNTS.map((acc) => (
              <button
                key={acc.username}
                type="button"
                className="btn btn-sm"
                style={{ justifyContent: "space-between", width: "100%" }}
                onClick={() => {
                  setUsername(acc.username);
                  setPassword(acc.password);
                }}
              >
                <span>
                  {acc.username} / {acc.password}
                </span>
                <span className="badge badge-neutral">{acc.role}</span>
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
