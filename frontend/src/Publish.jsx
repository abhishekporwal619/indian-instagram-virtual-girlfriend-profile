import React, { useCallback, useEffect, useState } from "react";
import InstagramPreview from "./InstagramPreview.jsx";
import BrowserCalibration from "./BrowserCalibration.jsx";
import { api, assetUrl } from "./api.js";

// The publish workbench. Publishing policy allows two lanes: the official Graph API
// (dry-run until tokens exist) and this one — a human posts in their own browser and
// the studio prepares the packet and records the permalink afterwards. Nothing here
// touches instagram.com on the operator's behalf.

function Lane({ label, state, detail }) {
  const tone = state === "active" || state === "live" ? "green" : state === "dry_run" ? "amber" : "red";
  return (
    <div className="row" style={{ alignItems: "flex-start", gap: 8 }}>
      <span className={`tag ${tone}`}>{label}</span>
      <span className="small muted" style={{ flex: 1 }}>{detail}</span>
    </div>
  );
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // Clipboard API needs a secure context; fall back for plain http origins.
    const area = document.createElement("textarea");
    area.value = text;
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(area);
    return ok;
  }
}

function previewText(value, limit = 92) {
  const text = (value || "").trim();
  return text.length <= limit ? text : `${text.slice(0, limit).replace(/\s+\S*$/, "")}…`;
}

// Backend reasons are precise but technical; show one plain phrase per row.
function friendlyReason(reason) {
  const text = String(reason || "");
  if (/paired into image/i.test(text)) return "Waiting on image approval";
  if (/media missing|no media/i.test(text)) return "Image file is missing";
  if (/disclosure/i.test(text)) return "AI disclosure is missing";
  return text;
}

function formatApprovedAt(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return `${new Intl.DateTimeFormat(undefined, {
    day: "numeric", month: "short", hour: "numeric", minute: "2-digit",
  }).format(date)} local`;
}

