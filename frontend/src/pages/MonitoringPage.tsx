import React, { useEffect, useState } from "react";
import { BellRing, Check, Pause, Play, Plus, RefreshCw, Send, Sliders, Trash2, Webhook } from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { SparklineChart } from "../components/SparklineChart";
import { StatusBadge } from "../components/StatusBadge";
import { AlertEvent, AlertRule, HostInfo, MetricSample, VMSummary, WebhookEndpoint } from "../types";

interface Props {
  host: HostInfo | null;
  vms: VMSummary[];
  alerts: AlertEvent[];
  onRefreshAlerts: () => Promise<void>;
}

export const MonitoringPage: React.FC<Props> = ({ host, vms, alerts, onRefreshAlerts }) => {
  const { hasRole } = useAuth();
  const [target, setTarget] = useState("host");
  const [history, setHistory] = useState<MetricSample[]>([]);
  const [rules, setRules] = useState<AlertRule[]>([]);
  const [webhooks, setWebhooks] = useState<WebhookEndpoint[]>([]);
  const [ruleName, setRuleName] = useState("");
  const [ruleScope, setRuleScope] = useState<"host" | "vm" | "pool">("vm");
  const [ruleMetric, setRuleMetric] = useState<"cpu_percent" | "memory_percent" | "pool_percent">("cpu_percent");
  const [ruleThreshold, setRuleThreshold] = useState(80);
  const [ruleSeverity, setRuleSeverity] = useState<"info" | "warning" | "critical">("warning");
  const [hookName, setHookName] = useState("");
  const [hookProvider, setHookProvider] = useState<"discord" | "slack" | "generic">("discord");
  const [hookUrl, setHookUrl] = useState("");
  const [hookSeverity, setHookSeverity] = useState<"info" | "warning" | "critical">("warning");
  const [hookMsg, setHookMsg] = useState("");
  const [error, setError] = useState("");

  const loadData = async () => {
    try {
      const [hist, r, wh] = await Promise.all([
        target === "host"
          ? api.getMetricHistory("host", host?.hostname, 60)
          : api.getMetricHistory("vm", target, 60),
        api.listAlertRules(),
        api.listWebhooks(),
      ]);
      setHistory(hist);
      setRules(r);
      setWebhooks(wh);
    } catch (err: any) {
      setError(err.message || "Erreur chargement supervision");
    }
  };

  useEffect(() => {
    loadData();
    const timer = setInterval(loadData, 5000);
    return () => clearInterval(timer);
  }, [target, host?.hostname]);

  const handleAddRule = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    try {
      await api.createAlertRule({
        name: ruleName,
        scope: ruleScope,
        metric: ruleMetric,
        threshold: Number(ruleThreshold),
        severity: ruleSeverity,
        enabled: true,
      });
      setRuleName("");
      await loadData();
    } catch (err: any) {
      setError(err.message || "Erreur création règle");
    }
  };

  const handleAddWebhook = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setHookMsg("");
    try {
      await api.createWebhook({
        name: hookName,
        provider: hookProvider,
        url: hookUrl,
        min_severity: hookSeverity,
        enabled: true,
      });
      setHookName("");
      setHookUrl("");
      setHookMsg("Webhook enregistré.");
      await loadData();
    } catch (err: any) {
      setError(err.message || "Erreur création webhook");
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      <div className="card" style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 12 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <span style={{ fontSize: "0.9rem", color: "var(--text-secondary)" }}>Cible de supervision :</span>
          <select className="select" style={{ width: 240 }} value={target} onChange={(e) => setTarget(e.target.value)}>
            <option value="host">Hyperviseur ({host?.hostname || "Hôte"})</option>
            {vms.map((v) => (
              <option key={v.name} value={v.name}>
                VM : {v.name} ({v.state})
              </option>
            ))}
          </select>
        </div>

        {hasRole("operator") && (
          <button
            className="btn"
            onClick={async () => {
              await api.collectNow();
              await loadData();
              await onRefreshAlerts();
            }}
          >
            <RefreshCw size={15} /> Collecter maintenant
          </button>
        )}
      </div>

      {error && <div className="alert-banner alert-error">{error}</div>}

      <div className="grid-2">
        <SparklineChart title="Utilisation CPU (%)" values={history.map((h) => h.cpu_percent)} unit="%" color="var(--accent-cyan)" maxVal={100} />
        <SparklineChart title="Utilisation RAM (%)" values={history.map((h) => h.memory_percent)} unit="%" color="var(--accent)" maxVal={100} />
        <SparklineChart
          title="Disque I/O (Lecture + Écriture)"
          values={history.map((h) => h.disk_read_kbps + h.disk_write_kbps)}
          unit="Ko/s"
          color="var(--accent-sunset)"
        />
        <SparklineChart
          title="Réseau I/O (RX + TX)"
          values={history.map((h) => h.net_rx_kbps + h.net_tx_kbps)}
          unit="Ko/s"
          color="var(--success)"
        />
      </div>

      <div className="card">
        <div className="card-header">
          <h3 className="card-title">
            <BellRing size={16} style={{ verticalAlign: "middle", marginRight: 6 }} />
            Alertes déclenchées ({alerts.length})
          </h3>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Date</th>
                <th>Sévérité</th>
                <th>Cible</th>
                <th>Message</th>
                <th>Statut</th>
              </tr>
            </thead>
            <tbody>
              {alerts.map((a) => (
                <tr key={a.id}>
                  <td style={{ fontSize: "0.78rem" }}>{new Date(a.created_at).toLocaleString("fr-FR")}</td>
                  <td>
                    <StatusBadge value={a.severity} />
                  </td>
                  <td>
                    <strong>{a.target_name}</strong>
                  </td>
                  <td>{a.message}</td>
                  <td>
                    {a.acknowledged ? (
                      <span style={{ fontSize: "0.8rem", color: "var(--text-muted)" }}>
                        Acquittée par {a.acknowledged_by}
                      </span>
                    ) : (
                      <button
                        className="btn btn-sm"
                        disabled={!hasRole("operator")}
                        onClick={async () => {
                          await api.acknowledgeAlert(a.id);
                          await onRefreshAlerts();
                        }}
                      >
                        <Check size={14} /> Acquitter
                      </button>
                    )}
                  </td>
                </tr>
              ))}
              {alerts.length === 0 && (
                <tr>
                  <td colSpan={5} style={{ color: "var(--text-muted)" }}>
                    Aucune alerte enregistrée.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <h3 className="card-title">
            <Sliders size={15} style={{ verticalAlign: "middle", marginRight: 6, color: "var(--accent-cyan)" }} />
            Règles de seuils d'alerte ({rules.length})
          </h3>
        </div>

        {hasRole("admin") && (
          <form onSubmit={handleAddRule} style={{ display: "flex", gap: 10, flexWrap: "wrap", marginBottom: 14, alignItems: "end" }}>
            <div style={{ flex: 1, minWidth: 180 }}>
              <label className="form-label">Nom de la règle</label>
              <input className="input" value={ruleName} onChange={(e) => setRuleName(e.target.value)} required placeholder="ex: RAM VM critique" />
            </div>
            <div>
              <label className="form-label">Portée</label>
              <select className="select" value={ruleScope} onChange={(e) => setRuleScope(e.target.value as any)}>
                <option value="vm">VM</option>
                <option value="host">Hôte</option>
                <option value="pool">Pool</option>
              </select>
            </div>
            <div>
              <label className="form-label">Métrique</label>
              <select className="select" value={ruleMetric} onChange={(e) => setRuleMetric(e.target.value as any)}>
                <option value="cpu_percent">CPU %</option>
                <option value="memory_percent">RAM %</option>
                <option value="pool_percent">Stockage %</option>
              </select>
            </div>
            <div style={{ width: 100 }}>
              <label className="form-label">Seuil (%)</label>
              <input className="input" type="number" min={1} max={100} value={ruleThreshold} onChange={(e) => setRuleThreshold(Number(e.target.value))} />
            </div>
            <div>
              <label className="form-label">Sévérité</label>
              <select className="select" value={ruleSeverity} onChange={(e) => setRuleSeverity(e.target.value as any)}>
                <option value="info">info</option>
                <option value="warning">warning</option>
                <option value="critical">critical</option>
              </select>
            </div>
            <button type="submit" className="btn btn-primary">
              <Plus size={15} /> Ajouter
            </button>
          </form>
        )}

        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Nom</th>
                <th>Portée</th>
                <th>Métrique</th>
                <th>Seuil</th>
                <th>Sévérité</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {rules.map((r) => (
                <tr key={r.id}>
                  <td>{r.name}</td>
                  <td>{r.scope}</td>
                  <td>{r.metric}</td>
                  <td>{r.threshold}%</td>
                  <td>
                    <StatusBadge value={r.severity} />
                  </td>
                  <td>
                    <button
                      className="btn btn-sm btn-danger"
                      disabled={!hasRole("admin")}
                      onClick={async () => {
                        await api.deleteAlertRule(r.id);
                        await loadData();
                      }}
                    >
                      <Trash2 size={14} />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <h3 className="card-title">
            <Webhook size={16} style={{ verticalAlign: "middle", marginRight: 6, color: "var(--accent-cyan)" }} />
            Notifications Webhook (Discord / Slack / HTTP)
          </h3>
        </div>

        {hookMsg && <div className="alert-banner alert-success">{hookMsg}</div>}

        {hasRole("admin") && (
          <form onSubmit={handleAddWebhook} style={{ display: "flex", gap: 10, flexWrap: "wrap", marginBottom: 14, alignItems: "end" }}>
            <div style={{ minWidth: 160 }}>
              <label className="form-label">Nom</label>
              <input className="input" value={hookName} onChange={(e) => setHookName(e.target.value)} required placeholder="ex: Discord Ops" />
            </div>
            <div>
              <label className="form-label">Type</label>
              <select className="select" value={hookProvider} onChange={(e) => setHookProvider(e.target.value as any)}>
                <option value="discord">Discord</option>
                <option value="slack">Slack</option>
                <option value="generic">Webhook JSON</option>
              </select>
            </div>
            <div style={{ flex: 1, minWidth: 240 }}>
              <label className="form-label">URL du Webhook</label>
              <input
                className="input"
                type="url"
                value={hookUrl}
                onChange={(e) => setHookUrl(e.target.value)}
                required
                placeholder="https://discord.com/api/webhooks/..."
              />
            </div>
            <div>
              <label className="form-label">Sévérité min.</label>
              <select className="select" value={hookSeverity} onChange={(e) => setHookSeverity(e.target.value as any)}>
                <option value="info">info</option>
                <option value="warning">warning</option>
                <option value="critical">critical</option>
              </select>
            </div>
            <button type="submit" className="btn btn-primary">
              <Plus size={15} /> Ajouter
            </button>
          </form>
        )}

        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Nom</th>
                <th>Provider</th>
                <th>Endpoint</th>
                <th>Sévérité min.</th>
                <th>Statut</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {webhooks.map((w) => (
                <tr key={w.id}>
                  <td>
                    <strong>{w.name}</strong>
                  </td>
                  <td>{w.provider}</td>
                  <td>
                    <code style={{ fontSize: "0.78rem" }}>{w.masked_url}</code>
                  </td>
                  <td>
                    <StatusBadge value={w.min_severity} />
                  </td>
                  <td>
                    <StatusBadge value={w.enabled ? (w.last_status === "error" ? "error" : "active") : "inactive"} />
                    {w.last_error && (
                      <div style={{ fontSize: "0.72rem", color: "var(--danger)", marginTop: 2 }}>{w.last_error}</div>
                    )}
                  </td>
                  <td style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                    <button
                      className="btn btn-sm"
                      disabled={!hasRole("admin")}
                      onClick={async () => {
                        setError("");
                        setHookMsg("");
                        try {
                          const res = await api.testWebhook(w.id);
                          setHookMsg(`Test '${w.name}' réussi (${res.detail})`);
                          await loadData();
                        } catch (err: any) {
                          setError(err.message);
                          await loadData();
                        }
                      }}
                      title="Envoyer une alerte de test"
                    >
                      <Send size={13} /> Tester
                    </button>
                    <button
                      className="btn btn-sm"
                      disabled={!hasRole("admin")}
                      onClick={async () => {
                        await api.updateWebhook(w.id, { enabled: !w.enabled });
                        await loadData();
                      }}
                    >
                      {w.enabled ? <Pause size={13} /> : <Play size={13} />}
                    </button>
                    <button
                      className="btn btn-sm btn-danger"
                      disabled={!hasRole("admin")}
                      onClick={async () => {
                        await api.deleteWebhook(w.id);
                        await loadData();
                      }}
                    >
                      <Trash2 size={13} />
                    </button>
                  </td>
                </tr>
              ))}
              {webhooks.length === 0 && (
                <tr>
                  <td colSpan={6} style={{ color: "var(--text-muted)" }}>
                    Aucun webhook configuré. Ajoutez une URL Discord ou Slack pour recevoir les alertes critiques en direct.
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
