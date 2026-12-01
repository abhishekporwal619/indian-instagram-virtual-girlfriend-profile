import React, { useState, useEffect, useCallback } from "react";
import { api, assetUrl } from "./api.js";
import InstagramPreview from "./InstagramPreview.jsx";

/**
 * ReviewDrawer — Queue review drawer: the draft as an Instagram post, plus lineage.
 *
 * The top of the drawer is the replica (see InstagramPreview.jsx): handle, media, and
 * the disclosure-applied caption exactly as it will appear. Everything else — score,
 * lineage, actions — supports the one question the drawer exists to ask: approve this
 * as a post, or send it back?
 *
 * Approve acts on the selected version id; approving a superseded version is refused.
 */

export default function ReviewDrawer({ content, onClose, onDecide }) {
  const [selectedVersion, setSelectedVersion] = useState(null);
  const [editCaption, setEditCaption] = useState("");
  const [busy, setBusy] = useState(false);
  const [lineage, setLineage] = useState(null);
  const [toast, setToast] = useState("");
  // The replica card is fetched, not derived: the backend applies the disclosure line
  // and resolves media the same way the publish hand-off does, so what is shown here
  // is what the operator will paste.
  const [preview, setPreview] = useState(null);
  const [previewError, setPreviewError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  // The queue endpoint exposes `content_item_id` (and `queue_id`); the content
  // endpoint exposes `id`. Accept either so the drawer works from both places.
  const contentId = content?.content_item_id ?? content?.id ?? null;

  const loadPreview = useCallback(async () => {
    if (!contentId) return;
    try {
      setPreview(await api.contentPreview(contentId));
      setPreviewError("");
    } catch (e) {
      setPreviewError(e.message);
    }
  }, [contentId]);

  useEffect(() => {
    loadPreview();
  }, [loadPreview, reloadKey]);

  useEffect(() => {
    if (contentId) {
      // Load lineage when content changes
      const loadLineage = async () => {
        try {
          const lineageData = await api.contentLineage(contentId);
          setLineage(lineageData);
          // Select the most recent version (last in versions array)
          if (lineageData.versions && lineageData.versions.length > 0) {
            const latest = lineageData.versions[lineageData.versions.length - 1];
            setSelectedVersion(latest);
            setEditCaption(latest.caption || "");
          } else if (lineageData.original) {
            setSelectedVersion(lineageData.original);
            setEditCaption(lineageData.original.caption || "");
          }
        } catch (e) {
          setToast(`Failed to load lineage: ${e.message}`);
        }
      };
      loadLineage();
    }
  }, [contentId]);

  const notify = (msg) => {
    setToast(msg);
    setTimeout(() => setToast(""), 4000);
  };

  if (!content) return null;

  const scoreThreshold = window.__studio?.consistency_threshold ?? 0.62;
  const handleApprove = async () => {
    if (!selectedVersion) {
      notify("No version selected");
      return;
    }
    setBusy(true);
    try {
      // App owns the decision (single API call); the drawer only supplies the
      // selected version id, so approving a superseded version is refused.
      const ok = await onDecide?.(selectedVersion.id, "approve");
      if (ok !== false) onClose?.();
    } finally {
      setBusy(false);
    }
  };

  const handleReject = async () => {
    if (!selectedVersion) {
      notify("No version selected");
      return;
    }
    setBusy(true);
    try {
      const ok = await onDecide?.(selectedVersion.id, "reject");
      if (ok !== false) onClose?.();
    } finally {
      setBusy(false);
    }
  };

  const handleEditCaption = async () => {
    if (!editCaption.trim()) {
      notify("Please enter a caption to edit");
      return;
    }
    try {
      setBusy(true);
      const result = await api.contentEdit(contentId, editCaption);
      notify(`Caption edited — new version saved. Preview refreshed.`);
      // Keep the drawer open: an edit is not a decision. The point of editing is to
      // look at the new caption in the replica and *then* approve or reject it.
      await onDecide?.(contentId, "edit");
      setReloadKey((k) => k + 1);
      void result;
    } catch (e) {
      notify(`Edit failed: ${e.message}`);
    } finally {
      setBusy(false);
    }
  };

  const handleSelectVersion = (version) => {
    setSelectedVersion(version);
    setEditCaption(version.caption || "");
  };

  // The replica, plus a raw-asset fallback so a preview failure never leaves the
  // operator approving blind: if the card cannot load, the image and caption text
  // still appear (unstyled, clearly labelled as the fallback view).
  const renderPreview = () => {
    if (preview) {
      return (
        <InstagramPreview
          card={preview}
          footer={
            <>
              <button
                className="btn sm ok"
                onClick={handleApprove}
                disabled={busy || !selectedVersion}
              >
                Approve this post
              </button>
              <button
                className="btn sm danger"
                onClick={handleReject}
                disabled={busy || !selectedVersion}
              >
                Reject
              </button>
            </>
          }
        />
      );
    }
    if (previewError) {
      return (
        <div className="stack" style={{ gap: 8 }}>
          <span className="tag amber">replica unavailable — showing raw asset</span>
          <span className="small muted">{previewError}</span>
          {content.payload_path ? (
            <img
              className="preview-image"
              src={assetUrl(content.payload_path)}
              alt="draft preview"
              onError={(e) => { e.currentTarget.style.display = "none"; }}
            />
          ) : (
            <span className="tag muted">no asset</span>
          )}
          <p className="caption-text">{content.caption || "(no caption)"}</p>
        </div>
      );
    }
    return <span className="tag muted">loading preview…</span>;
  };

  const renderLineage = () => {
    if (!lineage) return null;

    return (
      <div className="lineage-section">
        <h4>Edit Lineage ({lineage.edit_count} versions)</h4>
        <div className="lineage-list">
          <div className="lineage-item original">
            <strong>Original</strong>
            <div className="lineage-meta">
              <span>ID: {lineage.original.id.slice(0, 8)}…</span>
              <span>Kind: {lineage.original.kind}</span>
              <span>Status: {lineage.original.status}</span>
            </div>
            <div className="lineage-caption">
              {lineage.original.caption?.slice(0, 100)}…
            </div>
          </div>
          {lineage.versions.map((v, idx) => (
            <div
              key={v.id}
              className={`lineage-item ${v.id === selectedVersion.id ? "selected" : ""}`}
              onClick={() => handleSelectVersion(v)}
            >
              <strong
                className={v.id === selectedVersion.id ? "selected" : ""}
              >
                Version {idx + 1}
              </strong>
              <div className="lineage-meta">
                <span>ID: {v.id.slice(0, 8)}…</span>
                <span>Kind: {v.kind}</span>
                <span>Status: {v.status}</span>
                {v.id === selectedVersion.id && <span className="tag green">selected</span>}
              </div>
              <div className="lineage-caption">
                {v.caption?.slice(0, 100)}…
              </div>
              {v.id === selectedVersion.id && (
                <div className="edit-actions">
                  <input
                    type="text"
                    value={editCaption}
                    onChange={(e) => setEditCaption(e.target.value)}
                    placeholder="Edit caption..."
                    maxLength={2200}
                  />
                  <button
                    className="btn sm ok"
                    onClick={handleEditCaption}
                    disabled={busy}
                  >
                    Save Edit
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
    );
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <h3>Draft Review — {content.persona_slug || content.persona_id?.slice(0, 8) || "unknown"}…</h3>
          <button className="btn sm secondary" onClick={onClose}>
            Close
          </button>
        </div>

        <div className="modal-body">
          {/* The post itself — this is the review */}
          <div className="preview-section">
            <div className="sub">How it will look on Instagram</div>
            {renderPreview()}
            <p className="small muted" style={{ marginTop: 8 }}>
              One post per cycle. Approving this does not publish it — you post it
              yourself and record what it did, and the next draft learns from that.
            </p>
          </div>

          {/* Scores */}
          <div className="scores-section">
            <div className="sub">Consistency Score</div>
            <Score
              value={content.consistency_score}
              threshold={scoreThreshold}
            />
          </div>

          {/* Disclosure label */}
          <div className="disclosure-section">
            <div className="sub">Disclosure Label</div>
            {content.disclosure_label_path || content.disclosure ? (
              content.disclosure_label_path ? (
                <span className="tag green">
                  <img
                    src={assetUrl(content.disclosure_label_path)}
                    alt="AI disclosure label"
                    className="disclosure-thumb"
                    onError={(e) => {
                      e.currentTarget.style.display = "none";
                    }}
                  />
                </span>
              ) : <span className="tag green">AI disclosure set (H3)</span>
            ) : (
              <span className="tag red">missing</span>
            )}
          </div>

          {/* Edit lineage */}
          {renderLineage()}

          {/* Actions */}
          <div className="actions-section">
            <h4>Actions</h4>
            <div className="row">
              <button
                className="btn sm ok"
                onClick={handleApprove}
                disabled={busy || !selectedVersion}
              >
                Approve (selected version)
              </button>
              <button
                className="btn sm danger"
                onClick={handleReject}
                disabled={busy || !selectedVersion}
              >
                Reject (selected version)
              </button>
              <button
                className="btn sm secondary"
                onClick={() => {
                  setEditCaption("");
                  // Focus the edit input if it exists
                  setTimeout(() => document.querySelector("input[placeholder='Edit caption...']")?.focus(), 0);
                }}
              >
                Edit caption
              </button>
            </div>
            <p className="small muted">
              Note: Approve/Reject acts on the selected version. The original item is preserved
              and can be viewed in the lineage. A superseded version cannot be approved.
            </p>
          </div>
        </div>

        {toast && (
          <div className="toast-overlay">{toast}</div>
        )}
      </div>
    </div>
  );
}

function Score({ value, threshold }) {
  if (value == null) return <span className="muted small">—</span>;
  const pass = value >= threshold;
  return (
    <span className={`score ${pass ? "pass" : "fail"}`}>
      {value.toFixed(3)} {pass ? "✓" : "✗"}
    </span>
  );
}
