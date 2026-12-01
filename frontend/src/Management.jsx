import React, { useCallback, useEffect, useState } from "react";
import { api, management } from "./api.js";

const asText = (v) => (typeof v === "string" ? v : JSON.stringify(v ?? {}, null, 2));

const slugify = (s) => s.toLowerCase().trim().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");

const errText = (e) => {
  const d = e?.response?.data?.detail;
  if (Array.isArray(d)) return d.map((x) => x.msg || JSON.stringify(x)).join("; ");
  return d || e?.message || "request failed";
};

const emptyPersona = { display_name: "", slug: "", account_handle: "", disclosure_line: "", bio: "", age_band: "23-30" };

function PersonaDetail({ personas, notify }) {
  const [slug, setSlug] = useState(personas[0]?.slug || "");
  const [detail, setDetail] = useState(null);
  const [edit, setEdit] = useState(false);
  const [form, setForm] = useState({});
  const [busy, setBusy] = useState(false);
  const [options, setOptions] = useState(personas);
  const [showNew, setShowNew] = useState(personas.length === 0);
  const [newForm, setNewForm] = useState(emptyPersona);
  const [slugDirty, setSlugDirty] = useState(false);
  const [newError, setNewError] = useState("");

  useEffect(() => {
    setOptions(personas);
    if (!slug && personas.length) setSlug(personas[0].slug);
  }, [personas, slug]);

  const submitNew = async () => {
    setNewError("");
    if (!newForm.display_name.trim()) return setNewError("Display name is required.");
    if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(newForm.slug))
      return setNewError("Slug must use lowercase letters, numbers and hyphens only.");
    if (!newForm.account_handle.trim()) return setNewError("Instagram handle is required.");
    if (!newForm.disclosure_line.trim()) return setNewError("Disclosure line is required (H3).");
    if (!newForm.bio.includes(newForm.disclosure_line))
      return setNewError("Bio must contain the disclosure line (H3).");
    setBusy(true);
    try {
      const created = await management.createPersona(newForm);
      setOptions(await api.personas());
      setSlug(created.slug);
      setShowNew(false);
      setNewForm(emptyPersona);
      setSlugDirty(false);
      notify(`persona created: ${created.slug}`);
    } catch (e) { setNewError(errText(e)); }
    finally { setBusy(false); }
  };

  const load = useCallback(async () => {
    if (!slug) return;
    try {
      const d = await management.personaDetail(slug);
      setDetail(d);
      setForm({
        bio: d.bio, disclosure_line: d.disclosure_line, locale: d.locale,
        occupation: d.occupation, aesthetic: d.aesthetic,
        languages: asText(d.languages), personality: asText(d.personality), cadence: asText(d.cadence),
      });
    } catch (e) { notify(`persona detail failed: ${e.message}`); }
  }, [slug, notify]);

  useEffect(() => { load(); }, [load]);

  const save = async () => {
    if (!form.bio?.includes(form.disclosure_line)) {
      notify("bio must contain the disclosure line (H3)");
      return;
    }
    const parse = (s) => { try { return JSON.parse(s); } catch { return s; } };
    setBusy(true);
    try {
      await management.updatePersona(slug, {
        bio: form.bio, disclosure_line: form.disclosure_line, locale: form.locale,
        occupation: form.occupation, aesthetic: form.aesthetic,
        languages: parse(form.languages), personality: parse(form.personality), cadence: parse(form.cadence),
      });
      notify("persona updated");
      setEdit(false);
      await load();
    } catch (e) { notify(`update failed: ${e.message}`); }
    finally { setBusy(false); }
  };

  const setNewField = (k, v) => setNewForm((f) => ({ ...f, [k]: v }));
  const newPersonaCard = (
    <div className="card" style={{ marginTop: 12 }}>
      <h3>New persona</h3>
      <p className="small muted">Disclosure is mandatory (H3). The slug is derived from the name but editable.</p>
      {newError && <div className="small" role="alert" style={{ color: "#b42318", marginBottom: 8 }}>{newError}</div>}
      <div className="grid cols-2">
        <div>
          <label>Display name</label>
          <input value={newForm.display_name} onChange={(e) => {
            const v = e.target.value;
            setNewForm((f) => ({ ...f, display_name: v, slug: slugDirty ? f.slug : slugify(v) }));
          }} />
        </div>
        <div>
          <label>Slug</label>
          <input value={newForm.slug} onChange={(e) => { setSlugDirty(true); setNewField("slug", e.target.value); }} />
        </div>
        <div>
          <label>Instagram handle</label>
          <input value={newForm.account_handle} placeholder="@handle" onChange={(e) => setNewField("account_handle", e.target.value)} />
        </div>
        <div>
          <label>Disclosure line</label>
          <input value={newForm.disclosure_line} onChange={(e) => setNewField("disclosure_line", e.target.value)} />
        </div>
        <div style={{ gridColumn: "span 2" }}>
          <label>Bio (must include the disclosure line)</label>
          <textarea rows={3} value={newForm.bio} onChange={(e) => setNewField("bio", e.target.value)} />
        </div>
        <div className="small muted">Age band: 23–30 (fixed)</div>
      </div>
      <div className="row" style={{ marginTop: 10 }}>
        <button className="btn ok" disabled={busy} onClick={submitNew}>Create persona</button>
        <button className="btn sm secondary" onClick={() => { setShowNew(false); setNewError(""); }}>Close</button>
      </div>
    </div>
  );

  if (!detail) return (
    <div>
      <div className="empty">No persona detail available. Use the form below to create one.</div>
      {showNew && newPersonaCard}
    </div>
  );
  const stats = [
    ["drafts", detail.drafts_count], ["approved", detail.approved_count],
    ["scheduled", detail.scheduled_count], ["published", detail.published_count],
    ["rejected", detail.rejected_count],
    ["consistency mean", detail.consistency_mean?.toFixed(3) ?? "—"],
    ["consistency min", detail.consistency_min?.toFixed(3) ?? "—"],
    ["last draft", detail.last_draft_at ? detail.last_draft_at.slice(0, 16) : "—"],
    ["last publish", detail.last_published_at ? detail.last_published_at.slice(0, 16) : "—"],
    ["last reject", detail.last_rejected_at ? detail.last_rejected_at.slice(0, 16) : "—"],
  ];
  return (
    <>
    <div className="card">
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap" }}>
        <div className="row">
          <label>Persona</label>
          <select value={slug} onChange={(e) => { setSlug(e.target.value); setEdit(false); }}>
            {options.map((p) => <option key={p.slug} value={p.slug}>{p.display_name}</option>)}
          </select>
        </div>
        <div className="row">
          <button className="btn sm secondary" onClick={() => { setShowNew(!showNew); setNewError(""); }}>
            {showNew ? "Cancel new" : "New persona"}
          </button>
          <button className="btn sm" onClick={() => setEdit(!edit)}>{edit ? "Cancel" : "Edit persona"}</button>
        </div>
      </div>
      <h3>{detail.display_name} <span className="tag blue">{detail.slug}</span> <span className="tag">{detail.status}</span></h3>
      <p className="small muted">{detail.account_handle} · {detail.occupation} · {detail.locale}</p>
      {!edit ? (
        <>
          <p className="small">{detail.bio}</p>
          <p className="small"><b>Disclosure:</b> {detail.disclosure_line}</p>
          <p className="small muted">Kit v{detail.kit_version} · {detail.kit_status} · {detail.kit_model_hash || "no hash"}</p>
          <p className="small muted">Credential: {detail.credential_exists ? (detail.credential_dry_run_only ? "dry-run only" : "LIVE") : "none"}{detail.credential_revoked_at ? " (revoked)" : ""}</p>
          <div className="grid cols-4">
            {stats.map(([k, v]) => (
              <div key={k} className="card"><div className="sub">{k}</div><div style={{ fontSize: 18 }}>{v}</div></div>
            ))}
          </div>
          <details className="small" style={{ marginTop: 12 }}>
            <summary>Personality · languages · aesthetic · cadence</summary>
            <pre>{[detail.personality, detail.languages, detail.aesthetic, detail.cadence].map(asText).join("\n")}</pre>
          </details>
        </>
      ) : (
        <div className="grid cols-2">
          {["bio", "disclosure_line", "locale", "occupation", "aesthetic"].map((k) => (
            <div key={k}><label>{k}</label><textarea rows={k === "bio" ? 3 : 1} value={form[k] || ""} onChange={(e) => setForm({ ...form, [k]: e.target.value })} /></div>
          ))}
          {["languages", "personality", "cadence"].map((k) => (
            <div key={k}><label>{k} (JSON)</label><textarea rows={3} value={form[k] || ""} onChange={(e) => setForm({ ...form, [k]: e.target.value })} /></div>
          ))}
          <div className="row"><button className="btn ok" disabled={busy} onClick={save}>Save persona</button></div>
        </div>
      )}
    </div>
    {showNew && newPersonaCard}
    </>
  );
}

