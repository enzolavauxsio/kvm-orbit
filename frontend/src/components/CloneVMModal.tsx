import React, { useState } from "react";
import { Copy } from "lucide-react";
import { api } from "../api/client";

interface Props {
  sourceVMName: string;
  onCloned: (newName: string) => Promise<void>;
  onCancel: () => void;
}

export const CloneVMModal: React.FC<Props> = ({ sourceVMName, onCloned, onCancel }) => {
  const [newName, setNewName] = useState(`${sourceVMName}-clone`);
  const [description, setDescription] = useState(`Clone de ${sourceVMName}`);
  const [linkedClone, setLinkedClone] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      await api.cloneVM(sourceVMName, {
        new_name: newName,
        description,
        linked_clone: linkedClone,
      });
      await onCloned(newName);
    } catch (err: any) {
      setError(err.message || "Erreur lors du clonage");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="modal-backdrop">
      <div className="modal">
        <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 12 }}>
          <Copy size={18} color="var(--accent-cyan)" />
          <h3 className="card-title" style={{ margin: 0 }}>
            Cloner la VM « {sourceVMName} »
          </h3>
        </div>

        {error && <div className="alert-banner alert-error">{error}</div>}

        <form onSubmit={handleSubmit}>
          <div className="form-group">
            <label className="form-label">Nom de la nouvelle VM *</label>
            <input
              className="input mono"
              required
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              autoFocus
            />
          </div>

          <div className="form-group">
            <label className="form-label">Description</label>
            <input className="input" value={description} onChange={(e) => setDescription(e.target.value)} />
          </div>

          <label style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 16, fontSize: "0.84rem", cursor: "pointer" }}>
            <input type="checkbox" checked={linkedClone} onChange={(e) => setLinkedClone(e.target.checked)} />
            Clone lié CoW (instantané, quasi 0 Mo supplémentaires via backing store)
          </label>

          <div style={{ display: "flex", justifyContent: "flex-end", gap: 10 }}>
            <button type="button" className="btn" onClick={onCancel} disabled={submitting}>
              Annuler
            </button>
            <button type="submit" className="btn btn-primary" disabled={submitting || !newName.trim()}>
              {submitting ? "Clonage..." : "Cloner la VM"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
