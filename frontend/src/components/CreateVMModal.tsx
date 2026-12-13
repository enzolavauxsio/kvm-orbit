import React, { useEffect, useState } from "react";
import { Disc, Zap } from "lucide-react";
import { api } from "../api/client";
import { StoragePool, VirtualNetwork, VMTemplate } from "../types";

interface Props {
  pools: StoragePool[];
  networks: VirtualNetwork[];
  initialTemplate?: string;
  onCreated: () => void;
  onClose: () => void;
}

export const CreateVMModal: React.FC<Props> = ({ pools, networks, initialTemplate, onCreated, onClose }) => {
  const [mode, setMode] = useState<"cloudinit" | "manual">("cloudinit");
  const [templates, setTemplates] = useState<VMTemplate[]>([]);
  const [selectedTpl, setSelectedTpl] = useState<string>("");

  const [name, setName] = useState("");
  const [vcpus, setVcpus] = useState(1);
  const [memoryMb, setMemoryMb] = useState(512);
  const [diskGb, setDiskGb] = useState(4);
  const [poolName, setPoolName] = useState(pools[0]?.name || "default");
  const [networkName, setNetworkName] = useState(networks[0]?.name || "default");
  const [isoPath, setIsoPath] = useState("");
  const [description, setDescription] = useState("");
  const [autostart, setAutostart] = useState(false);
  const [autoStartNow, setAutoStartNow] = useState(true);
  const [graphicsType, setGraphicsType] = useState<"both" | "vnc" | "spice">("both");
  const [keymap, setKeymap] = useState<"fr" | "en-us">("fr");

  // Cloud-Init fields
  const [ciUsername, setCiUsername] = useState("alpine");
  const [ciPassword, setCiPassword] = useState("alpine123");
  const [ciSshKey, setCiSshKey] = useState("");
  const [ciPackages, setCiPackages] = useState("curl,htop");

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api
      .listTemplates()
      .then((list: VMTemplate[]) => {
        setTemplates(list);
        if (list.length > 0) {
          const preferred = initialTemplate ? list.find((t) => t.name === initialTemplate) : undefined;
          applyTemplate(preferred || list[0]);
        }
      })
      .catch(() => {});
  }, []);

  const applyTemplate = (tpl: VMTemplate) => {
    setSelectedTpl(tpl.name);
    setVcpus(tpl.default_vcpus);
    setMemoryMb(tpl.default_memory_mb);
    setDiskGb(tpl.default_disk_gb);
    setCiUsername(tpl.default_username);
    setCiPackages(tpl.default_packages);
  };

  const availableIsos = pools.flatMap((p) =>
    p.volumes.filter((v) => v.name.toLowerCase().endsWith(".iso")).map((v) => v.path)
  );

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      if (mode === "cloudinit") {
        await api.provisionVM({
          name,
          template_name: selectedTpl,
          vcpus: Number(vcpus),
          memory_mb: Number(memoryMb),
          disk_gb: Number(diskGb),
          pool_name: poolName,
          network_name: networkName,
          description,
          autostart,
          auto_start_now: autoStartNow,
          graphics_type: graphicsType,
          keymap,
          ci_username: ciUsername,
          ci_password: ciPassword,
          ci_ssh_key: ciSshKey,
          ci_packages: ciPackages
            .split(",")
            .map((p) => p.trim())
            .filter(Boolean),
        });
      } else {
        await api.createVM({
          name,
          vcpus: Number(vcpus),
          memory_mb: Number(memoryMb),
          disk_gb: Number(diskGb),
          pool_name: poolName,
          network_name: networkName,
          iso_path: isoPath,
          description,
          autostart,
          graphics_type: graphicsType,
          keymap,
        });
      }
      onCreated();
    } catch (err: any) {
      setError(err.message || "Erreur lors de la création de la VM");
    } finally {
      setLoading(false);
    }
  };

  const activeTemplate = templates.find((t) => t.name === selectedTpl);

  return (
    <div className="modal-backdrop">
      <div className="modal" style={{ maxWidth: 640, maxHeight: "92vh", overflowY: "auto" }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 14 }}>
          <h3 className="vice-display" style={{ margin: 0, fontSize: "1.3rem" }}>
            Nouvelle machine virtuelle KVM
          </h3>
          <div style={{ display: "flex", gap: 6 }}>
            <button
              type="button"
              className={`btn btn-sm ${mode === "cloudinit" ? "btn-primary" : ""}`}
              onClick={() => setMode("cloudinit")}
            >
              <Zap size={13} /> Provisioning Cloud-Init
            </button>
            <button
              type="button"
              className={`btn btn-sm ${mode === "manual" ? "btn-primary" : ""}`}
              onClick={() => setMode("manual")}
            >
              <Disc size={13} /> ISO manuelle
            </button>
          </div>
        </div>

        {error && <div className="alert-banner alert-error">{error}</div>}

        <form onSubmit={handleSubmit}>
          {mode === "cloudinit" && (
            <div
              style={{
                padding: 12,
                borderRadius: 6,
                background: "var(--bg-card-alt)",
                border: "1px solid var(--border)",
                marginBottom: 14,
              }}
            >
              <div className="form-group" style={{ marginBottom: 8 }}>
                <label className="form-label">Template Cloud-Init *</label>
                <select
                  className="select"
                  value={selectedTpl}
                  onChange={(e) => {
                    const tpl = templates.find((t) => t.name === e.target.value);
                    if (tpl) applyTemplate(tpl);
                  }}
                >
                  {templates.map((t) => (
                    <option key={t.name} value={t.name}>
                      {t.display_name}
                    </option>
                  ))}
                </select>
              </div>
              {activeTemplate && (
                <div className="mono" style={{ fontSize: "0.73rem", color: "var(--text-secondary)" }}>
                  {activeTemplate.description} (1er déploiement : télécharge et met en cache{" "}
                  <code>{activeTemplate.base_image_volume}</code>, déploiements suivants en &lt; 2s via CoW).
                </div>
              )}
            </div>
          )}

          <div className="grid-2" style={{ gridTemplateColumns: "1fr 1fr", gap: 12 }}>
            <div className="form-group">
              <label className="form-label">Nom de la VM *</label>
              <input
                className="input mono"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="ex: app-vice-01"
              />
            </div>
            <div className="form-group">
              <label className="form-label">vCPU</label>
              <input
                className="input mono"
                type="number"
                min={1}
                max={64}
                value={vcpus}
                onChange={(e) => setVcpus(Number(e.target.value))}
              />
            </div>
            <div className="form-group">
              <label className="form-label">Mémoire RAM (Mo)</label>
              <input
                className="input mono"
                type="number"
                min={256}
                step={256}
                value={memoryMb}
                onChange={(e) => setMemoryMb(Number(e.target.value))}
              />
            </div>
            <div className="form-group">
              <label className="form-label">Disque qcow2 (Go)</label>
              <input
                className="input mono"
                type="number"
                min={1}
                max={4096}
                value={diskGb}
                onChange={(e) => setDiskGb(Number(e.target.value))}
              />
            </div>
            <div className="form-group">
              <label className="form-label">Pool de stockage</label>
              <select className="select" value={poolName} onChange={(e) => setPoolName(e.target.value)}>
                {pools.map((p) => (
                  <option key={p.name} value={p.name}>
                    {p.name} ({p.available_gb} Go libres)
                  </option>
                ))}
              </select>
            </div>
            <div className="form-group">
              <label className="form-label">Réseau virtuel</label>
              <select className="select" value={networkName} onChange={(e) => setNetworkName(e.target.value)}>
                {networks.map((n) => (
                  <option key={n.name} value={n.name}>
                    {n.name} ({n.forward_mode})
                  </option>
                ))}
              </select>
            </div>
          </div>

          {mode === "cloudinit" ? (
            <>
              <div className="grid-2" style={{ gridTemplateColumns: "1fr 1fr", gap: 12 }}>
                <div className="form-group">
                  <label className="form-label">Utilisateur Linux (sudo)</label>
                  <input
                    className="input mono"
                    required
                    value={ciUsername}
                    onChange={(e) => setCiUsername(e.target.value)}
                  />
                </div>
                <div className="form-group">
                  <label className="form-label">Mot de passe SSH / Console</label>
                  <input
                    className="input mono"
                    type="text"
                    value={ciPassword}
                    onChange={(e) => setCiPassword(e.target.value)}
                    placeholder="Optionnel si clé SSH fournie"
                  />
                </div>
              </div>
              <div className="form-group">
                <label className="form-label">Paquets à installer (séparés par virgule)</label>
                <input
                  className="input mono"
                  value={ciPackages}
                  onChange={(e) => setCiPackages(e.target.value)}
                  placeholder="curl,htop,vim"
                />
              </div>
              <div className="form-group">
                <label className="form-label">Clé SSH publique (optionnel)</label>
                <input
                  className="input mono"
                  value={ciSshKey}
                  onChange={(e) => setCiSshKey(e.target.value)}
                  placeholder="ssh-ed25519 AAAA..."
                />
              </div>
            </>
          ) : (
            <div className="form-group">
              <label className="form-label">Chemin ISO sur l'hôte KVM (optionnel)</label>
              {availableIsos.length > 0 && (
                <select
                  className="select"
                  style={{ marginBottom: 8 }}
                  value={availableIsos.includes(isoPath) ? isoPath : ""}
                  onChange={(e) => setIsoPath(e.target.value)}
                >
                  <option value="">-- Sélectionner une ISO détectée ou saisir manuellement --</option>
                  {availableIsos.map((path) => (
                    <option key={path} value={path}>
                      {path}
                    </option>
                  ))}
                </select>
              )}
              <input
                className="input mono"
                value={isoPath}
                onChange={(e) => setIsoPath(e.target.value)}
                placeholder="/home/tp/alpine-virt-3.20.3-x86_64.iso"
              />
            </div>
          )}

          <div className="grid-2" style={{ gridTemplateColumns: "1fr 1fr", gap: 12 }}>
            <div className="form-group">
              <label className="form-label">Affichage graphique</label>
              <select className="select" value={graphicsType} onChange={(e) => setGraphicsType(e.target.value as any)}>
                <option value="both">noVNC + SPICE (Recommandé)</option>
                <option value="vnc">noVNC uniquement</option>
                <option value="spice">SPICE uniquement (QXL)</option>
              </select>
            </div>
            <div className="form-group">
              <label className="form-label">Disposition clavier QEMU / OS</label>
              <select className="select" value={keymap} onChange={(e) => setKeymap(e.target.value as any)}>
                <option value="fr">Français AZERTY (fr)</option>
                <option value="en-us">Anglais QWERTY (en-us)</option>
              </select>
            </div>
          </div>

          <div className="form-group">
            <label className="form-label">Description</label>
            <input
              className="input"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Rôle de la VM..."
            />
          </div>

          <div style={{ display: "flex", gap: 18, flexWrap: "wrap", marginBottom: 16 }}>
            {mode === "cloudinit" && (
              <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: "0.84rem", cursor: "pointer" }}>
                <input
                  type="checkbox"
                  checked={autoStartNow}
                  onChange={(e) => setAutoStartNow(e.target.checked)}
                />
                Démarrer immédiatement
              </label>
            )}
            <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: "0.84rem", cursor: "pointer" }}>
              <input type="checkbox" checked={autostart} onChange={(e) => setAutostart(e.target.checked)} />
              Autostart au boot de l'hôte
            </label>
          </div>

          <div style={{ display: "flex", justifyContent: "flex-end", gap: 10 }}>
            <button type="button" className="btn" onClick={onClose} disabled={loading}>
              Annuler
            </button>
            <button type="submit" className="btn btn-primary" disabled={loading || (mode === "cloudinit" && !selectedTpl)}>
              {loading
                ? mode === "cloudinit"
                  ? "Provisioning en cours..."
                  : "Création..."
                : mode === "cloudinit"
                ? "Provisionner la VM"
                : "Créer la VM"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