// Presentational account card: exported so the "no secrets in the DOM" and
// explicit-confirmation guarantees are testable without a browser (SSR markup).
export function AccountCard({
  row,
  busy = false,
  confirmAction = null,
  historyOpen = false,
  history = [],
  onVerify,
  onMode,
  onRevoke,
  onAskConfirm,
  onCancelConfirm,
  onToggleHistory,
}) {
  const key = row.persona_slug;
  const confirmRevoke = confirmAction === `${key}:revoke`;
  const confirmMode = confirmAction === `${key}:mode`;
  const modeLabel = row.live ? "live" : "dry-run";
  const hasCredential = Boolean(row.has_credential) && !row.revoked;
  const canLive = hasCredential && Boolean(row.verified);
  return (
    <div className="card">
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap" }}>
        <h3 style={{ margin: 0 }}>
          {row.persona_name} <span className="tag blue">{row.persona_slug}</span>
          {row.persona_handle ? <span className="small muted"> {row.persona_handle}</span> : null}
        </h3>
        <div className="row">
          {row.connected ? <span className="tag green">connected</span> : <span className="tag">not connected</span>}
          {row.revoked ? <span className="tag red">revoked</span> : null}
          <span className={row.live ? "tag red" : "tag green"}>{modeLabel}</span>
          {row.verified ? <span className="tag green">verified</span> : null}
        </div>
      </div>
      <div className="grid cols-4" style={{ marginTop: 10 }}>
        <div className="small"><span className="muted">IG user id</span><br />{hasCredential ? (row.ig_user_id || "—") : "—"}</div>
        <div className="small"><span className="muted">Scopes</span><br />{hasCredential ? (row.scope_mask || "—") : "—"}</div>
        <div className="small"><span className="muted">Owner</span><br />{hasCredential ? (row.owner || "—") : "—"}</div>
        <div className="small"><span className="muted">Token age</span><br />{hasCredential && row.token_age_days != null ? `${row.token_age_days} day(s)` : "—"}</div>
      </div>
      {row.revoked ? (
        <p className="small" style={{ color: "var(--warn)", margin: "8px 0" }}>
          Previous credential (revoked). Stored identifier, scopes and token age are hidden; store a new credential to reconnect.
        </p>
      ) : !row.has_credential ? (
        <p className="small muted" style={{ margin: "8px 0" }}>No credential stored for this persona. Live actions are unavailable until one is stored and verified.</p>
      ) : null}
      <p className="small muted" style={{ margin: "8px 0" }}>
        Last verify: {row.last_verify_result || "never verified"}
        {row.last_verify_at ? ` · ${row.last_verify_at}` : ""}
        {row.created_at ? ` · stored ${row.created_at}` : ""}
      </p>
      <div className="row" style={{ flexWrap: "wrap" }}>
        {hasCredential ? (
          <>
            <button className="btn sm secondary" disabled={busy} onClick={() => onVerify?.(row)}>
              Verify credential
            </button>
            <button className="btn sm secondary" disabled={busy || !canLive} onClick={() => onMode?.(row)}
              title={!canLive ? "Verify this credential before enabling live mode" : undefined}>
              {row.live ? "Switch to dry-run" : "Enable live mode"}
            </button>
            <button className="btn sm danger" disabled={busy} onClick={() => onAskConfirm?.(`${key}:revoke`)}>
              Revoke credential
            </button>
          </>
        ) : null}
        <button className="btn sm secondary" onClick={() => onToggleHistory?.(row)}>
          {historyOpen ? "Hide publish history" : "Publish history"}
        </button>
      </div>
      {confirmRevoke ? (
        <div className="card" role="alertdialog" aria-label={`Confirm revoke for ${key}`} style={{ marginTop: 10, borderColor: "var(--bad)" }}>
          <p className="small">
            Confirm revoke for @{row.persona_handle || key}? This disables publishing until a new credential is stored.
          </p>
          <div className="row">
            <button className="btn sm secondary" disabled={busy} onClick={() => onCancelConfirm?.()}>Cancel</button>
            <button className="btn sm danger" disabled={busy} onClick={() => onRevoke?.(row)}>Confirm revoke</button>
          </div>
        </div>
      ) : null}
      {confirmMode ? (
        <div className="card" role="alertdialog" aria-label={`Confirm mode change for ${key}`} style={{ marginTop: 10 }}>
          <p className="small">
            Confirm {row.live ? "dry-run" : "live"} mode for @{row.persona_handle || key}?
            {row.live ? " Live API calls stop." : " Publishing will use the official Graph API after explicit approval."}
          </p>
          <div className="row">
            <button className="btn sm secondary" disabled={busy} onClick={() => onCancelConfirm?.()}>Cancel</button>
            <button className="btn sm" disabled={busy} onClick={() => onMode?.(row, true)}>Confirm mode change</button>
          </div>
        </div>
      ) : null}
      {historyOpen ? (
        <div style={{ marginTop: 10 }}>
          {history.length === 0 ? <div className="empty small">No publish attempts recorded yet.</div> : (
            <table>
              <thead><tr><th>when</th><th>mode</th><th>sent</th><th>status</th><th>published as</th><th>result</th></tr></thead>
              <tbody>{history.map((h) => (
                <tr key={h.id ?? `${h.ts}-${h.content_item_id}`}>
                  <td className="small">{h.ts}</td>
                  <td className="small">{h.mode === "live" ? <span className="tag red">live</span> : <span className="tag green">dry-run</span>}</td>
                  <td className="small">{h.sent ? "yes" : "no"}</td>
                  <td className="small">{h.status || "—"}</td>
                  <td className="small">{h.published_as || "—"}</td>
                  <td className="small">{h.error || (h.caption || "").slice(0, 60) || "—"}</td>
                </tr>
              ))}</tbody>
            </table>
          )}
        </div>
      ) : null}
    </div>
  );
}