export default function Publish({ notify = () => {}, onChanged = () => {}, reloadToken = 0, onFindItem = () => {} }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [packet, setPacket] = useState(null);
  const [busy, setBusy] = useState(false);
  const [url, setUrl] = useState("");
  const [note, setNote] = useState("");
  const [plan, setPlan] = useState(null);
  const [confirmPairing, setConfirmPairing] = useState(false);
  const [paired, setPaired] = useState(null);
  // The packet rendered as a post: the last look before the operator pastes it.
  const [preview, setPreview] = useState(null);

  const load = useCallback(async () => {
    try {
      const [r, p] = await Promise.all([api.publishReady(), api.publishPairingPlan()]);
      setData(r);
      setPlan(p);
      setError("");
    } catch (e) {
      setError(e.response?.data?.detail || e.message);
    }
  }, []);

  // The header Refresh button bumps reloadToken; this page has no second Refresh.
  useEffect(() => { load(); }, [load, reloadToken]);

  // The replica for the open packet. Best-effort: if it fails the packet still works,
  // because the caption text and download link below are the actual hand-off.
  useEffect(() => {
    if (!packet?.id) { setPreview(null); return; }
    let alive = true;
    // A replica failure must never take the packet down with it.
    Promise.resolve()
      .then(() => api.contentPreview(packet.id))
      .then((c) => { if (alive) setPreview(c); })
      .catch(() => { if (alive) setPreview(null); });
    return () => { alive = false; };
  }, [packet?.id]);

  const openPacket = async (id) => {
    setBusy(true);
    try {
      const p = await api.publishPacket(id);
      setPacket(p);
      setUrl("");
      setNote("");
    } catch (e) {
      notify(e.response?.data?.detail || e.message);
    } finally {
      setBusy(false);
    }
  };

  const record = async () => {
    if (!packet) return;
    setBusy(true);
    try {
      const r = await api.publishManual({ content_item_id: packet.id, url, note });
      notify(r.already_recorded
        ? "That permalink was already recorded for this item"
        : `Recorded as ${r.published_as}`);
      setPacket(null);
      await load();
      onChanged();
    } catch (e) {
      notify(e.response?.data?.detail || e.message);
    } finally {
      setBusy(false);
    }
  };

  const applyPairing = async () => {
    setBusy(true);
    try {
      const r = await api.publishPairing({});
      notify(r.count === 0
        ? "Nothing to pair"
        : `Paired ${r.count} caption${r.count === 1 ? "" : "s"} with a render — approve the images in the queue to finish`);
      setConfirmPairing(false);
      await load();
      onChanged();
    } catch (e) {
      notify(e.response?.data?.detail || e.message);
    } finally {
      setBusy(false);
    }
  };

  const showPaired = async (imageId) => {
    setBusy(true);
    try {
      setPaired(await api.publishPairedDetail(imageId));
    } catch (e) {
      notify(e.response?.data?.detail || e.message);
    } finally {
      setBusy(false);
    }
  };

  const doUnpair = async () => {
    if (!paired) return;
    setBusy(true);
    try {
      const r = await api.publishUnpair(paired.image_id);
      notify(r.unpaired ? "Pairing removed — the caption draft is still approved" : (r.reason || "Nothing to unpair"));
      setPaired(null);
      await load();
      onChanged();
    } catch (e) {
      notify(e.response?.data?.detail || e.message);
    } finally {
      setBusy(false);
    }
  };

  const items = data?.items || [];
  const readyCount = items.filter((i) => i.ready).length;
  const lanes = data?.lanes || {};

  return (
    <>
      <div className="card">
        <h3 style={{ margin: 0 }}>How publishing works here</h3>
        <p className="small muted">
          You post in your own browser; the studio prepares the packet and records the permalink after you paste it.
          Nothing here logs into Instagram.
        </p>
        <div className="publish-lanes">
          <Lane label="manual" state={lanes.manual?.state} detail={lanes.manual?.detail} />
          <Lane label="graph api" state={lanes.graph_api?.state} detail={lanes.graph_api?.detail} />
          <Lane label="browser automation" state={lanes.browser_automation?.state}
                detail={lanes.browser_automation?.detail} />
        </div>
      </div>

      {plan && plan.pairs.length > 0 && (
        <div className="card" data-testid="pairing-card">
          <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap" }}>
            <h3 style={{ margin: 0 }}>
              Captions that need an image ({plan.pairs.length})
            </h3>
            {!confirmPairing && (
              <button className="btn sm" disabled={busy} onClick={() => setConfirmPairing(true)}>
                Pair with images
              </button>
            )}
          </div>
          <p className="small muted">
            Instagram cannot post a caption on its own. Pairing attaches each approved
            caption to an uncaptioned render of the same persona — the image stays a
            draft, so you approve the finished post in the queue.
          </p>

          {!confirmPairing && (
            <p className="small muted">
              {plan.available_images} more uncaptioned render
              {plan.available_images === 1 ? "" : "s"} available.
              {plan.unmatched.length > 0 && ` ${plan.unmatched.length} caption
              ${plan.unmatched.length === 1 ? "has" : "have"} no render left for its persona.`}
            </p>
          )}

          {confirmPairing && (
            <>
              <table>
                <thead><tr><th>persona</th><th>caption that will be attached</th></tr></thead>
                <tbody>
                  {plan.pairs.map((p) => (
                    <tr key={p.caption_id}>
                      <td className="mono small">{p.persona}</td>
                      <td className="small">{p.caption_preview}…</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <div className="row" style={{ marginTop: 10, gap: 8 }}>
                <button className="btn sm" disabled={busy} onClick={applyPairing}>
                  Apply pairing ({plan.pairs.length})
                </button>
                <button className="btn sm secondary" disabled={busy}
                        onClick={() => setConfirmPairing(false)}>Cancel</button>
              </div>
            </>
          )}
        </div>
      )}

      {paired && (
        <div className="card" data-testid="paired-caption-card">
          <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap" }}>
            <h3 style={{ margin: 0 }}>Paired caption preview</h3>
            <button className="btn sm secondary" onClick={() => setPaired(null)}>Close</button>
          </div>
          <p className="small muted">Image {paired.image_id.slice(0, 12)} · caption draft {paired.caption_id.slice(0, 12)}</p>
          <pre className="small" style={{ whiteSpace: "pre-wrap", background: "var(--panel-2)", padding: 10, borderRadius: 8 }}>{paired.caption}</pre>
          <button className="btn sm danger" disabled={busy} onClick={doUnpair}>Unpair — keep both items</button>
        </div>
      )}

      <div className="card">
        <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
          <h3 style={{ margin: 0 }}>Approved drafts ({items.length})</h3>
          <span className="small muted">{readyCount} ready to post · {items.length - readyCount} need attention</span>
        </div>
        <p className="small muted">Only items with an image can be prepared. The caption comes from the draft.</p>
        {error && <p className="small" style={{ color: "var(--bad)" }}>{error}</p>}
        {!error && items.length === 0 && (
          <p className="small muted">Nothing approved yet. Approve an item in the approval queue first.</p>
        )}
        {items.length > 0 && (
          <table>
            <thead>
              <tr><th>preview</th><th>persona</th><th>kind</th><th>caption</th><th>status</th><th>approved at</th><th>action</th></tr>
            </thead>
            <tbody>
              {items.map((i) => (
                <tr key={i.id} className={i.ready ? "" : "muted"}>
                  <td>
                    {i.thumb
                      ? <img className="thumb" style={{ width: 56 }} src={assetUrl(i.thumb)} alt="" />
                      : <span className="tag red">no image</span>}
                  </td>
                  <td className="mono small" style={{ whiteSpace: "nowrap" }}>{i.persona}</td>
                  <td><span className="tag">{i.kind}</span></td>
                  <td className="small">
                    <span className="cell-preview" title={i.caption_preview || ""}>
                      {i.caption_preview
                        ? previewText(i.caption_preview)
                        : (i.kind === "image" ? "caption from image draft" : "no caption")}
                    </span>
                    {i.paired_from && <span className="tag blue">paired caption</span>}
                  </td>
                  <td>
                    {i.ready
                      ? <span className="tag green">Ready to post</span>
                      : <div>
                          <span className="tag red">Blocked</span>
                          <div className="small muted" style={{ marginTop: 3 }}>{friendlyReason(i.reasons.join("; "))}</div>
                          <button className="link-btn" onClick={() => onFindItem(i.id)}>
                            Find item
                          </button>
                        </div>}
                  </td>
                  <td className="small muted" style={{ whiteSpace: "nowrap" }}>
                    {i.approved_at ? formatApprovedAt(i.approved_at) : "—"}
                  </td>
                  <td style={{ whiteSpace: "nowrap" }}>
                    <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
                      {i.paired_from && (
                        <button className="btn sm secondary" disabled={busy} onClick={() => showPaired(i.id)}>
                          Show caption / unpair
                        </button>
                      )}
                      <button className={`btn sm ${i.ready ? "" : "secondary"}`}
                              disabled={!i.ready || busy}
                              title={i.ready ? "Build the hand-off packet" : friendlyReason(i.reasons.join("; "))}
                              onClick={() => openPacket(i.id)}>
                        {i.ready ? "Build packet" : "Unavailable"}
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {packet && (
        <div className="card" data-testid="publish-packet">
          <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap" }}>
            <h3 style={{ margin: 0 }}>Hand-off packet · {packet.persona.handle || packet.persona.slug}</h3>
            <button className="btn sm secondary" onClick={() => setPacket(null)}>Close</button>
          </div>
          {packet.blocked.length > 0 && (
            <p className="small" style={{ color: "var(--bad)" }}>
              Blocked: {packet.blocked.join("; ")} — do not post this item.
            </p>
          )}

          {preview && (
            <div style={{ marginTop: 12 }}>
              <div className="sub">How it will look on Instagram</div>
              <InstagramPreview card={preview} hideReading />
            </div>
          )}

          <div className="grid cols-2" style={{ marginTop: 10 }}>
            <div>
              <img className="thumb" style={{ width: "100%", maxWidth: 320 }} src={assetUrl(packet.media.url)} alt="" />
              <div className="row" style={{ marginTop: 8, flexWrap: "wrap" }}>
                <a className="btn sm secondary" href={assetUrl(packet.media.url)}
                   download={packet.media.filename}>Download media</a>
                <span className="small muted">{packet.media.filename} · {(packet.media.bytes / 1024).toFixed(0)} kB</span>
              </div>
              <p className="small muted mono" style={{ wordBreak: "break-all" }}>
                sha256 {packet.media.sha256.slice(0, 24)}…
              </p>
              {packet.extras.map((x) => (
                <p className="small" key={x.url}>
                  <span className="tag">{x.kind}</span>{" "}
                  <a href={assetUrl(x.url)} download={x.filename}>{x.filename}</a>
                </p>
              ))}
            </div>
            <div>
              <h4 style={{ margin: "0 0 6px" }}>Caption {packet.has_disclosure
                ? <span className="tag green">AI disclosure included</span>
                : <span className="tag red">disclosure missing</span>}</h4>
              <pre className="small" style={{
                whiteSpace: "pre-wrap", background: "var(--panel-2)",
                padding: 10, borderRadius: 8, maxHeight: 220, overflow: "auto", margin: 0,
              }}>{packet.caption}</pre>
              <div className="row" style={{ marginTop: 8, gap: 8 }}>
                <button className="btn sm" onClick={async () => {
                  const ok = await copyText(packet.caption);
                  notify(ok ? "Caption copied" : "Copy failed — select the text manually");
                }}>Copy caption</button>
                <a className="btn sm secondary" href={packet.post_url} target="_blank" rel="noreferrer">
                  Open Instagram
                </a>
              </div>
            </div>
          </div>

          <h4 style={{ marginBottom: 4 }}>Steps</h4>
          <ol className="small" style={{ margin: 0, paddingLeft: 20 }}>
            {packet.steps.map((s) => <li key={s}>{s}</li>)}
          </ol>

          <h4 style={{ marginBottom: 4 }}>Record the post</h4>
          <p className="small muted" style={{ marginTop: 0 }}>
            Paste the permalink Instagram gave you. It is validated as an instagram.com
            post before it is accepted, so a typo cannot mark this item published.
          </p>
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            <input
              aria-label="post permalink"
              placeholder="https://www.instagram.com/p/…"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              style={{ minWidth: 320, flex: 1 }}
            />
            <input
              aria-label="note"
              placeholder="note (optional)"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              style={{ minWidth: 160 }}
            />
            <button className="btn sm" onClick={record} disabled={busy || !url.trim() || packet.blocked.length > 0}>
              Mark as posted
            </button>
          </div>
        </div>
      )}

      <BrowserCalibration notify={notify} />
    </>
  );
}