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

function Accounts({ personas, notify }) {
  const [rows, setRows] = useState([]);
  const [slug, setSlug] = useState(personas[0]?.slug || "");
  const [form, setForm] = useState({ ig_user_id: "", token: "", dry_run_only: true });
  const load = useCallback(async () => {
    try { setRows(await management.accounts()); } catch (e) { notify(`accounts failed: ${e.message}`); }
  }, [notify]);
  useEffect(() => { load(); }, [load]);
  const run = async (fn, ok) => {
    try { const r = await fn(); notify(`${ok}: ${JSON.stringify(r).slice(0, 160)}`); await load(); }
    catch (e) { notify(`${ok} failed: ${e.message}`); }
  };
  return (
    <>
      <div className="card">
        <h3>Connected accounts</h3>
        {rows.length === 0 && <div className="empty">No personas found.</div>}
        <table>
          <thead><tr><th>persona</th><th>IG user id</th><th>mode</th><th>scopes</th><th>status</th><th></th></tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.persona_slug}>
              <td>{r.persona_name} <span className="small muted">{r.persona_slug}</span></td>
              <td className="small">{r.ig_user_id || "—"}</td>
              <td>{r.dry_run_only ? <span className="tag green">dry-run</span> : <span className="tag red">LIVE</span>}</td>
              <td className="small">{r.scopes?.join(", ") || "—"}</td>
              <td className="small">{r.revoked_at ? <span className="tag red">revoked</span> : "active"}</td>
              <td className="row">
                <button className="btn sm secondary" onClick={() => run(() => management.verifyCredential(r.persona_slug, true), "dry-run verify")}>Verify</button>
                <button className="btn sm secondary" onClick={() => run(() => management.credentialLive(r.persona_slug, r.dry_run_only), r.dry_run_only ? "enable live" : "back to dry-run")}>{r.dry_run_only ? "Enable live" : "Use dry-run"}</button>
                <button className="btn sm danger" disabled={!r.ig_user_id} onClick={() => run(() => management.revokeCredential(r.persona_slug), "revoke")}>Revoke</button>
              </td>
            </tr>
          ))}</tbody>
        </table>
      </div>
      <div className="card" style={{ marginTop: 12 }}>
        <h3>Store a credential</h3>
        <p className="small muted">Encrypted at rest. Dry-run is the default; live publishing requires an explicit opt-in above.</p>
        <div className="grid cols-2">
          <div><label>Persona</label><select value={slug} onChange={(e) => setSlug(e.target.value)}>{personas.map((p) => <option key={p.slug} value={p.slug}>{p.display_name}</option>)}</select></div>
          <div><label>Instagram user id</label><input value={form.ig_user_id} onChange={(e) => setForm({ ...form, ig_user_id: e.target.value })} /></div>
          <div><label>Access token</label><input type="password" value={form.token} onChange={(e) => setForm({ ...form, token: e.target.value })} /></div>
          <div className="row" style={{ alignItems: "flex-end" }}>
            <label><input type="checkbox" checked={form.dry_run_only} onChange={(e) => setForm({ ...form, dry_run_only: e.target.checked })} /> dry-run only</label>
            <button className="btn ok" disabled={!form.token || !form.ig_user_id} onClick={() => run(() => management.storeCredential(slug, form), "credential stored")}>Store credential</button>
          </div>
        </div>
      </div>
    </>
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

export default function Management({ surface, personas, notify, onNavigate }) {
  switch (surface) {
    case "Persona detail": return <PersonaDetail personas={personas} notify={notify} />;
    case "Accounts": return <Accounts personas={personas} notify={notify} />;
    case "Activity": return <Activity personas={personas} notify={notify} />;
    case "Guidance": return <Guidance notify={notify} onNavigate={onNavigate} />;
    case "Playbook": return <Playbook notify={notify} />;
    case "Identity": return <Identity personas={personas} notify={notify} onNavigate={onNavigate} />;
    default: return null;
  }
}