const jsonFetch = async (path, options) => {
  const res = await fetch(path, options);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.detail || `${res.status} ${res.statusText}`);
  return body;
};

function Accounts({ personas, notify }) {
  const [rows, setRows] = useState([]);
  const [slug, setSlug] = useState(personas[0]?.slug || "");
  const [form, setForm] = useState({ ig_user_id: "", token: "", dry_run_only: true });
  const [busy, setBusy] = useState(false);
  const [confirmAction, setConfirmAction] = useState(null);
  const [historyOpen, setHistoryOpen] = useState(null);
  const [history, setHistory] = useState({});

  const load = useCallback(async () => {
    try { setRows(await management.accounts()); }
    catch (e) { notify(`accounts failed: ${e.message}`); }
  }, [notify]);
  useEffect(() => { load(); }, [load]);

  const verify = async (row) => {
    setBusy(true);
    try {
      const r = await management.verifyCredential(row.persona_slug, true);
      notify(`verify ${row.persona_slug}: ${r.result || r.note || "ok"}`);
      await load();
    } catch (e) { notify(`verify ${row.persona_slug} failed: ${e.message}`); }
    finally { setBusy(false); }
  };

  const changeMode = async (row, confirmed = false) => {
    if (!confirmed) { setConfirmAction(`${row.persona_slug}:mode`); return; }
    setBusy(true);
    try {
      await management.credentialLive(row.persona_slug, !row.live);
      notify(`${row.persona_slug}: ${row.live ? "dry-run" : "live"} mode enabled`);
      setConfirmAction(null);
      await load();
    } catch (e) { notify(`mode change failed: ${e.message}`); }
    finally { setBusy(false); }
  };

  const revoke = async (row) => {
    setBusy(true);
    try {
      await jsonFetch(`/api/accounts/${encodeURIComponent(row.persona_slug)}/revoke`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ confirm: true }),
      });
      notify(`${row.persona_slug}: credential revoked`);
      setConfirmAction(null);
      await load();
    } catch (e) { notify(`revoke failed: ${e.message}`); }
    finally { setBusy(false); }
  };

  const toggleHistory = async (row) => {
    const key = row.persona_slug;
    if (historyOpen === key) { setHistoryOpen(null); return; }
    setHistoryOpen(key);
    if (history[key]) return;
    try {
      const items = await jsonFetch(`/api/accounts/${encodeURIComponent(key)}/publish-history?limit=50`);
      setHistory((h) => ({ ...h, [key]: items }));
    } catch (e) { notify(`publish history failed: ${e.message}`); }
  };

  const store = async () => {
    setBusy(true);
    try {
      await management.storeCredential(slug, form);
      notify(`credential stored for ${slug}`);
      setForm({ ig_user_id: "", token: "", dry_run_only: true }); // never keep the token in the DOM
      await load();
    } catch (e) { notify(`credential store failed: ${e.message}`); }
    finally { setBusy(false); }
  };

  return (
    <>
      <div className="grid cols-2">
        {rows.length === 0 && <div className="empty">No personas found.</div>}
        {rows.map((r) => (
          <AccountCard
            key={r.persona_slug}
            row={r}
            busy={busy}
            confirmAction={confirmAction}
            historyOpen={historyOpen === r.persona_slug}
            history={history[r.persona_slug] || []}
            onVerify={verify}
            onMode={changeMode}
            onRevoke={revoke}
            onAskConfirm={setConfirmAction}
            onCancelConfirm={() => setConfirmAction(null)}
            onToggleHistory={toggleHistory}
          />
        ))}
      </div>
      <div className="card" style={{ marginTop: 12 }}>
        <h3>Store a credential</h3>
        <p className="small muted">Encrypted at rest. Dry-run is the default; live publishing requires an explicit opt-in above. Never automate instagram.com — publishing uses the official Graph API only.</p>
        <div className="grid cols-2">
          <div><label>Persona</label><select value={slug} onChange={(e) => setSlug(e.target.value)}>{personas.map((p) => <option key={p.slug} value={p.slug}>{p.display_name}</option>)}</select></div>
          <div><label>Instagram user id</label><input value={form.ig_user_id} onChange={(e) => setForm({ ...form, ig_user_id: e.target.value })} /></div>
          <div><label>Access token</label><input type="password" value={form.token} onChange={(e) => setForm({ ...form, token: e.target.value })} /></div>
          <div className="row" style={{ alignItems: "flex-end" }}>
            <label><input type="checkbox" checked={form.dry_run_only} onChange={(e) => setForm({ ...form, dry_run_only: e.target.checked })} /> dry-run only</label>
            <button className="btn ok" disabled={busy || !form.token || !form.ig_user_id} onClick={store}>Store credential</button>
          </div>
        </div>
      </div>
    </>
  );
}

