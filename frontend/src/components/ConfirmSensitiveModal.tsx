import React, { useState } from "react";
import { AlertTriangle } from "lucide-react";

interface Props {
  title: string;
  description: string;
  targetName: string;
  actionLabel: string;
  showDeleteStorage?: boolean;
  onConfirm: (confirmName: string, deleteStorage: boolean) => Promise<void>;
  onCancel: () => void;
}

export const ConfirmSensitiveModal: React.FC<Props> = ({
  title,
  description,
  targetName,
  actionLabel,
  showDeleteStorage = false,
  onConfirm,
  onCancel,
}) => {
  const [typed, setTyped] = useState("");
  const [deleteStorage, setDeleteStorage] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      await onConfirm(typed, deleteStorage);
    } catch (err: any) {
      setError(err.message || "Erreur lors de l'opération");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="modal-backdrop">
      <div className="modal">
        <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 12, color: "var(--danger)" }}>
          <AlertTriangle size={22} />
          <h3 style={{ margin: 0 }}>{title}</h3>
        </div>
        <p style={{ color: "var(--text-secondary)", fontSize: "0.9rem", marginTop: 0 }}>{description}</p>
        {error && <div className="alert-banner alert-error">{error}</div>}
        <form onSubmit={handleSubmit}>
          <div className="form-group">
            <label className="form-label">
              Opération sensible — Saisissez <strong>{targetName}</strong> pour confirmer :
            </label>
            <input
              className="input"
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
              placeholder={targetName}
              autoFocus
            />
          </div>
          {showDeleteStorage && (
            <label style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 16, fontSize: "0.86rem", cursor: "pointer" }}>
              <input
                type="checkbox"
                checked={deleteStorage}
                onChange={(e) => setDeleteStorage(e.target.checked)}
              />
              Supprimer également les disques virtuels associés (irréversible)
            </label>
          )}
          <div style={{ display: "flex", justifyContent: "flex-end", gap: 10 }}>
            <button type="button" className="btn" onClick={onCancel} disabled={submitting}>
              Annuler
            </button>
            <button
              type="submit"
              className="btn btn-danger"
              disabled={submitting || typed !== targetName}
            >
              {submitting ? "Exécution..." : actionLabel}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
