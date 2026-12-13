import React, { useEffect, useState } from "react";
import { DownloadCloud, Layers, Plus, Rocket, Trash2 } from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { CreateVMModal } from "../components/CreateVMModal";
import { StatusBadge } from "../components/StatusBadge";
import { StoragePool, VirtualNetwork, VMTemplate } from "../types";

interface Props {
  pools: StoragePool[];
  networks: VirtualNetwork[];
  onRefresh: () => Promise<void>;
  onVMProvisioned: () => void;
}

export const TemplatesPage: React.FC<Props> = ({ pools, networks, onRefresh, onVMProvisioned }) => {
  const { hasRole } = useAuth();
  const [templates, setTemplates] = useState<VMTemplate[]>([]);
  const [targetPool, setTargetPool] = useState(pools[0]?.name || "default");
  const [busyTpl, setBusyTpl] = useState<string | null>(null);
  const [deployTpl, setDeployTpl] = useState<string | null>(null);
  const [showAdd, setShowAdd] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const [form, setForm] = useState({
    name: "",
    display_name: "",
    os_family: "linux",
    description: "",
    base_image_url: "",
    base_image_volume: "",
    default_vcpus: 1,
    default_memory_mb: 1024,
    default_disk_gb: 8,
    default_username: "admin",
    default_packages: "curl,htop",
  });

  const loadTemplates = async () => {
    try {
      const list = await api.listTemplates();
      setTemplates(list);
    } catch (err: any) {
      setError(err.message || "Erreur lors du chargement des templates");
    }
  };

  useEffect(() => {
    loadTemplates();
  }, []);

  const findCachedPools = (volumeName: string): string[] => {
    return pools
      .filter((p) => p.volumes.some((v) => v.name === volumeName))
      .map((p) => p.name);
  };

  const handlePrepare = async (tplName: string) => {
    setError("");
    setNotice("");
    setBusyTpl(tplName);
    try {
      const res = await api.prepareTemplate(tplName, targetPool);
      setNotice(
        res.cached
          ? `Image '${res.name}' déjà en cache dans le pool '${targetPool}'.`
          : `Image '${res.name}' téléchargée et prête dans '${targetPool}'.`
      );
      await onRefresh();
    } catch (err: any) {
      setError(err.message || "Erreur lors de la préparation de l'image");
    } finally {
      setBusyTpl(null);
    }
  };

  const handleCreateTemplate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    try {
      await api.createTemplate({
        ...form,
        default_vcpus: Number(form.default_vcpus),
        default_memory_mb: Number(form.default_memory_mb),
        default_disk_gb: Number(form.default_disk_gb),
      });
      setShowAdd(false);
      setForm({
        name: "",
        display_name: "",
        os_family: "linux",
        description: "",
        base_image_url: "",
        base_image_volume: "",
        default_vcpus: 1,
        default_memory_mb: 1024,
        default_disk_gb: 8,
        default_username: "admin",
        default_packages: "curl,htop",
      });
      await loadTemplates();
    } catch (err: any) {
      setError(err.message || "Erreur lors de la création du template");
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div className="card" style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 12 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <Layers size={18} color="var(--accent-cyan)" />
          <div>
            <h3 className="card-title">Catalogue de Templates Cloud-Init</h3>
            <div className="mono" style={{ fontSize: "0.74rem", color: "var(--text-muted)" }}>
              Pré-téléchargez les images de base ou ajoutez vos propres images cloud qcow2/img.
            </div>
          </div>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
            <span className="mono" style={{ fontSize: "0.75rem", color: "var(--text-secondary)" }}>
              Pool cible :
            </span>
            <select className="select" style={{ width: 150 }} value={targetPool} onChange={(e) => setTargetPool(e.target.value)}>
              {pools.map((p) => (
                <option key={p.name} value={p.name}>
                  {p.name} ({p.available_gb} Go)
                </option>
              ))}
            </select>
          </div>
          {hasRole("admin") && (
            <button className="btn btn-primary" onClick={() => setShowAdd(!showAdd)}>
              <Plus size={15} /> Nouveau template
            </button>
          )}
        </div>
      </div>

      {error && <div className="alert-banner alert-error">{error}</div>}
      {notice && <div className="alert-banner alert-info">{notice}</div>}

      {showAdd && hasRole("admin") && (
        <div className="card">
          <div className="card-header">
            <h3 className="card-title">Ajouter un template Cloud-Init personnalisé</h3>
          </div>
          <form onSubmit={handleCreateTemplate}>
            <div className="grid-2" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 12 }}>
              <div className="form-group">
                <label className="form-label">Identifiant slug *</label>
                <input
                  className="input mono"
                  required
                  placeholder="ex: rocky-9-cloud"
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                />
              </div>
              <div className="form-group">
                <label className="form-label">Nom affiché *</label>
                <input
                  className="input"
                  required
                  placeholder="ex: Rocky Linux 9 Cloud"
                  value={form.display_name}
                  onChange={(e) => setForm({ ...form, display_name: e.target.value })}
                />
              </div>
              <div className="form-group">
                <label className="form-label">Famille OS</label>
                <select className="select" value={form.os_family} onChange={(e) => setForm({ ...form, os_family: e.target.value })}>
                  <option value="linux">Linux générique</option>
                  <option value="alpine">Alpine</option>
                  <option value="debian">Debian</option>
                  <option value="ubuntu">Ubuntu</option>
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Nom du volume en cache *</label>
                <input
                  className="input mono"
                  required
                  placeholder="ex: base-rocky-9.qcow2"
                  value={form.base_image_volume}
                  onChange={(e) => setForm({ ...form, base_image_volume: e.target.value })}
                />
              </div>
            </div>

            <div className="form-group">
              <label className="form-label">URL image cloud (.qcow2 / .img) *</label>
              <input
                className="input mono"
                required
                placeholder="https://..."
                value={form.base_image_url}
                onChange={(e) => setForm({ ...form, base_image_url: e.target.value })}
              />
            </div>

            <div className="grid-4">
              <div className="form-group">
                <label className="form-label">vCPU défaut</label>
                <input
                  className="input mono"
                  type="number"
                  min={1}
                  max={64}
                  value={form.default_vcpus}
                  onChange={(e) => setForm({ ...form, default_vcpus: Number(e.target.value) })}
                />
              </div>
              <div className="form-group">
                <label className="form-label">RAM défaut (Mo)</label>
                <input
                  className="input mono"
                  type="number"
                  min={256}
                  step={256}
                  value={form.default_memory_mb}
                  onChange={(e) => setForm({ ...form, default_memory_mb: Number(e.target.value) })}
                />
              </div>
              <div className="form-group">
                <label className="form-label">Disque défaut (Go)</label>
                <input
                  className="input mono"
                  type="number"
                  min={1}
                  value={form.default_disk_gb}
                  onChange={(e) => setForm({ ...form, default_disk_gb: Number(e.target.value) })}
                />
              </div>
              <div className="form-group">
                <label className="form-label">Utilisateur défaut</label>
                <input
                  className="input mono"
                  required
                  value={form.default_username}
                  onChange={(e) => setForm({ ...form, default_username: e.target.value })}
                />
              </div>
            </div>

            <div className="grid-2" style={{ gap: 12 }}>
              <div className="form-group">
                <label className="form-label">Paquets par défaut</label>
                <input
                  className="input mono"
                  value={form.default_packages}
                  onChange={(e) => setForm({ ...form, default_packages: e.target.value })}
                />
              </div>
              <div className="form-group">
                <label className="form-label">Description</label>
                <input
                  className="input"
                  value={form.description}
                  onChange={(e) => setForm({ ...form, description: e.target.value })}
                />
              </div>
            </div>

            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button type="button" className="btn" onClick={() => setShowAdd(false)}>
                Annuler
              </button>
              <button type="submit" className="btn btn-primary">
                Enregistrer le template
              </button>
            </div>
          </form>
        </div>
      )}

      <div className="grid-2">
        {templates.map((t) => {
          const cachedIn = findCachedPools(t.base_image_volume);
          const isBusy = busyTpl === t.name;

          return (
            <div key={t.name} className="card" style={{ display: "flex", flexDirection: "column", justifyContent: "space-between", gap: 12 }}>
              <div>
                <div className="card-header" style={{ marginBottom: 6 }}>
                  <div>
                    <h3 className="card-title">{t.display_name}</h3>
                    <div className="mono" style={{ fontSize: "0.73rem", color: "var(--text-muted)" }}>
                      {t.name} · OS: {t.os_family} · user: {t.default_username}
                    </div>
                  </div>
                  <StatusBadge value={cachedIn.length > 0 ? "active" : "shutoff"} />
                </div>

                <p style={{ fontSize: "0.84rem", color: "var(--text-secondary)", margin: "6px 0 10px" }}>
                  {t.description || "Template Cloud-Init personnalisé"}
                </p>

                <div className="mono" style={{ fontSize: "0.74rem", color: "var(--text-muted)", lineHeight: 1.6 }}>
                  <div>
                    Profil : <strong style={{ color: "var(--text-primary)" }}>{t.default_vcpus} vCPU · {t.default_memory_mb} MiB · {t.default_disk_gb} Go</strong>
                  </div>
                  <div>Volume : <code>{t.base_image_volume}</code></div>
                  <div>
                    Cache :{" "}
                    {cachedIn.length > 0 ? (
                      <span style={{ color: "var(--success)" }}>prêt dans {cachedIn.join(", ")}</span>
                    ) : (
                      <span>non téléchargé</span>
                    )}
                  </div>
                  <div style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={t.base_image_url}>
                    URL : {t.base_image_url}
                  </div>
                </div>
              </div>

              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", borderTop: "1px solid var(--border)", paddingTop: 10 }}>
                <button
                  className="btn btn-sm btn-primary"
                  disabled={!hasRole("admin")}
                  onClick={() => setDeployTpl(t.name)}
                >
                  <Rocket size={14} /> Déployer une VM
                </button>
                <button
                  className="btn btn-sm"
                  disabled={!hasRole("admin") || isBusy}
                  onClick={() => handlePrepare(t.name)}
                >
                  <DownloadCloud size={14} /> {isBusy ? "Téléchargement..." : `Mettre en cache (${targetPool})`}
                </button>
                {!t.is_builtin && (
                  <button
                    className="btn btn-sm btn-danger"
                    disabled={!hasRole("admin")}
                    onClick={async () => {
                      await api.deleteTemplate(t.name);
                      await loadTemplates();
                    }}
                  >
                    <Trash2 size={14} />
                  </button>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {deployTpl && (
        <CreateVMModal
          pools={pools}
          networks={networks}
          initialTemplate={deployTpl}
          onClose={() => setDeployTpl(null)}
          onCreated={() => {
            setDeployTpl(null);
            onVMProvisioned();
          }}
        />
      )}
    </div>
  );
};