function Library({ personas, notify, onPrefill }) {
  const [rows, setRows] = useState([]);
  const [kind, setKind] = useState("all");
  const [personaSlug, setPersonaSlug] = useState("all");
  const [selectedKey, setSelectedKey] = useState(null);
  const [entry, setEntry] = useState(null);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [briefIndex, setBriefIndex] = useState({});

  const load = useCallback(async () => {
    try {
      const params = {};
      if (kind !== "all") params.kind = kind;
      if (personaSlug !== "all") params.persona_slug = personaSlug;
      setRows(await management.library(params));
    } catch (e) { notify(`library load failed: ${e.message}`); }
  }, [kind, personaSlug, notify]);
  useEffect(() => { load(); }, [load]);

  const open = useCallback(async (key) => {
    setBusy(true);
    try {
      const file = await management.libraryFile(key);
      setEntry(file);
      setSelectedKey(key);
      setDraft(file.content);
    } catch (e) { notify(`library read failed: ${e.message}`); }
    finally { setBusy(false); }
  }, [notify]);

  const save = async () => {
    if (!selectedKey) return;
    setBusy(true);
    try {
      const saved = await management.librarySave(selectedKey, draft);
      setEntry(saved);
      setDraft(saved.content);
      notify(`saved ${selectedKey} (audit ${saved.sha256.slice(0, 8)})`);
      await load();
    } catch (e) { notify(`library save failed: ${e.message}`); }
    finally { setBusy(false); }
  };

  const prefill = (brief, index = 0) => {
    if (!entry) return;
    const slug = entry.persona_slug || personas[0]?.slug || "";
    const prompt = entry.kind === "calendars"
      ? `Calendar slot for ${slug || entry.title}: ${brief}`
      : `Library brief from ${entry.key} — ${entry.title}\n${brief}`;
    setBriefIndex((m) => ({ ...m, [entry.key]: index }));
    onPrefill({ slug, prompt, source: entry.key });
  };

  const shown = rows.filter((r) => (kind === "all" || r.kind === kind) &&
    (personaSlug === "all" || r.persona_slug === personaSlug));
  return (
    <div className="grid cols-2">
      <div className="card">
        <h3>Content library</h3>
        <p className="small muted">Voices, prompt packs and calendars are DB-backed mirrors of the files in <code>content/</code>. Edits are audited with an old→new hash and mirrored to disk for the next generation.</p>
        <div className="row" style={{ flexWrap: "wrap", marginBottom: 10 }}>
          <label className="small muted">Tree</label>
          <select value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="all">all</option><option value="voices">voices</option>
            <option value="prompts">prompts</option><option value="calendars">calendars</option>
          </select>
          <label className="small muted">Persona</label>
          <select value={personaSlug} onChange={(e) => setPersonaSlug(e.target.value)}>
            <option value="all">all</option>
            {personas.map((p) => <option key={p.slug} value={p.slug}>{p.display_name}</option>)}
          </select>
        </div>
        {shown.length === 0 && <div className="empty">No library files match this filter.</div>}
        <table>
          <thead><tr><th>tree</th><th>file</th><th>feeds</th><th></th></tr></thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.key}>
                <td><span className="tag blue">{r.kind}</span></td>
                <td className="small">{r.key}<div className="muted">{r.title}</div></td>
                <td className="small">{r.persona_slug || "all"} / {r.scene || "shared"}</td>
                <td><button className="btn sm secondary" disabled={busy}
                  onClick={() => open(r.key)}>Open</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="card">
        <h3>{entry ? entry.key : "Select a file"}</h3>
        {entry ? (
          <>
            <p className="small muted">Feeds {entry.persona_slug || "all personas"} · {entry.scene} · updated by {entry.updated_by} at {entry.updated_at}. SHA-256 {entry.sha256.slice(0, 12)}…</p>
            <label>Edit text</label>
            <textarea rows={16} style={{ width: "100%" }} value={draft}
                      onChange={(e) => setDraft(e.target.value)} />
            <div className="row" style={{ marginTop: 10 }}>
              <button className="btn ok" disabled={busy || draft === entry.content}
                      onClick={save}>Save edit</button>
            </div>
            <h4 style={{ marginTop: 16 }}>Studio prefill</h4>
            {entry.briefs?.length ? (
              <>
                <select value={briefIndex[entry.key] || 0}
                        onChange={(e) => setBriefIndex((m) => ({ ...m, [entry.key]: Number(e.target.value) }))}>
                  {entry.briefs.map((b, i) => <option key={i} value={i}>{b.slice(0, 110)}</option>)}
                </select>
                <div className="row" style={{ marginTop: 8 }}>
                  <button className="btn sm" onClick={() => prefill(entry.briefs[briefIndex[entry.key] || 0])}>
                    Use in Studio
                  </button>
                </div>
              </>
            ) : <p className="small muted">No briefs available.</p>}
          </>
        ) : <div className="empty">Open a file from the tree to read or edit it.</div>}
      </div>
    </div>
  );
}

