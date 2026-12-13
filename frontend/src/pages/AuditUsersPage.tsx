import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  Archive,
  FileJson,
  FileSpreadsheet,
  KeyRound,
  ScrollText,
  ShieldCheck,
  UserPlus,
  Users,
} from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { StatusBadge } from "../components/StatusBadge";
import { AuditLogEntry, Role, SecurityStatus, User } from "../types";

export const AuditUsersPage: React.FC = () => {
  const { user, hasRole, refreshMe } = useAuth();
  const [logs, setLogs] = useState<AuditLogEntry[]>([]);
  const [configs, setConfigs] = useState<any[]>([]);
  const [users, setUsers] = useState<User[]>([]);
  const [securityStatus, setSecurityStatus] = useState<SecurityStatus | null>(null);
  const [statusFilter, setStatusFilter] = useState("");
  const [actionFilter, setActionFilter] = useState("");
  const [newUser, setNewUser] = useState({ username: "", full_name: "", password: "", role: "operator" as Role });
  const [pwdForm, setPwdForm] = useState({ current: "", next: "", confirm: "" });
  const [pwdMsg, setPwdMsg] = useState("");
  const [exportMsg, setExportMsg] = useState("");
  const [error, setError] = useState("");

  const loadData = async () => {
    try {
      const params: Record<string, string> = {};
      if (statusFilter) params.status = statusFilter;
      if (actionFilter.trim()) params.action = actionFilter.trim();
      const [auditData, cfgData, secData] = await Promise.all([
        api.listAuditLogs(params),
        api.listSavedConfigs(),
        api.getSecurityStatus(),
      ]);
      setLogs(auditData);
      setConfigs(cfgData);
      setSecurityStatus(secData);
      if (hasRole("admin")) {
        const userList = await api.listUsers();
        setUsers(userList);
      }
    } catch (err: any) {
      setError(err.message || "Erreur de chargement");
    }
  };

  useEffect(() => {
    loadData();
  }, [statusFilter, actionFilter]);

  const handleCreateUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    try {
      await api.createUser(newUser);
      setNewUser({ username: "", full_name: "", password: "", role: "operator" });
      await loadData();
    } catch (err: any) {
      setError(err.message || "Erreur création utilisateur");
    }
  };

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setPwdMsg("");
    if (pwdForm.next !== pwdForm.confirm) {
      setError("La confirmation ne correspond pas au nouveau mot de passe.");
      return;
    }
    try {
      const res = await api.changePassword(pwdForm.current, pwdForm.next);
      setPwdForm({ current: "", next: "", confirm: "" });
      setPwdMsg(res.message);
      await refreshMe();
      await loadData();
    } catch (err: any) {
      setError(err.message || "Impossible de modifier le mot de passe");
    }
  };

  const handleExport = async (format: "csv" | "json") => {
    setError("");
    setExportMsg("");
    try {
      const params: Record<string, string> = {};
      if (statusFilter) params.status = statusFilter;
      if (actionFilter.trim()) params.action = actionFilter.trim();
      await api.downloadAuditExport(format, params);
      setExportMsg(`Journal d'audit exporté en ${format.toUpperCase()} (kvm-orbit-audit.${format}).`);
      await loadData();
    } catch (err: any) {
      setError(err.message || `Erreur export ${format.toUpperCase()}`);
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      {error && <div className="alert-banner alert-error">{error}</div>}
      {pwdMsg && <div className="alert-banner alert-success">{pwdMsg}</div>}
      {exportMsg && <div className="alert-banner alert-success">{exportMsg}</div>}

      <div className="card">
        <div className="card-header">
          <h3 className="card-title">
            <KeyRound size={16} style={{ verticalAlign: "middle", marginRight: 6, color: "var(--accent-cyan)" }} />
            Sécurité du compte ({user?.username})
          </h3>
          {securityStatus?.using_default_password ? (
            <StatusBadge value="warning" />
          ) : (
            <span style={{ display: "inline-flex", alignItems: "center", gap: 6, color: "var(--success)", fontSize: "0.82rem" }}>
              <ShieldCheck size={15} /> Mot de passe personnalisé
            </span>
          )}
        </div>

        {(securityStatus?.using_default_password ||
          (securityStatus?.default_accounts_at_risk && securityStatus.default_accounts_at_risk.length > 0) ||
          securityStatus?.jwt_default_secret) && (
          <div
            className="alert-banner alert-warning"
            style={{
              display: "flex",
              flexDirection: "column",
              gap: 6,
              color: "var(--text-primary)",
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 8, color: "var(--warning)", fontWeight: 600 }}>
              <AlertTriangle size={15} /> Avertissements de durcissement sécurité
            </div>
            {securityStatus?.using_default_password && (
              <div>
                • Votre compte utilise encore le mot de passe de démonstration initial. Changez-le ci-dessous.
              </div>
            )}
            {securityStatus?.default_accounts_at_risk && securityStatus.default_accounts_at_risk.length > 0 && (
              <div>
                • Comptes actifs avec mot de passe initial :{" "}
                {securityStatus.default_accounts_at_risk.map((a) => `${a.username} (${a.role})`).join(", ")}
              </div>
            )}
            {securityStatus?.jwt_default_secret && (
              <div>
                • Variable <code>JWT_SECRET_KEY</code> par défaut détectée dans l'environnement : définissez une clé secrète unique en production.
              </div>
            )}
          </div>
        )}

        <form onSubmit={handleChangePassword} style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "end" }}>
          <div>
            <label className="form-label">Mot de passe actuel</label>
            <input
              className="input"
              type="password"
              value={pwdForm.current}
              onChange={(e) => setPwdForm({ ...pwdForm, current: e.target.value })}
              required
            />
          </div>
          <div>
            <label className="form-label">Nouveau mot de passe (min. 8 car.)</label>
            <input
              className="input"
              type="password"
              minLength={8}
              value={pwdForm.next}
              onChange={(e) => setPwdForm({ ...pwdForm, next: e.target.value })}
              required
            />
          </div>
          <div>
            <label className="form-label">Confirmer</label>
            <input
              className="input"
              type="password"
              minLength={8}
              value={pwdForm.confirm}
              onChange={(e) => setPwdForm({ ...pwdForm, confirm: e.target.value })}
              required
            />
          </div>
          <button type="submit" className="btn btn-primary">
            <KeyRound size={15} /> Mettre à jour le mot de passe
          </button>
        </form>
      </div>

      {hasRole("admin") && (
        <div className="card">
          <div className="card-header">
            <h3 className="card-title">
              <Users size={15} style={{ verticalAlign: "middle", marginRight: 6, color: "var(--accent-cyan)" }} />
              Gestion des utilisateurs & Permissions (RBAC)
            </h3>
          </div>
          <form onSubmit={handleCreateUser} style={{ display: "flex", gap: 10, flexWrap: "wrap", marginBottom: 14, alignItems: "end" }}>
            <div>
              <label className="form-label">Identifiant</label>
              <input className="input" value={newUser.username} onChange={(e) => setNewUser({ ...newUser, username: e.target.value })} required />
            </div>
            <div>
              <label className="form-label">Nom complet</label>
              <input className="input" value={newUser.full_name} onChange={(e) => setNewUser({ ...newUser, full_name: e.target.value })} />
            </div>
            <div>
              <label className="form-label">Mot de passe</label>
              <input className="input" type="password" minLength={6} value={newUser.password} onChange={(e) => setNewUser({ ...newUser, password: e.target.value })} required />
            </div>
            <div>
              <label className="form-label">Rôle</label>
              <select className="select" value={newUser.role} onChange={(e) => setNewUser({ ...newUser, role: e.target.value as Role })}>
                <option value="viewer">viewer</option>
                <option value="operator">operator</option>
                <option value="admin">admin</option>
              </select>
            </div>
            <button type="submit" className="btn btn-primary">
              <UserPlus size={15} /> Ajouter utilisateur
            </button>
          </form>

          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Identifiant</th>
                  <th>Nom</th>
                  <th>Rôle</th>
                  <th>Statut</th>
                  <th>Hygiène MDP</th>
                </tr>
              </thead>
              <tbody>
                {users.map((u) => (
                  <tr key={u.id}>
                    <td>
                      <strong className="mono">{u.username}</strong>
                    </td>
                    <td>{u.full_name || "—"}</td>
                    <td>
                      <select
                        className="select"
                        style={{ width: 130, padding: "4px 8px" }}
                        value={u.role}
                        onChange={async (e) => {
                          try {
                            await api.updateUserRole(u.id, { role: e.target.value, is_active: u.is_active });
                            await loadData();
                          } catch (err: any) {
                            setError(err.message);
                          }
                        }}
                      >
                        <option value="viewer">viewer</option>
                        <option value="operator">operator</option>
                        <option value="admin">admin</option>
                      </select>
                    </td>
                    <td>
                      <StatusBadge value={u.is_active ? "active" : "inactive"} />
                    </td>
                    <td>
                      {u.using_default_password ? (
                        <span style={{ color: "var(--warning)", fontSize: "0.78rem" }}>Mot de passe initial</span>
                      ) : (
                        <span style={{ color: "var(--success)", fontSize: "0.78rem" }}>Durci</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="card">
        <div className="card-header" style={{ flexWrap: "wrap", gap: 10 }}>
          <h3 className="card-title">
            <ScrollText size={15} style={{ verticalAlign: "middle", marginRight: 6, color: "var(--accent-cyan)" }} />
            Journal d'audit des actions ({logs.length})
          </h3>
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <input
              className="input mono"
              style={{ width: 200 }}
              placeholder="Filtrer action (VM_, LOGIN...)"
              value={actionFilter}
              onChange={(e) => setActionFilter(e.target.value)}
            />
            <select className="select" style={{ width: 170 }} value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="">Tous les statuts</option>
              <option value="success">Succès</option>
              <option value="denied">Refusés (RBAC/Confirm)</option>
              <option value="error">Erreurs</option>
            </select>
            <button type="button" className="btn btn-sm" onClick={() => handleExport("csv")}>
              <FileSpreadsheet size={14} /> Export CSV
            </button>
            <button type="button" className="btn btn-sm" onClick={() => handleExport("json")}>
              <FileJson size={14} /> Export JSON
            </button>
          </div>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Horodatage</th>
                <th>Utilisateur</th>
                <th>Action</th>
                <th>Cible</th>
                <th>Statut</th>
                <th>Détails</th>
              </tr>
            </thead>
            <tbody>
              {logs.map((log) => (
                <tr key={log.id}>
                  <td className="mono" style={{ fontSize: "0.76rem" }}>{new Date(log.timestamp).toLocaleString("fr-FR")}</td>
                  <td>
                    <strong className="mono">{log.username}</strong> <span style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>({log.role})</span>
                  </td>
                  <td>
                    <code>{log.action}</code>
                  </td>
                  <td className="mono" style={{ fontSize: "0.78rem" }}>
                    {log.target_type}:{log.target_id}
                  </td>
                  <td>
                    <StatusBadge value={log.status} />
                  </td>
                  <td style={{ fontSize: "0.8rem", color: "var(--text-secondary)" }}>{log.details || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <h3 className="card-title">
            <Archive size={15} style={{ verticalAlign: "middle", marginRight: 6, color: "var(--accent-cyan)" }} />
            Configurations VM sauvegardées ({configs.length})
          </h3>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>VM</th>
                <th>Profil</th>
                <th>Réseau</th>
                <th>Créée par</th>
                <th>Backup XML</th>
              </tr>
            </thead>
            <tbody>
              {configs.map((c, idx) => (
                <tr key={idx}>
                  <td>
                    <strong className="mono">{c.vm_name}</strong>
                  </td>
                  <td className="mono" style={{ fontSize: "0.8rem" }}>
                    {c.vcpus} vCPU · {c.memory_mb} Mo · {c.disk_gb} Go
                  </td>
                  <td className="mono">{c.network_name}</td>
                  <td className="mono">{c.created_by}</td>
                  <td>
                    <StatusBadge value={c.has_xml_backup ? "success" : "neutral"} />
                  </td>
                </tr>
              ))}
              {configs.length === 0 && (
                <tr>
                  <td colSpan={5} style={{ color: "var(--text-muted)" }}>
                    Les configurations XML des VMs créées via la plateforme sont archivées ici.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
