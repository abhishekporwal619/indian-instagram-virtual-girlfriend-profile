import React, { useCallback, useEffect, useRef, useState } from "react";
import { api, assetUrl } from "./api.js";
import Management from "./Management.jsx";
import JobMonitor from "./JobMonitor.jsx";
import ReviewDrawer from "./ReviewDrawer.jsx";
import Publish from "./Publish.jsx";

const TABS = ["Overview", "Personas", "Approval queue", "Content", "Publish", "Inbox", "Audit log",
  "System", "Blender", "Voice", "Persona detail", "Accounts", "Activity", "Guidance", "Playbook", "Identity", "Schedule", "Library"];

// Human-readable labels for backend metric keys. The API returns machine keys
// (``content_total``); rendering them raw leaks internals and truncates long
// ones on narrow cards, so every key gets a label, unit and one-line meaning.
const METRIC_META = {
  content_total: { label: "Content items", unit: "items", hint: "Everything generated in the library" },
  content_published: { label: "Published", unit: "items", hint: "Approved items marked posted — Graph API or a recorded manual post" },
  content_published_manual: { label: "Posted by hand", unit: "items", hint: "Manual posts recorded with their Instagram permalink" },
  restore_proof_age_days: { label: "Restore proof age", unit: "days", hint: "How long since the last verified restore drill" },
  content_rejected: { label: "Rejected", unit: "items", hint: "Blocked by the content gate" },
  consistency_samples: { label: "Consistency samples", unit: "items", hint: "Items carrying a face-similarity score" },
  consistency_mean: { label: "Consistency mean", digits: 3, hint: "Mean face similarity to the identity kit" },
  consistency_min: { label: "Consistency min", digits: 3, hint: "Worst face similarity in the library" },
  approval_throughput: { label: "Approvals decided", unit: "rows", hint: "Queue rows a human has decided" },
  approval_pending: { label: "Awaiting review", unit: "rows", hint: "Queue rows still awaiting a decision" },
  audit_rows: { label: "Audit rows", unit: "rows", hint: "Length of the append-only audit chain" },
  gate_rejections: { label: "Gate rejections", unit: "events", hint: "Content-policy rejections in the audit chain" },
  restore_proofs: { label: "Restore proofs", unit: "proofs", hint: "Verified restore drills on record" },
  restore_proof_age_hours: { label: "Restore proof age", unit: "hours", hint: "Age of the newest verified restore drill" },
  "safety_blocks.nsfw": { label: "Safety blocks (NSFW)", unit: "items", hint: "Images the safety filter refused" },
  "safety_blocks.pass": { label: "Safety passes", unit: "items", hint: "Images that cleared the safety filter" },
};

const metricMeta = (key) => METRIC_META[key] || {
  label: String(key || "").replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()),
  hint: "",
};

function Score({ value, threshold }) {
  if (value == null) return <span className="muted small">—</span>;
  const pass = value >= threshold;
  return (
    <span className={`score ${pass ? "pass" : "fail"}`}>
      {value.toFixed(3)} {pass ? "✓" : "✗"}
    </span>
  );
}

function Thumb({ path, alt = "", width = 64 }) {
  const [missing, setMissing] = useState(false);
  if (!path || missing) return <span className="tag red">file missing</span>;
  return (
    <img className="thumb" style={{ width }} src={assetUrl(path)} alt={alt}
         onError={() => setMissing(true)} />
  );
}

function Toast({ message, onClose }) {
  useEffect(() => {
    if (!message) return;
    const t = setTimeout(onClose, 4000);
    return () => clearTimeout(t);
  }, [message, onClose]);
  if (!message) return null;
  return <div className="toast">{message}</div>;
}