function Activity({ personas, notify }) {
  const [rows, setRows] = useState([]);
  const [persona, setPersona] = useState("all");
  const load = useCallback(async () => {
    try {
      setRows(await management.activity(100, persona === "all" ? undefined : persona));
    } catch (e) { notify(`activity failed: ${e.message}`); }
  }, [persona, notify]);
  useEffect(() => { load(); }, [load]);
  return (
    <div className="card">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h3>Activity ({rows.length})</h3>
        <div className="row"><label>Persona</label><select value={persona} onChange={(e) => setPersona(e.target.value)}>
          <option value="all">all</option>{personas.map((p) => <option key={p.slug} value={p.slug}>{p.display_name}</option>)}
        </select></div>
      </div>
      {rows.length === 0 && <div className="empty">No audit rows yet.</div>}
      <table>
        <thead><tr><th>time</th><th>actor</th><th>action</th><th>persona</th><th>subject</th><th>hash</th></tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={r.id}>
            <td className="small">{r.ts?.slice(0, 19).replace("T", " ")}</td>
            <td className="small">{r.actor}</td>
            <td><span className="tag blue">{r.action}</span></td>
            <td className="small">{r.persona_name || "—"}</td>
            <td className="small">{r.subject_type}: {String(r.subject_id).slice(0, 12)}</td>
            <td className="small muted">{String(r.payload_hash || "").slice(0, 10)}</td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

function Guidance({ notify, onNavigate }) {
  const [rows, setRows] = useState([]);
  const load = useCallback(async () => {
    try { setRows(await management.guidance()); } catch (e) { notify(`guidance failed: ${e.message}`); }
  }, [notify]);
  useEffect(() => { load(); }, [load]);
  const act = async (item) => {
    const a = item.action || {};
    try {
      if (a.kind === "credential_store") { onNavigate("Accounts"); return; }
      if (a.kind === "publish") { onNavigate("Approval queue"); return; }
      if (a.kind === "startup") {
        const h = await api.health();
        notify(`scheduler ${h.scheduler?.running ? "running" : "not running"} · ${h.scheduler?.jobs?.length || 0} jobs`);
        return;
      }
      if (a.kind === "caption") {
        await api.generate({ persona_slug: a.persona_slug, kind: "caption", prompt: "" });
        notify("caption regeneration queued");
        return;
      }
      notify(`no action wired for ${a.kind || "unknown"}`);
    } catch (e) { notify(`action failed: ${e.message}`); }
  };
  return (
    <div className="card">
      <h3>Guidance ({rows.length})</h3>
      {rows.length === 0 && <div className="empty">No recommendations.</div>}
      {rows.map((g, i) => (
        <div key={i} className="row" style={{ justifyContent: "space-between", padding: "8px 0", borderBottom: "1px solid var(--border)" }}>
          <div>
            <span className={`tag ${g.level === "warn" ? "red" : g.level === "action" ? "blue" : "green"}`}>{g.level}</span>{" "}
            <b>{g.title}</b> <span className="small muted">{g.scope}</span>
            <div className="small">{g.detail}</div>
            {g.count && <div className="small muted">Duplicates grouped: {g.count} items</div>}
          </div>
          {g.action?.label && <button className="btn sm" onClick={() => act(g)}>{g.action.label}</button>}
        </div>
      ))}
    </div>
  );
}

function Playbook({ notify }) {
  const [rows, setRows] = useState([]);
  useEffect(() => {
    management.playbook().then(setRows).catch((e) => notify(`playbook failed: ${e.message}`));
  }, [notify]);
  return (
    <div className="card">
      <h3>Industry playbook ({rows.length})</h3>
      {rows.map((p, i) => (
        <div key={i} style={{ padding: "10px 0", borderBottom: "1px solid var(--border)" }}>
          <div className="row"><b>{p.title}</b><span className={`tag ${p.status === "implemented" ? "green" : "blue"}`}>{p.status}</span></div>
          <div className="small">{p.summary}</div>
          <div className="small muted">{p.recommendation}</div>
          <a className="small" href={p.citation} target="_blank" rel="noreferrer">{p.citation}</a>
        </div>
      ))}
    </div>
  );
}

function Identity({ personas, notify, onNavigate }) {
  const [kits, setKits] = useState([]);
  const [selectedKit, setSelectedKit] = useState(null);
  const [loading, setLoading] = useState(false);
  const [jobs, setJobs] = useState([]);

  const loadKits = useCallback(async () => {
    try {
      const data = await management.listIdentityKits();
      setKits(data);
    } catch (e) { notify(`identity kits failed: ${e.message}`); }
  }, [notify]);

  useEffect(() => { loadKits(); }, [loadKits]);

  const runMatrix = async (kitId) => {
    try {
      setLoading(true);
      const result = await management.runIdentityKitMatrix(kitId);
      notify(`matrix queued for ${kitId}: ${result.job_count} jobs`);
      setJobs(result.job_ids || []);
    } catch (e) { notify(`matrix run failed: ${e.message}`); }
    finally { setLoading(false); }
  };

  return (
    <div className="card">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <h3>Identity Kits</h3>
        <span className="small muted">View and run generation matrices for persona identity kits</span>
      </div>
      
      {kits.length === 0 ? (
        <div className="empty">No identity kits found. Kits are created when personas are seeded.</div>
      ) : (
        <table style={{ width: "100%" }}>
          <thead>
            <tr>
              <th>Persona</th>
              <th>Kit Version</th>
              <th>Canonical refs</th>
              <th>Identity matrix</th>
              <th>Status</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {kits.map((kit) => (
              <tr key={kit.id}>
                <td>
                  {kit.persona_name} <br />
                  <span className="small muted">{kit.persona_slug}</span>
                </td>
                <td>v{kit.version}</td>
                <td>
                  {(kit.canonical_refs?.views || []).length > 0
                    ? <span className="small">{kit.canonical_refs.views.length} sheets</span>
                    : <span className="small muted">none — images will be unscored</span>}
                </td>
                <td>
                                  {kit.matrix?.status === "ok"
                                    ? <>
                                        {kit.matrix.model_hash_verified ? (
                                          <span className={`tag ${kit.matrix.matrix_pass ? "green" : "blue"}`}>
                                            {kit.matrix.passed}/{kit.matrix.shots} {kit.matrix.matrix_pass ? "certified" : "uncertified"}
                                          </span>
                                        ) : (
                                          <span className="tag orange">
                                            {kit.matrix.passed}/{kit.matrix.shots} matrix certified · not pinned to a checkpoint
                                          </span>
                                        )}
                                        <div className="small muted">{kit.matrix.embedder}{kit.matrix.missing_files?.length ? ` · ${kit.matrix.missing_files.length} shots missing` : ""}</div>
                                        {!kit.matrix.model_hash_verified && (
                                          <div className="small" style={{ color: "var(--warn)" }}>
                                            {kit.matrix.reason || "model hash missing — certification not pinned to a model"}
                                          </div>
                                        )}
                                      </>
                                    : <span className="small muted">no scores on disk</span>}
                                </td>
                <td>
                  <span className={`tag ${kit.status === "active" ? "green" : "blue"}`}>{kit.status}</span>
                </td>
                <td className="row">
                  <button 
                    className="btn sm" 
                    onClick={() => runMatrix(kit.id)} 
                    disabled={loading}
                  >
                    Run matrix
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {jobs.length > 0 && (
        <div className="card" style={{ marginTop: 16 }}>
          <h3>Matrix Jobs ({jobs.length})</h3>
          <table>
            <thead>
              <tr>
                <th>Job ID</th>
                <th>Status</th>
                <th>View Path</th>
              </tr>
            </thead>
            <tbody>
              {jobs.map((jobId, i) => (
                <tr key={i}>
                  <td className="small muted">{String(jobId).slice(0, 12)}</td>
                  <td><span className="tag green">queued</span></td>
                  <td className="small muted">—</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export default function Management({ surface, personas, notify, onNavigate, onPrefill }) {
  switch (surface) {
    case "Persona detail": return <PersonaDetail personas={personas} notify={notify} />;
    case "Accounts": return <Accounts personas={personas} notify={notify} />;
    case "Activity": return <Activity personas={personas} notify={notify} />;
    case "Guidance": return <Guidance notify={notify} onNavigate={onNavigate} />;
    case "Playbook": return <Playbook notify={notify} />;
    case "Identity": return <Identity personas={personas} notify={notify} onNavigate={onNavigate} />;
    case "Library": return <Library personas={personas} notify={notify} onPrefill={onPrefill} />;
    default: return null;
  }
}