export default function App() {
  const [tab, setTab] = useState(() => {
    // Deep links: #/approval-queue, #/system … survive reload and the back button.
    const raw = decodeURIComponent((window.location.hash || "").replace(/^#\/?/, "")).toLowerCase();
    return TABS.find((t) => t.toLowerCase().replace(/\s+/g, "-") === raw) || "Overview";
  });
  const [health, setHealth] = useState(null);
  // Keep the URL in sync with the visible section (replaceState: no history spam).
  useEffect(() => {
    const slug = tab.toLowerCase().replace(/\s+/g, "-");
    if (window.location.hash !== `#/${slug}`) {
      window.history.replaceState(null, "", `#/${slug}`);
    }
  }, [tab]);

  useEffect(() => {
    const onHash = () => {
      const raw = decodeURIComponent((window.location.hash || "").replace(/^#\/?/, "")).toLowerCase();
      const found = TABS.find((t) => t.toLowerCase().replace(/\s+/g, "-") === raw);
      if (found) setTab(found);
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const [personas, setPersonas] = useState([]);
  const [queue, setQueue] = useState([]);
  const [filteredQueue, setFilteredQueue] = useState([]);
  const [content, setContent] = useState([]);
  const [metrics, setMetrics] = useState([]);
  const [audit, setAudit] = useState([]);
  const [auditVerify, setAuditVerify] = useState(null);
  const [auditFilters, setAuditFilters] = useState({
    action: "", persona: "", actor: "", since: "", until: "", limit: 200,
  });
  const [auditExporting, setAuditExporting] = useState(false);
  const [systemHealth, setSystemHealth] = useState(null);
  const [guardrails, setGuardrails] = useState(null);  // single internal-guardrail toggle
  const [systemSettings, setSystemSettings] = useState(null);
  const [systemLogs, setSystemLogs] = useState([]);
  const [logService, setLogService] = useState("");
  const [logLines, setLogLines] = useState(60);
  const [backups, setBackups] = useState([]);
  const [restoreName, setRestoreName] = useState("");
  const [restoreConfirmed, setRestoreConfirmed] = useState(false);
  const [restoreForce, setRestoreForce] = useState(false);
  const [systemBusy, setSystemBusy] = useState(false);
  const [inbox, setInbox] = useState([]);
  const [selected, setSelected] = useState(null);
  const [toast, setToast] = useState("");
  const [busy, setBusy] = useState(false);
  const [batchMode, setBatchMode] = useState(false);
  const [batchPreview, setBatchPreview] = useState(null);
  const [selectedIds, setSelectedIds] = useState([]);
  const [personaFilter, setPersonaFilter] = useState("all");
  const [showConfirmDialog, setShowConfirmDialog] = useState(false);
  const [confirmPreview, setConfirmPreview] = useState(null);
  const [showThemeDropdown, setShowThemeDropdown] = useState(false);
  const [reviewContent, setReviewContent] = useState(null);  // For ReviewDrawer
  const [activeJobId, setActiveJobId] = useState(null);  // JobMonitor focus
  const [schedules, setSchedules] = useState([]);  // NEW: schedule configurations
  const [scheduleRuns, setScheduleRuns] = useState([]);  // NEW: run history
  const [automationMode, setAutomationMode] = useState(null);  // manual | assisted
  const [schedulerCtl, setSchedulerCtl] = useState(null);  // C7 arming switch + live job state
  const [armChecked, setArmChecked] = useState(false);  // explicit checkbox before arming
  const [briefPrefill, setBriefPrefill] = useState(null);  // Phase 5: library → Studio
  const [blender, setBlender] = useState(null);  // local .blend scenes + capability
  const [blenderScene, setBlenderScene] = useState("");
  const [blenderPersona, setBlenderPersona] = useState("");
  const [blenderPrompt, setBlenderPrompt] = useState("");
  const [blenderJob, setBlenderJob] = useState(null);
  const [blenderResult, setBlenderResult] = useState(null);
  // Phase 3: local Piper TTS voiceover. Renders a WAV on this machine only.
  const [voice, setVoice] = useState(null);
  const [voiceText, setVoiceText] = useState("");
  const [voicePersona, setVoicePersona] = useState("");
  const [voiceEngine, setVoiceEngine] = useState("auto");
  // Empty means "follow the persona default from the backend".
  const [voiceLanguage, setVoiceLanguage] = useState("");
  const [voiceMood, setVoiceMood] = useState("");
  const [voiceResult, setVoiceResult] = useState(null);
  const [voiceBusy, setVoiceBusy] = useState(false);
  const [voiceClips, setVoiceClips] = useState([]);
  // Local reel assembly (ffmpeg): draft-only, never queued or published.
  const [reelVideos, setReelVideos] = useState([]);
  const [muxVideo, setMuxVideo] = useState("");
  const [muxAudio, setMuxAudio] = useState("");
  const [muxResult, setMuxResult] = useState(null);
  const [muxBusy, setMuxBusy] = useState(false);
  const [pinRequired, setPinRequired] = useState(false);
  const [pinInput, setPinInput] = useState("");
  const [pinError, setPinError] = useState("");
  const pinRequiredRef = useRef(false);

  const refresh = useCallback(async () => {
    try {
      const [h, p, q, c, m, s, mode] = await Promise.all([
        api.health(), api.personas(), api.queue(), api.content(), api.metrics(), api.schedules(),
        api.automationMode(),
      ]);
      setHealth(h);
      setPersonas(p);
      setQueue(q);
      setContent(c);
      setMetrics(m);
      setSchedules(s);  // NEW: update schedule display
      setAutomationMode(mode);
      // Keep expired rows visible but non-actionable; apply the persona filter
      // uniformly to both fresh and expired rows.
      setFilteredQueue(personaFilter === "all" ? q : q.filter((item) => item.persona_slug === personaFilter));
    } catch (e) {
      setToast(`backend unreachable: ${e.message}`);
    }
  }, [personaFilter]);

  // Decision C7: the arming switch is an operator action, so it is read and written
  // explicitly rather than inferred from the cadence cards.
  const loadSchedulerState = useCallback(async () => {
    try {
      setSchedulerCtl(await api.schedulerState());
    } catch {
      setSchedulerCtl(null);  // older backend / offline: the card degrades to "unknown"
    }
  }, []);

  const changeSchedulerArm = useCallback(async (armed) => {
    try {
      const r = await api.setSchedulerArm(armed);
      setSchedulerCtl(r);
      setArmChecked(false);
      setToast(armed
        ? `Scheduler armed — drafts every cadence slot, approval still manual (${r.armed_jobs} job(s) waiting to fire)`
        : "Scheduler disarmed — nothing runs on a timer");
      await refresh();
    } catch (e) {
      setToast(`scheduler ${armed ? "arm" : "disarm"} failed: ${e.response?.data?.detail || e.message}`);
    }
  }, [refresh]);

  const changeAutomationMode = useCallback(async (mode) => {
    try {
      await api.setAutomationMode(mode);
      setToast(`mode switched to ${mode}`);
      await refresh();
    } catch (e) {
      setToast(`mode switch failed: ${e.message}`);
    }
  }, [refresh]);

  const updateSchedule = useCallback(async (slug, body) => {
    try {
      const r = await api.updateSchedule(slug, body);
      setToast(`schedule updated for ${slug}`);
      await refresh();
    } catch (e) {
      setToast(`schedule update failed: ${e.message}`);
    }
  }, []);

  const runScheduleNow = useCallback(async () => {
    try {
      const r = await api.runSchedule();
      setToast(`run now initiated: ${r.message}`);
      await refresh();
    } catch (e) {
      setToast(`run now failed: ${e.message}`);
    }
  }, []);

  const loadScheduleRuns = useCallback(async () => {
    try {
      const runs = await api.scheduleRuns();
      setScheduleRuns(runs);
      setToast(`loaded ${runs.length} runs`);
    } catch (e) {
      setToast(`load runs failed: ${e.message}`);
    }
  }, []);

  const loadBlender = useCallback(async () => {
    try {
      const s = await api.blenderStatus();
      setBlender(s);
      setBlenderScene((prev) => prev || s.scenes?.[0]?.name || "");
      setBlenderPersona((prev) => prev || s.default_persona || "");
    } catch (e) {
      setToast(`blender status failed: ${e.message}`);
    }
  }, []);

  const renderBlender = async () => {
    if (!blenderScene || !blenderPersona) {
      setToast("select a Blender scene and a persona first");
      return;
    }
    try {
      const r = await api.blenderRender({
        scene: blenderScene,
        persona_slug: blenderPersona,
        prompt: blenderPrompt,
      });
      setBlenderJob(r.job_id);
      setBlenderResult(null);
      setToast(`Blender render queued (${r.job_id.slice(0, 8)})`);
      for (let i = 0; i < 180; i += 1) {
        const job = await api.job(r.job_id);
        if (job.status === "done" || job.status === "error") {
          setBlenderJob(job);
          if (job.status === "done") {
            setBlenderResult(job.result);
            setToast("Blender render ready in the approval queue");
          } else {
            setToast(`Blender render failed: ${job.error || "unknown error"}`);
          }
          refresh();
          return;
        }
        await new Promise((resolve) => setTimeout(resolve, 1000));
      }
      setToast("Blender render is still running; check Audit log");
    } catch (e) {
      setToast(`Blender render failed: ${e.message}`);
    }
  };

  const personaTts = voice?.persona_defaults?.[voicePersona] || { language: "en", mood: "warm" };
  const ttsLanguage = voiceLanguage || personaTts.language;
  const ttsMood = voiceMood || personaTts.mood;
  const ttsReady = voiceEngine === "kokoro"
    ? Boolean(voice?.kokoro?.available)
    : voiceEngine === "chatterbox"
      ? Boolean(voice?.expressive?.available)
      : voiceEngine === "piper"
        ? Boolean(voice?.available)
        : Boolean(voice?.kokoro?.available || voice?.expressive?.available || voice?.available);

  const loadVoice = useCallback(async () => {
    try {
      const [s, c, v] = await Promise.all([
        api.voiceStatus(), api.voiceClips(), api.voiceVideos(),
      ]);
      setVoice(s);
      setVoiceClips(c.clips || []);
      setReelVideos(v.videos || []);
      setMuxVideo((prev) => prev || v.videos?.[0]?.path || "");
      setMuxAudio((prev) => prev || c.clips?.[0]?.path || "");
    } catch (e) {
      setToast(`voice status failed: ${e.message}`);
    }
  }, []);

  const previewVoice = async () => {
    setVoiceBusy(true);
    try {
      const r = await api.voicePreview(voiceText, voicePersona || undefined, {
        engine: voiceEngine,
        language: ttsLanguage,
        mood: ttsMood,
      });
      setVoiceResult(r);
      setMuxAudio(r.path);
      setToast(`voiceover rendered locally with ${r.engine} (${r.language}/${r.mood}, ${r.duration_s?.toFixed?.(2) ?? "?"}s)`);
      loadVoice();
    } catch (e) {
      setToast(`voice render failed: ${e.response?.data?.detail || e.message}`);
    } finally {
      setVoiceBusy(false);
    }
  };

  const assembleReel = async () => {
    setMuxBusy(true);
    try {
      const r = await api.voiceMux(muxVideo, muxAudio);
      setMuxResult(r);
      setToast("reel assembled locally — nothing published");
    } catch (e) {
      setToast(`reel assembly failed: ${e.response?.data?.detail || e.message}`);
    } finally {
      setMuxBusy(false);
    }
  };

  useEffect(() => {
    const onPin = () => { setPinError("PIN rejected — enter the local studio PIN"); setPinRequired(true); };
    window.addEventListener("studio-pin-required", onPin);
    api.authStatus()
      .then((s) => {
        if (s.required && !sessionStorage.getItem("studio_pin")) { setPinRequired(true); return; }
        refresh();
        loadSchedulerState();
      })
      .catch(() => { refresh(); loadSchedulerState(); });
    const t = setInterval(() => {
      if (!pinRequiredRef.current) { refresh(); loadSchedulerState(); }
    }, 8000);
    return () => { clearInterval(t); window.removeEventListener("studio-pin-required", onPin); };
  }, [refresh, loadSchedulerState]);
  useEffect(() => { pinRequiredRef.current = pinRequired; }, [pinRequired]);

  const notify = (m) => setToast(m);
  const scoreThreshold = health?.consistency_threshold ?? 0.62;
  const currentTheme = window.__studio_theme?.current || "day";

  // Handle checkbox selection
  const handleSelect = (id, checked) => {
    if (checked) {
      setSelectedIds([...selectedIds, id]);
    } else {
      setSelectedIds(selectedIds.filter((_, i) => selectedIds[i] !== id));
    }
  };

  const handleSelectAll = () => {
    const nonExpiredIds = filteredQueue.filter(q => !q.expired).map(q => q.content_item_id);
    setSelectedIds(nonExpiredIds);
  };

  const handleSelectNone = () => {
    setSelectedIds([]);
  };

  // Batch approve/reject — the human gate is never bypassed.
  // Every batch, however small, goes through the confirmation sheet that shows
  // the exact items being decided. A 1-click approve of unread drafts is how an
  // approval queue turns into a rubber stamp.
  const handleBatchDecide = async (decision) => {
    const items = selectedIds
      .map((id) => queue.find((q) => q.content_item_id === id))
      .filter((item) => item && !item.expired);

    if (items.length === 0) {
      notify("nothing selected — pick at least one unexpired row");
      return;
    }

    setConfirmPreview({ count: items.length, decision, items });
    setShowConfirmDialog(true);
  };

  const confirmBatchDecide = async () => {
    const decision = confirmPreview?.decision;
    if (!decision) return;
    await batch(selectedIds, decision);
    setBatchMode(false);
    setSelectedIds([]);
    setConfirmPreview(null);
    setShowConfirmDialog(false);
  };

  // JobMonitor owns polling; this callback only surfaces the terminal result.
  const handleJobTerminal = useCallback((job) => {
    if (job.status === "done") {
      const result = Array.isArray(job.result)
        ? `${job.result.length} item(s)`
        : JSON.stringify(job.result ?? {}).slice(0, 120);
      setToast(`job done: ${result}`);
    } else {
      setToast(`job failed: ${job.error || "unknown error"}`);
    }
    refresh();
  }, [refresh]);

  const decide = async (id, decision) => {
    try {
      await api.decide({ content_item_id: id, decision });
      notify(`${decision}d`);
      await refresh();
      return true;
    } catch (e) {
      notify(`${decision} failed: ${e.message}`);
      return false;
    }
  };

  const generate = async (slug, kind, prompt) => {
    if (kind === "video" && !health?.feature_video) {
      notify("generate failed: video module is disabled (FEATURE_VIDEO off)");
      return;
    }
    setBusy(true);
    try {
      const { job_id } = await api.generate({ persona_slug: slug, kind, prompt });
      setActiveJobId(job_id);
      notify(`queued ${kind} for ${slug} → job ${job_id}`);
      await refresh();
    } catch (e) {
      notify(`generate failed: ${e.response?.data?.detail || e.message}`);
    } finally {
      setBusy(false);
    }
  };

  const batch = async (ids, decision) => {
    try {
      const r = await api.batch({ content_item_ids: ids, decision });
      notify(`batch ${decision}: ${r.approved?.length ?? 0} ok, ${r.errors?.length ?? 0} failed`);
      await refresh();
    } catch (e) {
      notify(`batch failed: ${e.message}`);
    }
  };

  const publish = async (id) => {
    try {
      const r = await api.publish(id);
      notify(r.mode === "dry_run" ? "dry-run: payload logged, nothing sent to Instagram" : "published live via the official Graph API");
      await refresh();
    } catch (e) {
      notify(`publish failed: ${e.message}`);
    }
  };

  const kill = async (payload) => {
    try {
      await api.killSwitch(payload);
      notify("kill switch updated");
      await refresh();
    } catch (e) {
      notify(`kill switch failed: ${e.message}`);
    }
  };

  const verifyAudit = async () => {
    const r = await api.auditVerify();
    setAuditVerify(r);
    notify(r.ok ? `audit chain OK (${r.rows} rows)` : `AUDIT CHAIN BROKEN at row ${r.first_bad_id}`);
  };

  const auditParams = useCallback(() => Object.fromEntries(
    Object.entries(auditFilters).filter(([, value]) => value !== "" && value != null),
  ), [auditFilters]);

  const loadAudit = async () => {
    setAudit(await api.audit(auditParams()));
    await verifyAudit();
  };

  const exportAudit = async (format) => {
    setAuditExporting(true);
    try {
      const blob = await api.auditExport({ ...auditParams(), format });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `audit-export.${format}`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      notify(`exported ${audit.length} ${format.toUpperCase()} rows`);
    } catch (e) {
      notify(`audit export failed: ${e.message}`);
    } finally {
      setAuditExporting(false);
    }
  };

  const exportBundle = async (ids) => {
    try {
      const { blob, headers } = await api.exportBundle(ids);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `studio-export-${Date.now()}.zip`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      notify(`bundle: ${headers["x-export-items"] ?? "?"} items, ${headers["x-export-skipped"] ?? "?"} skipped — nothing published`);
    } catch (e) {
      notify(`export failed: ${e.response?.data?.detail || e.message}`);
    }
  };

  const loadSystem = async (opts = {}) => {
    const params = {};
    if (opts.service !== undefined) params.service = opts.service === "all" ? "" : opts.service;
    if (opts.lines !== undefined) params.lines = opts.lines;
    const [h, cfg, list, logResult, gr] = await Promise.all([
      api.systemHealth(), api.systemSettings(), api.systemBackups(),
      api.systemLogs({ service: params.service || undefined, lines: opts.lines ?? logLines }),
      api.guardrails(),
    ]);
    setSystemHealth(h);
    setGuardrails(gr);
    setSystemSettings(cfg);
    setBackups(list.backups || []);
    setSystemLogs(logResult.files || []);
    if (!restoreName && list.backups?.length) setRestoreName(list.backups[0].name);
  };

  // The System panel renders "Loading system status…" until something calls
  // loadSystem(); nothing did on tab entry, so it stayed blank until Refresh.
  useEffect(() => {
    if (tab === "System" && !systemHealth && !systemBusy) {
      loadSystem().catch((e) => setToast(`system status failed: ${e.message}`));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, systemHealth, systemBusy]);

  const backupNow = async () => {
    setSystemBusy(true);
    try {
      const result = await api.systemBackup({ reason: "operator UI" });
      notify(`backup ${result.name} created`);
      await loadSystem();
    } catch (e) {
      notify(`backup failed: ${e.message}`);
    } finally {
      setSystemBusy(false);
    }
  };

  const restoreBackup = async () => {
    if (!restoreName) return notify("select a backup first");
    if (!restoreConfirmed) return notify("confirm the restore before proceeding");
    setSystemBusy(true);
    try {
      const result = await api.systemRestore({
        name: restoreName, confirm: true, force: restoreForce,
      });
      notify(`restored ${result.name}; DB sha256 ${result.db_sha256}`);
      setRestoreConfirmed(false);
      setRestoreForce(false);
      await Promise.all([loadSystem(), refresh()]);
    } catch (e) {
      notify(`restore refused: ${e.message}`);
    } finally {
      setSystemBusy(false);
    }
  };

  const loadInbox = async () => {
    setInbox(await api.inbox());
  };

  return (
    <>
      {pinRequired && (
        <div className="modal-backdrop">
          <form className="modal" onSubmit={async (e) => {
            e.preventDefault();
            try {
              await api.submitPin(pinInput);
              sessionStorage.setItem("studio_pin", pinInput);
              setPinInput(""); setPinError(""); setPinRequired(false); refresh();
            } catch { setPinError("incorrect PIN"); }
          }}>
            <h2>Local studio PIN</h2>
            <p className="small muted">A local access PIN is configured. Enter it to use the studio. Stored for this browser tab only.</p>
            <input type="password" autoFocus value={pinInput} onChange={(e) => setPinInput(e.target.value)} placeholder="PIN" aria-label="Local studio PIN" />
            {pinError && <p className="bad">{pinError}</p>}
            <button className="btn" type="submit">Unlock</button>
          </form>
        </div>
      )}
      <header className="top">
        <h1>AI Instagram Studio</h1>
        <span className={`badge ${health?.dry_run === true ? "ok" : "warn"}`}>
          {health?.dry_run === true ? "dry-run publishing"
            : health?.dry_run === false ? "LIVE publishing"
            : "publishing mode unknown"}
        </span>
        <span className={`badge ${health?.global_kill_switch ? "bad" : ""}`}>
          {health?.global_kill_switch ? "global kill ON" : "global kill off"}
        </span>
        <span className="badge">{health?.llm_model}</span>
        <div className="spacer" />
        <span className="small muted">local-only · approval-gated · openly labeled</span>
      </header>

      {/* Theme switcher */}
      <div className="theme-switcher">
        <button className="theme-toggle"
                aria-label={`Color theme: ${currentTheme}. Change theme`}
                aria-haspopup="menu"
                aria-expanded={showThemeDropdown}
                onClick={() => setShowThemeDropdown(!showThemeDropdown)}>
          🎨 {currentTheme}
          <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
            <path d="M6 1L11 6L6 11L1 6L6 1Z" fill="currentColor"/>
          </svg>
        </button>
        {showThemeDropdown && (
          <div className="theme-dropdown" role="menu" aria-label="Color themes" onClick={(e) => e.stopPropagation()}>
            <button className="theme-option" role="menuitem" onClick={() => {
              window.__studio_theme?.set("day");
              setShowThemeDropdown(false);
            }}>Day (default)</button>
            <button className="theme-option" role="menuitem" onClick={() => {
              window.__studio_theme?.set("night");
              setShowThemeDropdown(false);
            }}>Night</button>
            <button className="theme-option" role="menuitem" onClick={() => {
              window.__studio_theme?.set("glass");
              setShowThemeDropdown(false);
            }}>Glass</button>
          </div>
        )}
      </div>

      <nav className="tabs" aria-label="Studio sections">
        {TABS.map((t) => (
          <button key={t} className={tab === t ? "active" : ""}
                  aria-current={tab === t ? "page" : undefined}
                  onClick={() => {
            setTab(t);
            if (t === "Audit log") loadAudit();
            if (t === "System") loadSystem();
            if (t === "Inbox") loadInbox();
            if (t === "Blender") loadBlender();
            if (t === "Voice") loadVoice();
          }}>
            {t}
            {t === "Approval queue" && queue.filter((q) => !q.expired).length > 0 && (
              <span aria-hidden="true"> ({queue.filter((q) => !q.expired).length})</span>
            )}
          </button>
        ))}
      </nav>

      <main>
        {(["Persona detail", "Accounts", "Activity", "Guidance", "Playbook", "Identity", "Library"].includes(tab)) && (
          <Management surface={tab} personas={personas} notify={notify} onNavigate={setTab}
            onPrefill={(p) => {
              setBriefPrefill({ ...p, nonce: Date.now() });
              setTab("Overview");
              notify(`loaded brief from ${p.source}`);
            }} />
        )}
        {tab === "Overview" && (
          <>
            <div className="grid cols-4" style={{ marginBottom: 16 }}>
              {metrics.map((m) => {
                const meta = metricMeta(m.metric);
                const measured = m.value !== null && m.value !== undefined;
                const digits = meta.digits ?? 0;
                const note = [meta.hint, m.note].filter(Boolean).join(" · ");
                return (
                <div className="card" key={m.metric}>
                  <div className="sub" style={{ whiteSpace: "normal" }} title={m.metric}>{meta.label}</div>
                  <div style={{ fontSize: 22, fontWeight: 650, color: measured ? undefined : "#9ca3af" }}>
                    {measured ? Number(m.value).toFixed(digits) : "—"}
                    {measured && meta.unit ? <span className="small muted" style={{ fontWeight: 400 }}> {meta.unit}</span> : null}
                  </div>
                  {note && <div className="small muted">{note}</div>}
                </div>
                );
              })}
            </div>
            <div className="grid cols-2">
              <div className="card">
                <h3>Generate a draft</h3>
                <GenerateForm personas={personas} busy={busy} prefill={briefPrefill}
                  featureVideo={Boolean(health?.feature_video)} onGenerate={generate} />
              </div>
              <div className="card">
                <h3>Controls</h3>
                <div className="row" style={{ flexWrap: "wrap" }}>
                  <button className="btn secondary" onClick={() => kill({ global_kill: true })}>
                    Global kill ON
                  </button>
                  <button className="btn ok" onClick={() => kill({ global_kill: false })}>
                    Global kill OFF
                  </button>
                  <button className="btn secondary" onClick={refresh}>Refresh</button>
                </div>
                <p className="small muted">
                  Kill switches halt generation, scheduling and publishing for their scope. Dry-run
                  publishing is the default; live tokens are enabled per persona only.
                </p>
              </div>
            </div>
            <JobMonitor jobId={activeJobId} onTerminal={handleJobTerminal} />
          </>
        )}

        {tab === "Blender" && (
          <>
            <div className="grid cols-2">
              <div className="card">
                <h3>Blender scene</h3>
                <div className="row">
                  <label className="small">
                    Scene
                    <select value={blenderScene} onChange={(e) => setBlenderScene(e.target.value)}>
                      {(blender?.scenes || []).map((s) => (
                        <option key={s.name} value={s.name}>{s.name}</option>
                      ))}
                    </select>
                  </label>
                  <label className="small">
                    Persona
                    <select value={blenderPersona} onChange={(e) => setBlenderPersona(e.target.value)}>
                      <option value="">Choose a persona…</option>
                      {personas.map((p) => (
                        <option key={p.slug} value={p.slug}>{p.display_name}</option>
                      ))}
                    </select>
                  </label>
                </div>
                <label className="small">
                  Render brief (optional)
                  <input value={blenderPrompt} onChange={(e) => setBlenderPrompt(e.target.value)}
                         placeholder="What should this card say?" />
                </label>
                <div className="row" style={{ marginTop: 8 }}>
                  <button className="btn ok" disabled={!blender?.installed || !blenderScene || !blenderPersona}
                          onClick={renderBlender}>
                    Render draft
                  </button>
                  <button className="btn secondary" onClick={loadBlender}>Refresh scenes</button>
                </div>
                <p className="small muted">
                  {blender?.installed
                    ? `Blender detected: ${blender.version || "version unknown"}`
                    : "Blender not detected. Install it locally or set STUDIO_BLENDER_BIN, then refresh."}
                </p>
                <p className="small muted">
                  Rendered PNGs are labeled, safety-checked and added as drafts. Nothing publishes
                  without your explicit approval; there is no unattended publish.
                </p>
              </div>
              <div className="card">
                <h3>Scene preview</h3>
                {blender?.scenes?.find((s) => s.name === blenderScene)?.preview ? (
                  <img className="thumb" style={{ width: "100%", maxWidth: 320 }}
                       src={blender.scenes.find((s) => s.name === blenderScene).preview}
                       alt={`${blenderScene} preview`} />
                ) : (
                  <p className="small muted">No preview saved for this scene yet.</p>
                )}
                {typeof blenderJob === "string" ? (
                  <p className="small">Job {blenderJob.slice(0, 8)} running…</p>
                ) : blenderJob?.status ? (
                  <p className={`small ${blenderJob.status === "error" ? "tag red" : "tag green"}`}>
                    Job {blenderJob.status}
                  </p>
                ) : null}
                {blenderResult?.image && (
                  <>
                    <h4>New draft</h4>
                    <img className="thumb" style={{ width: "100%", maxWidth: 320 }}
                         src={assetUrl(blenderResult.image)} alt="Blender render draft" />
                    <p className="small muted">Now pending in the approval queue.</p>
                  </>
                )}
              </div>
            </div>
          </>
        )}

        {tab === "Voice" && (
          <>
            <div className="grid cols-2">
              <div className="card">
                <h3>Reel voiceover</h3>
                {voice?.kokoro?.available ? (
                  <p className="small">
                    Voice ready — Kokoro 82M on{" "}
                    <strong>{voice.kokoro.device || "cpu"}</strong>
                    {voice.kokoro.loaded ? " (model loaded)" : " (loads on first render)"}.
                    Warm female, {voice.kokoro_voices?.en || "af_heart"} (English) ·{" "}
                    {voice.kokoro_voices?.hi || "hf_alpha"} (Hindi), −16 LUFS.
                  </p>
                ) : voice?.expressive?.available ? (
                  <p className="small">
                    Expressive voice ready — Chatterbox multilingual v3 on{" "}
                    <strong>{voice.expressive.device || "local"}</strong>
                    {voice.expressive.loaded ? " (model loaded)" : " (loads on first render)"}.
                    Hindi, English and Hinglish.
                  </p>
                ) : (
                  <p className="small muted">
                    Kokoro unavailable{voice?.kokoro?.error ? `: ${voice.kokoro.error}` : ""}.
                    {voice?.expressive?.available
                      ? " Falling back to Chatterbox."
                      : voice?.available
                        ? ` Falling back to Piper ${voice.voice} (English only).`
                        : " Piper is also unavailable."}
                  </p>
                )}
                <div className="grid cols-2">
                  <label className="small">
                    Persona (sets the default language and mood)
                    <select value={voicePersona} onChange={(e) => {
                      setVoicePersona(e.target.value);
                      setVoiceLanguage("");
                      setVoiceMood("");
                    }}>
                      <option value="">No persona</option>
                      {personas.map((p) => (
                        <option key={p.slug} value={p.slug}>{p.display_name}</option>
                      ))}
                    </select>
                  </label>
                  <label className="small">
                    Engine
                    <select value={voiceEngine} onChange={(e) => setVoiceEngine(e.target.value)}>
                      <option value="auto">Auto — warm female when available</option>
                      <option value="kokoro">Kokoro — warm female (CPU, EN + Hindi)</option>
                      <option value="chatterbox">Chatterbox — expressive (GPU)</option>
                      <option value="piper">Piper — fast CPU (English)</option>
                    </select>
                  </label>
                  <label className="small">
                    Language
                    <select value={ttsLanguage} onChange={(e) => setVoiceLanguage(e.target.value)}>
                      <option value="en">English</option>
                      <option value="hi">Hindi (Devanagari)</option>
                      <option value="hinglish">Hinglish (mixed)</option>
                    </select>
                  </label>
                  <label className="small">
                    Mood
                    <select value={ttsMood} onChange={(e) => setVoiceMood(e.target.value)}>
                      {(voice?.moods || ["warm", "playful", "excited", "calm", "serious", "neutral"]).map((m) => (
                        <option key={m} value={m}>{m}</option>
                      ))}
                    </select>
                  </label>
                </div>
                {ttsLanguage !== "en" && voiceEngine === "piper" && (
                  <p className="small" style={{ color: "#b45309" }}>
                    Piper is English-only. Choose Auto or Chatterbox to speak Hindi/Hinglish.
                  </p>
                )}
                <label className="small">
                  Script
                  <textarea rows={7} value={voiceText} maxLength={voice?.max_chars || 1200}
                            onChange={(e) => setVoiceText(e.target.value)}
                            placeholder="Lines to speak over the reel…" />
                </label>
                <p className="small muted">
                  {voiceText.length}/{voice?.max_chars || 1200} characters
                </p>
                <div className="row">
                  <button className="btn ok" onClick={previewVoice}
                          disabled={voiceBusy || !ttsReady || !voiceText.trim()}>
                    {voiceBusy ? "Rendering…" : "Render voiceover"}
                  </button>
                  <button className="btn secondary" onClick={loadVoice}>Refresh</button>
                </div>
                <p className="small muted">
                  Runs entirely on this machine — no cloud, no upload, no network egress. The WAV
                  lands in <code>assets/audio/</code>; nothing enters the approval queue and nothing
                  is published. Publishing still needs the Graph API and your explicit approval.
                </p>
              </div>
              <div className="card">
                <h3>Render</h3>
                {voiceResult ? (
                  <>
                    <audio controls src={assetUrl(voiceResult.path)} style={{ width: "100%" }}>
                      <track kind="captions" />
                    </audio>
                    <p className="small">
                      {voiceResult.voice} · {voiceResult.engine} · {voiceResult.language} ·{" "}
                      {voiceResult.mood} · {voiceResult.duration_s?.toFixed(2)}s ·{" "}
                      {(voiceResult.size_bytes / 1024).toFixed(0)} KB · {voiceResult.chars} chars
                    </p>
                    <p className="small muted" style={{ wordBreak: "break-all" }}>
                      {voiceResult.path}
                    </p>
                  </>
                ) : (
                  <p className="small muted">No render in this session yet.</p>
                )}
                <h4>Recent clips</h4>
                {voiceClips.length === 0 ? (
                  <p className="small muted">No voiceover files on disk.</p>
                ) : (
                  <ul className="small" style={{ paddingLeft: 16 }}>
                    {voiceClips.slice(0, 12).map((c) => (
                      <li key={c.name} style={{ marginBottom: 6 }}>
                        <a href={assetUrl(c.path)} target="_blank" rel="noreferrer">{c.name}</a>
                        <span className="muted">
                          {" "}· {(c.size_bytes / 1024).toFixed(0)} KB ·{" "}
                          {new Date(c.modified_at).toLocaleString()}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          </>
        )}

        {tab === "Voice" && (
          <div className="card" style={{ marginTop: 12 }}>
            <h3>Assemble reel (local ffmpeg)</h3>
            <p className="small">
              Copy a local video draft and add the selected voiceover as AAC audio. Draft only —
              nothing is uploaded, approved, or published.
            </p>
            <div className="grid cols-2">
              <div>
                <label htmlFor="mux-video">Video draft</label>
                <select
                  id="mux-video"
                  value={muxVideo}
                  onChange={(e) => setMuxVideo(e.target.value)}
                  disabled={muxBusy || reelVideos.length === 0}
                >
                  <option value="">
                    {reelVideos.length ? "Select a video" : "No local video drafts found"}
                  </option>
                  {reelVideos.map((v) => (
                    <option key={v.path} value={v.path}>{v.name}</option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="mux-audio">Voiceover WAV</label>
                <select
                  id="mux-audio"
                  value={muxAudio}
                  onChange={(e) => setMuxAudio(e.target.value)}
                  disabled={muxBusy || voiceClips.length === 0}
                >
                  <option value="">
                    {voiceClips.length ? "Select a voiceover" : "Render a voiceover first"}
                  </option>
                  {voiceClips.map((c) => (
                    <option key={c.path} value={c.path}>{c.name}</option>
                  ))}
                </select>
              </div>
            </div>
            <div style={{ marginTop: 8 }}>
              <button
                type="button"
                onClick={assembleReel}
                disabled={muxBusy || !muxVideo || !muxAudio || voice?.mux?.available === false}
              >
                {muxBusy ? "Assembling…" : "Assemble reel MP4"}
              </button>
              {voice?.mux?.available === false && (
                <span className="small"> ffmpeg is not on PATH on this machine.</span>
              )}
            </div>
            {muxResult && (
              <div style={{ marginTop: 10 }} data-testid="reel-assembly-result">
                <video
                  controls
                  aria-label="Assembled reel preview"
                  src={muxResult.url || assetUrl(muxResult.path)}
                  style={{ maxWidth: 360, width: "100%" }}
                />
                <div className="small">
                  {muxResult.probe?.duration_s != null &&
                    `${muxResult.probe.duration_s.toFixed(2)}s · `}
                  {muxResult.probe?.audio_codec || "codec unmeasured"}
                  {" · "}{muxResult.size_bytes} B · {muxResult.message}
                </div>
              </div>
            )}
          </div>
        )}

        {tab === "Personas" && (
          <div className="grid cols-3">
            {personas.map((p) => (
              <div className="card" key={p.slug}>
                <h3>{p.display_name}</h3>
                <div className="sub">{p.account_handle}</div>
                <p className="small">{p.bio}</p>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <span className={`tag ${p.status === "active" ? "green" : "red"}`}>{p.status}</span>
                  <button
                    className="btn sm danger"
                    onClick={() => kill({ persona_slug: p.slug, kill: p.status !== "killed" })}
                  >
                    {p.status === "killed" ? "Revive" : "Kill"}
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        {tab === "Approval queue" && (
          <div className="card">
            <div className="row" style={{ justifyContent: "space-between", marginBottom: 10, flexWrap: "wrap" }}>
              <h3 style={{ margin: 0 }}>Pending review ({filteredQueue.length})</h3>
              <div className="row" style={{ flexWrap: "wrap" }}>
                <label className="small muted">Persona</label>
                <select value={personaFilter} onChange={(e) => setPersonaFilter(e.target.value)}>
                  <option value="all">all</option>
                  {personas.map((p) => <option key={p.slug} value={p.slug}>{p.display_name}</option>)}
                </select>
                <button className="btn sm secondary" onClick={handleSelectAll}>Select all</button>
                <button className="btn sm secondary" onClick={handleSelectNone}>Select none</button>
                <button className="btn sm ok" disabled={!selectedIds.length}
                        onClick={() => handleBatchDecide("approve")}>Batch approve</button>
                <button className="btn sm danger" disabled={!selectedIds.length}
                        onClick={() => handleBatchDecide("reject")}>Batch reject</button>
              </div>
            </div>
            <p className="small muted">{selectedIds.length} selected · expired rows stay visible but cannot be decided.</p>
            {filteredQueue.length === 0 && <div className="empty">Nothing awaiting review.</div>}
            <table>
              <thead>
                <tr>
                  <th><input type="checkbox" aria-label="select all nonexpired"
                        checked={filteredQueue.length > 0 && filteredQueue.filter((q) => !q.expired).every((q) => selectedIds.includes(q.content_item_id))}
                        onChange={(e) => (e.target.checked ? handleSelectAll() : handleSelectNone())} /></th>
                  <th></th><th>persona</th><th>kind</th><th>preview</th><th>consistency</th><th>disclosure</th><th>expiry</th><th></th>
                </tr>
              </thead>
              <tbody>
                {filteredQueue.map((q) => (
                  <tr key={q.queue_id}>
                    <td><input type="checkbox" aria-label={`select ${q.content_item_id}`} disabled={q.expired}
                          checked={selectedIds.includes(q.content_item_id)}
                          onChange={(e) => handleSelect(q.content_item_id, e.target.checked)} /></td>
                    <td>
                      {q.payload_path && q.kind === "image" ? (
                        <Thumb path={q.payload_path} width={64} />
                      ) : (
                        <span className="small muted">{q.kind === "caption" ? "caption — no media" : "—"}</span>
                      )}
                    </td>
                    <td className="small">{q.persona_slug || "—"}</td>
                    <td><span className="tag blue">{q.kind}</span></td>
                    <td className="small">{q.caption || <span className="muted">(image draft)</span>}</td>
                    <td><Score value={q.consistency_score} threshold={scoreThreshold} /></td>
                    <td>{q.disclosure ? <span className="tag green">AI label</span> : <span className="tag red">missing</span>}</td>
                    <td className="small">{q.expired
                      ? <span className="tag red">expired — cannot decide</span>
                      : (q.remaining_seconds != null ? `expires in ${Math.ceil(q.remaining_seconds / 86400)}d` : "—")}</td>
                    <td>
                      <div className="row">
                        <button className="btn sm ok" disabled={q.expired} onClick={() => decide(q.content_item_id, "approve")}>Approve</button>
                        <button className="btn sm danger" disabled={q.expired} onClick={() => decide(q.content_item_id, "reject")}>Reject</button>
                        <button className="btn sm secondary" onClick={() => setReviewContent(q)}>Compare</button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {tab === "Content" && (
          <div className="card">
            <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap" }}>
              <h3>All content ({content.length})</h3>
              <button className="btn sm secondary" disabled={!content.some((c) => c.status === "approved")}
                      title="Download a ZIP of approved items for manual posting. Nothing is uploaded."
                      onClick={() => exportBundle(content.filter((c) => c.status === "approved").map((c) => c.id))}>
                Export approved bundle
              </button>
            </div>
            <p className="small muted">Manual export is the supported publishing path: a ZIP of approved items with captions, labels, C2PA provenance and an audit verdict. Nothing is uploaded or auto-posted.</p>
            {health?.dry_run === true
              ? <p className="small muted">Dry-run: Publish logs a Graph API payload locally; nothing is sent to Instagram.</p>
              : health?.dry_run === false
              ? <p className="small muted">Live mode: publishing uses the official Graph API and still requires an approved item, a per-account token and a public image URL.</p>
              : null}
            <table>
              <thead>
                <tr><th>kind</th><th>status</th><th>preview</th><th>consistency</th><th>published as</th></tr>
              </thead>
              <tbody>
                {content.map((c) => (
                  <tr key={c.id}>
                    <td><span className="tag">{c.kind}</span></td>
                    <td><span className={`tag ${c.status === "published" ? "green" : c.status === "rejected" ? "red" : ""}`}>{c.status}</span>
                      {c.detail?.staging_only && <span className="tag" title="Blender scene render: staging only, not persona media (R10)">staging only</span>}</td>
                    <td className="small">{c.caption || <span className="muted">(image)</span>}</td>
                    <td><Score value={c.consistency_score} threshold={scoreThreshold} /></td>
                    <td className="mono">{c.published_as || "—"}</td>
                    <td>
                      {c.status === "approved" && (
                        <button className="btn sm secondary" title="Download this approved item as a manual export bundle" onClick={() => exportBundle([c.id])}>Export</button>
                      )}
                      {c.status === "approved" && (
                        <button className="btn sm" title={health?.dry_run === true ? "Logs a payload locally; nothing is sent" : "Publishes via the official Instagram Graph API"} onClick={() => publish(c.id)}>
                          {health?.dry_run === true ? "Dry-run publish" : "Publish"}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {tab === "Publish" && (
          <Publish notify={setToast} onChanged={() => { refresh(); }} />
        )}

        {tab === "Inbox" && (
          <div className="grid cols-2">
            {inbox.map((group) => (
              <div className="card" key={group.persona}>
                <h3>{group.persona}</h3>
                <p className="small muted">
                  Read-only moderation intake. Nothing is sent automatically; suggested replies are
                  drafts that need approval. {group.items.length ? "" : "No live token — fetch disabled in dry-run."}
                </p>
                <SuggestReply personas={personas} slug={group.persona} onDone={loadInbox} />
              </div>
            ))}
          </div>
        )}

        {tab === "Audit log" && (
          <div className="card">
            <div className="row" style={{ justifyContent: "space-between", marginBottom: 10 }}>
              <h3 style={{ margin: 0 }}>Append-only audit log</h3>
              <div className="row">
                {auditVerify && (
                  <span className={`badge ${auditVerify.ok ? "ok" : "bad"}`}>
                    chain {auditVerify.ok ? "valid" : `BROKEN at ${auditVerify.first_bad_id}`} · {auditVerify.rows} rows
                  </span>
                )}
                <button className="btn sm secondary" onClick={verifyAudit}>Verify chain</button>
              </div>
            </div>
            <div className="grid cols-3" style={{ marginBottom: 12 }}>
              <label>Action <input placeholder="generate" value={auditFilters.action}
                onChange={(e) => setAuditFilters({ ...auditFilters, action: e.target.value })} /></label>
              <label>Persona <select value={auditFilters.persona}
                onChange={(e) => setAuditFilters({ ...auditFilters, persona: e.target.value })}>
                <option value="">all personas</option>
                {personas.map((p) => <option key={p.slug} value={p.slug}>{p.display_name || p.slug}</option>)}
              </select></label>
              <label>Actor <input placeholder="user" value={auditFilters.actor}
                onChange={(e) => setAuditFilters({ ...auditFilters, actor: e.target.value })} /></label>
              <label>From <input type="datetime-local" value={auditFilters.since}
                onChange={(e) => setAuditFilters({ ...auditFilters, since: e.target.value })} /></label>
              <label>To <input type="datetime-local" value={auditFilters.until}
                onChange={(e) => setAuditFilters({ ...auditFilters, until: e.target.value })} /></label>
              <label>Max rows <input type="number" min="1" max="10000" value={auditFilters.limit}
                onChange={(e) => setAuditFilters({ ...auditFilters, limit: Number(e.target.value) })} /></label>
            </div>
            <div className="row" style={{ marginBottom: 10 }}>
              <button className="btn sm" onClick={loadAudit}>Apply filters</button>
              <button className="btn sm secondary" disabled={auditExporting}
                onClick={() => exportAudit("csv")}>Export CSV</button>
              <button className="btn sm secondary" disabled={auditExporting}
                onClick={() => exportAudit("json")}>Export JSON</button>
              <span className="small muted">{audit.length} matching rows · export downloads exactly these rows</span>
            </div>
            <table>
              <thead>
                <tr><th>#</th><th>time</th><th>actor</th><th>action</th><th>subject</th><th>payload hash</th></tr>
              </thead>
              <tbody>
                {audit.map((a) => (
                  <tr key={a.id}>
                    <td className="mono">{a.id}</td>
                    <td className="mono">{new Date(a.ts).toLocaleString()}</td>
                    <td>{a.actor}</td>
                    <td><span className="tag blue">{a.action}</span></td>
                    <td className="mono">{a.subject_type}:{String(a.subject_id || "").slice(0, 8)}</td>
                    <td className="mono">{a.payload_hash.slice(0, 12)}…</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {tab === "Schedule" && (
          <div className="card">
            <h3>Persona Schedule Configuration</h3>
            <p className="small muted">Configure posting cadence for each persona. Changes persist immediately.</p>

            <div className="card" style={{ marginTop: 12, padding: 12, border: "1px solid #e5e7eb" }}>
              <div className="row" style={{ justifyContent: "space-between" }}>
                <strong>Automatic draft generation</strong>
                <span className={`tag ${schedulerCtl?.switch_armed ? "green" : "red"}`}>
                  {schedulerCtl === null
                    ? "unknown"
                    : schedulerCtl.switch_armed ? "armed" : "disarmed"}
                </span>
              </div>
              <p className="small muted" style={{ marginTop: 6 }}>
                This is the on/off switch the cadence cards check. Armed, each active persona's
                job fires at its configured time and creates drafts only — it never publishes,
                replies or comments, and approval is still yours. Disarmed, nothing runs on a
                timer and you start every pass with "Run now".
              </p>
              {schedulerCtl && (
                <p className="small mono" style={{ marginTop: 4 }}>
                  jobs registered: {schedulerCtl.registered_jobs} · armed: {schedulerCtl.armed_jobs} ·{" "}
                  will fire: {schedulerCtl.will_fire ? "yes" : "no"} · mode: {schedulerCtl.automation_mode}
                </p>
              )}
              {schedulerCtl?.automation_mode === "manual" && schedulerCtl?.switch_armed && (
                <p className="small muted" style={{ marginTop: 4 }}>
                  Operating mode is Manual, so even an armed job is skipped at fire time.
                  Switch to Assisted above to let it run.
                </p>
              )}
              <div className="row" style={{ gap: 8, marginTop: 8, alignItems: "center" }}>
                {schedulerCtl?.switch_armed ? (
                  <button className="btn sm danger" onClick={() => changeSchedulerArm(false)}>
                    Disarm scheduler
                  </button>
                ) : (
                  <>
                    <label className="small" style={{ display: "flex", gap: 6, alignItems: "center" }}>
                      <input
                        type="checkbox"
                        checked={armChecked}
                        onChange={(e) => setArmChecked(e.target.checked)}
                        aria-label="Confirm arming the scheduler"
                      />
                      I understand drafts will be generated on a timer
                    </label>
                    <button
                      className="btn sm"
                      disabled={!armChecked || !schedulerCtl}
                      onClick={() => changeSchedulerArm(true)}
                    >
                      Arm scheduler
                    </button>
                  </>
                )}
                <button className="btn sm secondary" onClick={() => loadSchedulerState()}>Refresh</button>
              </div>
              {schedulerCtl?.global_kill_switch && (
                <p className="small muted" style={{ marginTop: 4 }}>
                  Global kill switch is on — arming is refused until it is cleared.
                </p>
              )}
            </div>

            <div className="card" style={{ marginTop: 12, padding: 12, border: "1px solid #e5e7eb" }}>
              <div className="row" style={{ justifyContent: "space-between" }}>
                <strong>Operating mode</strong>
                <span className={`tag ${automationMode?.mode === "manual" ? "blue" : "green"}`}>
                  {automationMode?.mode === "manual" ? "Manual" : "Assisted"}
                </span>
              </div>
              <p className="small muted" style={{ marginTop: 6 }}>
                Manual: nothing runs on a timer — you start every draft pass yourself, even if
                the scheduler above is armed. Assisted: an armed scheduler fires each persona's
                cadence below at its configured time. Both still need "Runs automatically" ticked
                on the persona card. In both modes you approve before anything is published.
                There is no unattended-publish mode.
              </p>
              <div className="row" style={{ gap: 8, marginTop: 8 }}>
                <button
                  className={`btn sm ${automationMode?.mode === "manual" ? "" : "secondary"}`}
                  disabled={automationMode?.mode === "manual"}
                  onClick={() => changeAutomationMode("manual")}
                >
                  Manual
                </button>
                <button
                  className={`btn sm ${automationMode?.mode === "assisted" ? "" : "secondary"}`}
                  disabled={automationMode?.mode === "assisted"}
                  onClick={() => changeAutomationMode("assisted")}
                >
                  Assisted automation
                </button>
              </div>
            </div>

            <div className="grid cols-2" style={{ marginTop: 16 }}>
              {schedules.map((s) => (
                <div className="card" key={s.slug} style={{ border: "1px solid #e5e7eb", padding: 12 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 8 }}>
                    <h4 style={{ margin: 0 }}>{s.display_name} ({s.slug})</h4>
                    <div style={{ display: "flex", gap: 8 }}>
                      <button 
                        className={`btn sm ${s.enabled ? "ok" : "danger"}`}
                        onClick={() => updateSchedule(s.slug, { enabled: !s.enabled })}
                      >
                        {s.enabled ? "Enabled" : "Disabled"}
                      </button>
                    </div>
                  </div>
                  
                  <div style={{ marginTop: 12 }}>
                    <label>Cadence:</label>
                    <div className="row" style={{ marginTop: 4 }}>
                      <span className="small muted">Every:</span>
                      <select 
                        value={s.every_days} 
                        onChange={(e) => updateSchedule(s.slug, { every_days: parseInt(e.target.value) })}
                        style={{ marginLeft: 8, width: 80 }}
                      >
                        <option value={1}>daily</option>
                        <option value={2}>every 2 days</option>
                        <option value={3}>every 3 days</option>
                        <option value={7}>weekly</option>
                      </select>
                    </div>
                  </div>
                  
                  <div style={{ marginTop: 8 }}>
                    <label>Time:</label>
                    <input
                      type="time"
                      value={s.time}
                      onChange={(e) => updateSchedule(s.slug, { time: e.target.value })}
                      style={{ marginLeft: 8, width: 120 }}
                    />
                  </div>
                  
                  <div style={{ marginTop: 8 }}>
                    <label>Status:</label>
                    <span className={`tag ${s.enabled ? "green" : "red"}`}>
                      {s.enabled ? "Active" : "Inactive"}
                    </span>
                  </div>
                  
                  <div style={{ marginTop: 8 }}>
                    <label>Next scheduled run:</label>
                    <span className="small mono">{s.next_run || "none — job not armed"}</span>
                    {!s.next_run && s.projected_slot && (
                      <div className="small muted">
                        cadence slot would be {s.projected_slot} once the job is armed
                      </div>
                    )}
                  </div>

                  <div style={{ marginTop: 8 }}>
                    <label>Runs automatically:</label>
                    <span className={`tag ${s.will_run_automatically ? "green" : "red"}`}>
                      {s.will_run_automatically
                        ? "yes"
                        : `no${s.blocked_by?.length ? ` — ${s.blocked_by.join(", ")}` : ""}`}
                    </span>
                  </div>
                </div>
              ))}
            </div>
            
            <div style={{ marginTop: 16, padding: "12px", background: "#f9fafb", borderRadius: 6 }}>
              <strong>Run History</strong>
              <button 
                className="btn sm secondary" 
                style={{ marginTop: 8, float: "right" }}
                onClick={() => loadScheduleRuns()}
              >
                Refresh
              </button>
              <table style={{ marginTop: 8, fontSize: 13 }}>
                <thead>
                  <tr>
                    <th>Time</th>
                    <th>Trigger</th>
                    <th>Items</th>
                    <th>Status</th>
                    <th>Error</th>
                  </tr>
                </thead>
                <tbody>
                  {scheduleRuns.length === 0 ? (
                    <tr><td colSpan={5} className="muted">No runs yet</td></tr>
                  ) : (
                    scheduleRuns.slice(0, 10).map((run) => (
                      <tr key={run.id}>
                        <td>{run.started_at ? new Date(run.started_at).toLocaleString() : "—"}</td>
                        <td><span className="tag blue">{run.trigger}</span></td>
                        <td>{run.items_created || 0}</td>
                        <td>{run.ok ? <span className="tag green">ok</span> : <span className="tag red">error</span>}</td>
                        <td className="small muted">{run.error || "—"}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
            
            <div style={{ marginTop: 16 }}>
              <button 
                className="btn" 
                onClick={() => runScheduleNow()}
                style={{ width: "100%" }}
              >
                ▶ Run now (drafts only)
              </button>
              <p className="small muted">
                Trigger a scheduler pass immediately. Creates draft items only — never publishes.
              </p>
            </div>
            
          </div>
        )}
        {tab === "System" && (
          <div className="card">
            <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>
              <h3 style={{ margin: 0 }}>System / diagnostics</h3>
              <div className="row">
                <button className="btn sm secondary" onClick={() => loadSystem()} disabled={systemBusy}>Refresh</button>
                <button className="btn sm" onClick={backupNow} disabled={systemBusy}>Backup now</button>
              </div>
            </div>

            {!systemHealth ? (
              <p className="muted">Loading system status…</p>
            ) : (
              <>
                <div className="grid">
                  {Object.entries(systemHealth.services || {}).map(([name, svc]) => (
                    <div key={name} style={{ padding: 12, background: "#f9fafb", borderRadius: 6 }}>
                      <div className="row" style={{ justifyContent: "space-between" }}>
                        <strong>{name}</strong>
                        <span className={`tag ${svc.status === "ok" ? "green" : svc.status === "degraded" ? "amber" : "red"}`}>
                          {svc.status || "unknown"}{svc.code ? ` ${svc.code}` : ""}
                        </span>
                      </div>
                      <div className="small mono muted" style={{ marginTop: 6 }}>{svc.endpoint}</div>
                      {svc.status === "degraded" && (
                        <div className="small muted">reachable, but {svc.path || "the probe route"} did not answer as expected</div>
                      )}
                      {svc.db && <div className="small muted">DB: {svc.db}</div>}
                    </div>
                  ))}
                </div>

                <div className="row" style={{ gap: 16, marginTop: 14, flexWrap: "wrap" }}>
                  <span className={`tag ${systemHealth.all_ok ? "green" : systemHealth.healthy ? "amber" : "red"}`}>
                    {systemHealth.all_ok ? "all services ok" : systemHealth.healthy
                      ? `degraded: ${(systemHealth.degraded || []).join(", ") || "partial"}`
                      : "unhealthy"}
                  </span>
                  <span className="small">DB: {systemHealth.db?.ok ? "ok" : "error"} ({systemHealth.db?.database})</span>
                  <span className="small">Disk free: {systemHealth.disk?.free_gb} / {systemHealth.disk?.total_gb} GB</span>
                  <span className="small">GPU: {systemHealth.gpu?.name || "none"} · free {systemHealth.gpu?.free_mib ?? "n/a"} MiB</span>
                  <span className="small">ffmpeg: {systemHealth.ffmpeg?.available ? "available" : "missing"}</span>
                  <span className="small">
                    Scheduler: {systemHealth.scheduler?.running ? "thread up" : "stopped"} ·{" "}
                    {systemHealth.scheduler?.armed_jobs ?? 0} of {systemHealth.scheduler?.registered_jobs ?? 0} jobs armed
                    {systemHealth.scheduler?.will_fire ? "" : " — nothing will fire"}
                  </span>
                  <span className="small">
                    Job worker: {systemHealth.worker?.alive ? `running (${systemHealth.worker?.queued_approx ?? 0} queued)` : "not running — queued jobs will not progress"}
                  </span>
                  <div className="card" style={{ padding: 12, border: "1px solid #e5e7eb", width: "100%" }}>
                    <div className="row" style={{ justifyContent: "space-between" }}>
                      <strong>Internal guardrails</strong>
                      <span className={`tag ${guardrails?.enabled ? "green" : "red"}`}>
                        {guardrails?.enabled ? "ON" : "OFF"}
                      </span>
                    </div>
                    <p className="small muted" style={{ marginTop: 6 }}>
                      Owner toggle for content policy only. OFF bypasses:{" "}
                      {(guardrails?.bypassed?.length
                        ? guardrails.bypassed
                        : guardrails?.overridable || ["content gate", "approval queue"]
                      ).join(", ")}
                      . Always on:{" "}
                      {(guardrails?.always_on || ["safety filter", "AI label", "kill switch"]).join(
                        ", ",
                      )}
                      . Official Graph API, explicit publish and no-auto-approve remain in force.
                    </p>
                    <button
                      className={`btn sm ${guardrails?.enabled ? "secondary" : "danger"}`}
                      disabled={systemBusy}
                      onClick={async () => {
                        setSystemBusy(true);
                        try {
                          const next = !guardrails.enabled;
                          const state = await api.setGuardrails(next);
                          setGuardrails(state);
                          notify(`guardrails ${next ? "enabled" : "disabled — content gate and approval queue bypassed"}`);
                          await refresh();
                        } catch (e) {
                          notify(`guardrail switch failed: ${e.message}`);
                        } finally {
                          setSystemBusy(false);
                        }
                      }}
                    >
                      {guardrails?.enabled ? "Disable content-policy guardrails" : "Enable guardrails"}
                    </button>
                  </div>

                  <button
                    className={`btn sm ${systemHealth.global_kill_switch ? "danger" : "secondary"}`}
                    onClick={async () => {
                      await api.killSwitch({ enabled: !systemHealth.global_kill_switch });
                      notify(`global kill switch ${systemHealth.global_kill_switch ? "disabled" : "enabled"}`);
                      await loadSystem();
                    }}
                  >
                    {systemHealth.global_kill_switch ? "Resume generations" : "Pause all generations"}
                  </button>
                </div>

                {systemSettings && (
                  <div className="small muted" style={{ marginTop: 10 }}>
                    Config: dry_run={String(systemSettings.dry_run)} · model={systemSettings.llm_model} ·
                    threshold={systemSettings.consistency_threshold} · retries={systemSettings.max_retries} ·
                    llm_timeout={systemSettings.timeouts_s?.llm}s · comfy_timeout={systemSettings.timeouts_s?.comfy}s ·
                    database={systemSettings.storage?.database} · content={systemSettings.storage?.content_dir}
                  </div>
                )}

                <div style={{ marginTop: 18 }}>
                  <div className="row" style={{ justifyContent: "space-between" }}>
                    <strong>Logs (redacted)</strong>
                    <div className="row">
                      <select value={logService} onChange={(e) => {
                        setLogService(e.target.value);
                        loadSystem({ service: e.target.value || "all", lines: logLines });
                      }}>
                        <option value="">all services</option>
                        {systemLogs.map((f) => <option key={f.service} value={f.service}>{f.service}</option>)}
                      </select>
                      <select value={logLines} onChange={(e) => {
                        const n = Number(e.target.value);
                        setLogLines(n);
                        loadSystem({ service: logService || "all", lines: n });
                      }}>
                        <option value={25}>25</option><option value={60}>60</option><option value={200}>200</option>
                      </select>
                    </div>
                  </div>
                  <pre className="mono" style={{ background: "#f9fafb", padding: 10, borderRadius: 6, maxHeight: 220, overflow: "auto" }}>
                    {systemLogs.length === 0 ? "no logs" : systemLogs.map((f) =>
                      `[${f.service}]\n${f.lines.join("\n")}`
                    ).join("\n\n")}
                  </pre>
                </div>

                <div style={{ marginTop: 18 }}>
                  <strong>Backups</strong>
                  <table style={{ marginTop: 8 }}>
                    <thead><tr><th>Name</th><th>Created</th><th>Reason</th><th>Size</th></tr></thead>
                    <tbody>
                      {backups.length === 0 ? (
                        <tr><td colSpan={4} className="muted">No backups yet</td></tr>
                      ) : backups.map((b) => (
                        <tr key={b.name}>
                          <td className="mono small">{b.name}</td>
                          <td className="small">{b.created_at || "—"}</td>
                          <td className="small muted">{b.reason || "—"}</td>
                          <td className="small">{Math.round((b.bytes || 0) / 1024)} KB</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <div className="row" style={{ marginTop: 10, flexWrap: "wrap", gap: 8 }}>
                    <select value={restoreName} onChange={(e) => setRestoreName(e.target.value)}>
                      <option value="">select backup…</option>
                      {backups.map((b) => <option key={b.name} value={b.name}>{b.name}</option>)}
                    </select>
                    <label className="small">
                      <input type="checkbox" checked={restoreConfirmed} onChange={(e) => setRestoreConfirmed(e.target.checked)} /> I understand this overwrites the live DB
                    </label>
                    <label className="small">
                      <input type="checkbox" checked={restoreForce} onChange={(e) => setRestoreForce(e.target.checked)} /> force (allow newer data loss)
                    </label>
                    <button className="btn sm danger" onClick={restoreBackup} disabled={systemBusy || !restoreName || !restoreConfirmed}>
                      Restore
                    </button>
                  </div>
                </div>
              </>
            )}
          </div>
        )}

      </main>

      {selected && (
        <div className="modal-backdrop" onClick={() => setSelected(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <h3>Reference comparison</h3>
            <div className="compare">
              <div>
                <div className="sub">Canonical reference</div>
                <img src={assetUrl(`personas/${personas.find((p) => p.id === selected.persona_id)?.slug || ""}/reference/neutral.png`)}
                     alt="reference" onError={(e) => (e.currentTarget.style.display = "none")} />
              </div>
              <div>
                <div className="sub">Candidate</div>
                <Thumb path={selected.payload_path} width={256} alt="candidate" />
                <p><Score value={selected.consistency_score} threshold={scoreThreshold} /></p>
              </div>
            </div>
            <div className="row" style={{ justifyContent: "flex-end", marginTop: 12 }}>
              <button className="btn secondary" onClick={() => setSelected(null)}>Close</button>
            </div>
          </div>
        </div>
      )}

      {showConfirmDialog && confirmPreview && (
        <div className="modal-backdrop" onClick={() => setShowConfirmDialog(false)}>
          <div className="modal" role="dialog" aria-modal="true"
               aria-label={`Confirm batch ${confirmPreview.decision}`}
               onClick={(e) => e.stopPropagation()}>
            <h3>Confirm batch {confirmPreview.decision}</h3>
            <p>
              About to <strong>{confirmPreview.decision}</strong> {confirmPreview.count} item(s) for:{" "}
              {[...new Set(confirmPreview.items.map((i) => i.persona_slug))].join(", ")}.
              {" "}Approval is your signature — check every row below.
            </p>
            <div className="grid" style={{ maxHeight: "45vh", overflow: "auto", marginTop: 8 }}>
              {confirmPreview.items.map((i) => (
                <div className="row" key={i.content_item_id} style={{ gap: 10, alignItems: "flex-start", padding: 8, border: "1px solid #e5e7eb", borderRadius: 8 }}>
                  {i.kind === "image" && i.payload_path
                    ? <Thumb path={i.payload_path} width={56} />
                    : <span className="small muted" style={{ minWidth: 56 }}>{i.kind}</span>}
                  <div style={{ minWidth: 0 }}>
                    <div className="small"><strong>{i.persona_slug}</strong> · {i.kind} · {i.status}</div>
                    <div className="small muted" style={{ whiteSpace: "normal" }}>
                      {(i.caption || "(no caption)").slice(0, 120)}
                    </div>
                  </div>
                </div>
              ))}
            </div>
            <div className="row" style={{ justifyContent: "flex-end", marginTop: 12 }}>
              <button className="btn secondary" onClick={() => setShowConfirmDialog(false)}>Cancel</button>
              <button className={`btn ${confirmPreview.decision === "reject" ? "secondary" : "ok"}`}
                      onClick={confirmBatchDecide}>
                Confirm {confirmPreview.decision} ({confirmPreview.count})
              </button>
            </div>
          </div>
        </div>
      )}

      <Toast message={toast} onClose={() => setToast("")} />
      {reviewContent && <ReviewDrawer content={reviewContent} onClose={() => setReviewContent(null)} onDecide={(id, action) => action === "edit" ? refresh() : decide(id, action)} />}
    </>
  );
}

function GenerateForm({ personas, busy, featureVideo, onGenerate, prefill }) {
  const [slug, setSlug] = useState(personas[0]?.slug || "");
  const [kind, setKind] = useState("image");
  // Personas load asynchronously; seed the selection once they arrive.
  useEffect(() => {
    if (!slug && personas.length) setSlug(personas[0].slug);
  }, [personas, slug]);
  const [prompt, setPrompt] = useState("");
  // Phase 5: selecting a library brief preloads the Studio form immediately.
  useEffect(() => {
    if (!prefill) return;
    if (prefill.slug) setSlug(prefill.slug);
    setPrompt(prefill.prompt);
  }, [prefill]);
  return (
    <div>
      <label>Persona</label>
      <select value={slug} onChange={(e) => setSlug(e.target.value)}>
        {personas.map((p) => <option key={p.slug} value={p.slug}>{p.display_name}</option>)}
      </select>
      <label>Kind</label>
      <select value={kind} onChange={(e) => setKind(e.target.value)}>
        <option value="image">image</option>
        <option value="caption">caption</option>
        <option value="story">story</option>
        <option value="reply">reply (draft)</option>
        <option value="video" disabled={!featureVideo}>
          {featureVideo ? "video (AI-generated)" : "video (disabled: FEATURE_VIDEO off)"}
        </option>
      </select>
      <label>Brief (optional)</label>
      <textarea rows={3} value={prompt} onChange={(e) => setPrompt(e.target.value)}
                placeholder="e.g. the 6 am market run, a rejected sketch, a quiet monologue" />
      <div style={{ marginTop: 12 }}>
        <button className="btn" disabled={busy || !slug || (kind === "video" && !featureVideo)}
          onClick={() => onGenerate(slug, kind, prompt)}>
          {busy ? "Queuing…" : "Generate draft"}
        </button>
        {!featureVideo && (
          <span className="small muted">Video is additive and off by default (D2 / FEATURE_VIDEO).</span>
        )}
      </div>
    </div>
  );
}

function SuggestReply({ slug, onDone }) {
  const [text, setText] = useState("");
  const [msg, setMsg] = useState("");
  const submit = async () => {
    try {
      const r = await api.suggestReply(slug, text);
      setMsg(`draft created: ${r.draft.slice(0, 80)}…`);
      setText("");
      onDone?.();
    } catch (e) {
      setMsg(`failed: ${e.message}`);
    }
  };
  return (
    <div>
      <label>Paste an inbound comment (untrusted data)</label>
      <textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} />
      <div style={{ marginTop: 8 }}>
        <button className="btn sm" onClick={submit} disabled={!text}>Draft a reply</button>
      </div>
      {msg && <p className="small muted">{msg}</p>}
    </div>
  );
}
