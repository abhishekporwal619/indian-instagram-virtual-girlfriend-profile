import React, { useCallback, useEffect, useRef, useState } from "react";
import { api, assetUrl } from "./api.js";
import Management from "./Management.jsx";
import JobMonitor from "./JobMonitor.jsx";
import ReviewDrawer from "./ReviewDrawer.jsx";
import Publish from "./Publish.jsx";
import FeedbackCapture from "./FeedbackCapture.jsx";

// The studio has 18 sections. A flat tab strip made them hard to scan, so the
// navigation is grouped by what the operator is trying to do. The flat list is
// derived from the groups so deep links and tests keep working against one source.
const NAV_GROUPS = [
  { label: "Workspace", items: [
    { name: "Overview", icon: "grid" },
    { name: "Approval queue", icon: "check" },
    { name: "Content", icon: "layers" },
    { name: "Publish", icon: "send" },
    { name: "Feedback", icon: "spark" },
    { name: "Inbox", icon: "inbox" },
    { name: "Library", icon: "book" },
  ] },
  { label: "Create", items: [
    { name: "Personas", icon: "users" },
    { name: "Persona detail", icon: "user" },
    { name: "Blender", icon: "camera" },
    { name: "Voice", icon: "mic" },
    { name: "Schedule", icon: "calendar" },
  ] },
  { label: "Manage", collapsible: true, items: [
    { name: "Accounts", icon: "key" },
    { name: "Activity", icon: "activity" },
    { name: "Guidance", icon: "compass" },
    { name: "Playbook", icon: "shield" },
    { name: "Identity", icon: "badge" },
  ] },
  { label: "System", collapsible: true, items: [
    { name: "Audit log", icon: "history" },
    { name: "System", icon: "sliders" },
  ] },
];
const TABS = NAV_GROUPS.flatMap((group) => group.items.map((item) => item.name));

const ICONS = {
  grid: <><rect x="3" y="3" width="7" height="7" rx="1.6" /><rect x="14" y="3" width="7" height="7" rx="1.6" /><rect x="3" y="14" width="7" height="7" rx="1.6" /><rect x="14" y="14" width="7" height="7" rx="1.6" /></>,
  check: <><path d="M20 6 9 17l-5-5" /></>,
  layers: <><path d="m12 3 9 5-9 5-9-5 9-5Z" /><path d="m3 13 9 5 9-5" /></>,
  send: <><path d="m21 3-9 18-2.5-7.5L2 11l19-8Z" /></>,
  inbox: <><path d="M4 5h16l2 8v6H2v-6l2-8Z" /><path d="M2 13h6l2 3h4l2-3h6" /></>,
  book: <><path d="M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3V4Z" /><path d="M5 17a3 3 0 0 1 3-3h11" /></>,
  users: <><circle cx="9" cy="8" r="3" /><path d="M3 20a6 6 0 0 1 12 0" /><path d="M16 5a3 3 0 0 1 0 6" /><path d="M17 14a5 5 0 0 1 4 5" /></>,
  user: <><circle cx="12" cy="8" r="4" /><path d="M4 21a8 8 0 0 1 16 0" /></>,
  camera: <><rect x="3" y="6" width="18" height="14" rx="3" /><circle cx="12" cy="13" r="4" /><path d="M8 6 9.5 3h5L16 6" /></>,
  mic: <><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" /></>,
  calendar: <><rect x="3" y="5" width="18" height="16" rx="3" /><path d="M8 3v4M16 3v4M3 10h18" /></>,
  key: <><circle cx="8" cy="15" r="4" /><path d="m11 12 9-9 2 2-2 2 2 2-3 3-2-2-2 2" /></>,
  activity: <><path d="M3 12h4l3 8 4-16 3 8h4" /></>,
  compass: <><circle cx="12" cy="12" r="9" /><path d="m15.5 8.5-2 5-5 2 2-5 5-2Z" /></>,
  shield: <><path d="M12 3 4 6v6c0 5 3.5 8.3 8 9 4.5-.7 8-4 8-9V6l-8-3Z" /><path d="m9 12 2 2 4-4" /></>,
  badge: <><circle cx="12" cy="9" r="6" /><path d="m8 14-1 7 5-3 5 3-1-7" /></>,
  history: <><path d="M3 12a9 9 0 1 0 3-6.7L3 8" /><path d="M3 3v5h5" /><path d="M12 7v5l4 2" /></>,
  sliders: <><path d="M4 7h10M18 7h2M4 17h2M10 17h10" /><circle cx="16" cy="7" r="2" /><circle cx="8" cy="17" r="2" /></>,
  spark: <><path d="m12 3 1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3Z" /><path d="m19 16 .8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8L19 16Z" /></>,
  bell: <><path d="M18 9a6 6 0 0 0-12 0c0 6-2 7-2 7h16s-2-1-2-7" /><path d="M10 20a2 2 0 0 0 4 0" /></>,
  arrow: <><path d="M5 12h14M13 6l6 6-6 6" /></>,
  menu: <><path d="M4 7h16M4 12h16M4 17h16" /></>,
  close: <><path d="M6 6l12 12M18 6 6 18" /></>,
  chevron: <><path d="m6 9 6 6 6-6" /></>,
};

function Icon({ name, size = 18, className = "" }) {
  return (
    <svg className={className} viewBox="0 0 24 24" width={size} height={size}
         fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"
         strokeLinejoin="round" aria-hidden="true" focusable="false">
      {ICONS[name] || ICONS.grid}
    </svg>
  );
}

// Human-readable labels for backend metric keys. The API returns machine keys
// (``content_total``); rendering them raw leaks internals and truncates long
// ones on narrow cards, so every key gets a label, unit and one-line meaning.
const METRIC_META = {
  content_total: { label: "Content items", unit: "items", hint: "Everything generated in the library" },
  content_published: { label: "Published", unit: "posts", hint: "Approved items marked posted — Graph API or a recorded manual post" },
  content_published_manual: { label: "Posted by hand", unit: "items", hint: "Manual posts recorded with their Instagram permalink" },
  restore_proof_age_days: { label: "Restore proof age", unit: "days", hint: "How long since the last verified restore drill" },
  content_rejected: { label: "Rejected", unit: "items", hint: "Blocked by the content gate" },
  consistency_samples: { label: "Consistency samples", unit: "items", hint: "Items carrying a face-similarity score" },
  consistency_mean: { label: "Consistency mean", digits: 3, hint: "Mean face similarity to the identity kit" },
  consistency_min: { label: "Consistency min", digits: 3, hint: "Worst face similarity in the library" },
  approval_throughput: { label: "Approvals decided", unit: "rows", hint: "Queue rows a human has decided" },
  approval_pending: { label: "Awaiting review", unit: "drafts", hint: "Queue rows still awaiting a decision" },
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

// ISO strings are precise but unreadable in a schedule card. Show a local date
// and time, with the raw value available on hover for anyone who needs it.
function formatWhen(value) {
  if (!value) return "Not scheduled";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Not scheduled";
  const local = new Intl.DateTimeFormat(undefined, {
    day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit",
  }).format(date);
  return `${local} local`;
}

const THEME_LABELS = { day: "Light", night: "Dark", glass: "Glass" };
const themeLabel = (value) => THEME_LABELS[value] || value || "Light";

// CSS line-clamp cuts mid-word; cut on a word boundary instead so previews
// read like excerpts. The full caption stays in the title attribute.
function previewText(value, limit = 92) {
  const text = (value || "").trim();
  return text.length <= limit ? text : `${text.slice(0, limit).replace(/\s+\S*$/, "")}…`;
}

function Toast({ message, onClose }) {
  useEffect(() => {
    if (!message) return;
    const t = setTimeout(onClose, 4000);
    return () => clearTimeout(t);
  }, [message, onClose]);
  if (!message) return null;
  return (
    <div className="toast" role="status" aria-live="polite">
      <Icon name="spark" size={15} />
      <span>{message}</span>
    </div>
  );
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
  const [reloadToken, setReloadToken] = useState(0);
  const [busy, setBusy] = useState(false);
  const [batchMode, setBatchMode] = useState(false);
  const [batchPreview, setBatchPreview] = useState(null);
  const [selectedIds, setSelectedIds] = useState([]);
  const [personaFilter, setPersonaFilter] = useState("all");
  const [contentQuery, setContentQuery] = useState("");
  const [contentStatus, setContentStatus] = useState("all");
  const [contentLimit, setContentLimit] = useState(25);
  const [savedSchedule, setSavedSchedule] = useState("");
  const navRef = useRef(null);
  const menuButtonRef = useRef(null);
  const savedTimerRef = useRef(null);
  const [showConfirmDialog, setShowConfirmDialog] = useState(false);
  const [confirmPreview, setConfirmPreview] = useState(null);
  const [showThemeDropdown, setShowThemeDropdown] = useState(false);
  const [theme, setTheme] = useState(() => window.__studio_theme?.current || "day");
  const [sectionQuery, setSectionQuery] = useState("");
  const [navOpen, setNavOpen] = useState(false);
  // Secondary sections stay folded so the sidebar opens with the work surface, not settings.
  const [closedGroups, setClosedGroups] = useState({ Manage: true, System: true });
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

  // The mobile drawer is modal: Escape closes it and Tab stays inside it.
  useEffect(() => {
    if (!navOpen) return;
    const nav = navRef.current;
    if (!nav) return;
    const focusable = () => [...nav.querySelectorAll("button:not([disabled]), input, select, textarea, [href]")];
    focusable()[0]?.focus();
    const onKey = (e) => {
      if (e.key === "Escape") {
        e.preventDefault();
        setNavOpen(false);
        menuButtonRef.current?.focus();
      } else if (e.key === "Tab") {
        const items = focusable();
        if (!items.length) return;
        const first = items[0];
        const last = items[items.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [navOpen]);

  const refresh = useCallback(async () => {
    try {
      const [h, p, q, c, m, s, mode, runs] = await Promise.all([
        api.health(), api.personas(), api.queue(), api.content(), api.metrics(), api.schedules(),
        api.automationMode(), api.scheduleRuns(),
      ]);
      setHealth(h);
      setPersonas(p);
      setQueue(q);
      setContent(c);
      setMetrics(m);
      setSchedules(s);  // NEW: update schedule display
      setScheduleRuns(Array.isArray(runs) ? runs : []);
      setAutomationMode(mode);
      // Keep expired rows visible but non-actionable; apply the persona filter
      // uniformly to both fresh and expired rows.
      setFilteredQueue(personaFilter === "all" ? q : q.filter((item) => item.persona_slug === personaFilter));
      setReloadToken((n) => n + 1);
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
        ? "Automatic drafts turned on. You still approve every item."
        : "Automatic drafts turned off — nothing runs on a timer");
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
      await api.updateSchedule(slug, body);
      setToast(`Saved schedule for ${slug}`);
      setSavedSchedule(slug);
      if (savedTimerRef.current) clearTimeout(savedTimerRef.current);
      savedTimerRef.current = setTimeout(() => setSavedSchedule(""), 2500);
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
  const ttsReady = voiceEngine === "indicf5"
    ? Boolean(voice?.indicf5?.available)
    : voiceEngine === "kokoro"
      ? Boolean(voice?.kokoro?.available)
      : voiceEngine === "chatterbox"
        ? Boolean(voice?.expressive?.available)
        : voiceEngine === "piper"
          ? Boolean(voice?.available)
          : Boolean(voice?.indicf5?.available || voice?.kokoro?.available
              || voice?.expressive?.available || voice?.available);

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
  const pendingCount = queue.filter((q) => !q.expired).length;
  const actionableCount = filteredQueue.filter((q) => !q.expired).length;

  // Content is a library, not a feed: filter first, then show a short page of
  // rows so captions stay readable instead of becoming a wall of text.
  const contentNeedle = contentQuery.trim().toLowerCase();
  const visibleContent = content.filter((c) =>
    (contentStatus === "all" || c.status === contentStatus) &&
    (!contentNeedle || `${c.caption || ""} ${c.kind || ""} ${c.id || ""}`.toLowerCase().includes(contentNeedle))
  );
  const shownContent = visibleContent.slice(0, contentLimit);
  const hasPublished = visibleContent.some((c) => c.published_as);

  // The dashboard is a decision surface, not a metrics dump. Lead with the four
  // numbers an operator acts on; everything else lives behind "More numbers".
  const PRIMARY_METRIC_KEYS = ["content_total", "content_published", "content_published_manual", "content_rejected", "drafts"];
  const primaryMetrics = [];
  for (const key of PRIMARY_METRIC_KEYS) {
    const found = metrics.find((m) => m.metric === key);
    if (found && !primaryMetrics.includes(found)) primaryMetrics.push(found);
  }
  for (const m of metrics) {
    if (primaryMetrics.length >= 4) break;
    if (!primaryMetrics.includes(m)) primaryMetrics.push(m);
  }
  const secondaryMetrics = metrics.filter((m) => !primaryMetrics.includes(m));

  // A small, computed "what now?" panel is the difference between a dashboard
  // that shows numbers and one that tells the operator what to do next.
  const focusItems = [];
  if (pendingCount > 0) {
    focusItems.push({ tone: "accent", icon: "check",
      title: `${pendingCount} draft${pendingCount === 1 ? "" : "s"} waiting for your review`,
      body: "Read the caption and image, then approve or reject each draft.",
      action: "Review queue", primary: true, onClick: () => setTab("Approval queue") });
  }
  if (health?.global_kill_switch) {
    focusItems.push({ tone: "bad", icon: "shield",
      title: "Global kill switch is ON",
      body: "Generation, scheduling and publishing are halted for every persona.",
      action: "Open system controls", onClick: () => setTab("System") });
  }
  if (health?.dry_run === false) {
    focusItems.push({ tone: "warn", icon: "bell",
      title: "Live publishing is enabled",
      body: "Posts use the official Graph API and still require an approved item. Double-check tokens.",
      action: "Check publish lanes", onClick: () => setTab("Publish") });
  }
  if (schedulerCtl?.switch_armed && automationMode?.mode === "assisted") {
    focusItems.push({ tone: "accent", icon: "calendar",
      title: "Draft scheduler is on",
      body: "Creates drafts on a timer; it never posts on its own.",
      action: "View schedule", onClick: () => setTab("Schedule") });
  }

  useEffect(() => {
    const owner = NAV_GROUPS.find((g) => g.items.some((i) => i.name === tab));
    if (owner) setClosedGroups((prev) => (prev[owner.label] ? { ...prev, [owner.label]: false } : prev));
  }, [tab]);

  useEffect(() => {
    const onTheme = (e) => setTheme(e.detail?.theme || window.__studio_theme?.current || "day");
    window.addEventListener("studio-theme-change", onTheme);
    return () => window.removeEventListener("studio-theme-change", onTheme);
  }, []);

  // Close the mobile drawer after a section change, and let Escape dismiss it.
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === "Escape") { setNavOpen(false); setShowThemeDropdown(false); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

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
      <div className={`app-shell${navOpen ? " nav-open" : ""}`}>
        <a className="skip-link" href="#main-content">Skip to content</a>
        {navOpen && (
          <button className="nav-scrim" aria-label="Close navigation" onClick={() => setNavOpen(false)} />
        )}
        <nav ref={navRef} className={`sidebar${navOpen ? " open" : ""}`} aria-label="Studio sections">
          <div className="brand">
            <span className="brand-mark" aria-hidden="true"><Icon name="spark" size={20} /></span>
            <span className="brand-copy">
              <strong>AI Instagram Studio</strong>
              <small>Local creative workspace</small>
            </span>
          </div>
          <label className="nav-search">
            <Icon name="compass" size={15} />
            <input aria-label="Find a section" placeholder="Find a section…"
                   value={sectionQuery} onChange={(e) => setSectionQuery(e.target.value)} />
          </label>
          <div className="nav-groups">
            {NAV_GROUPS.map((group) => {
              const query = sectionQuery.trim().toLowerCase();
              const collapsed = !query && group.collapsible && closedGroups[group.label];
              const items = group.items.filter((i) => !i.hidden && i.name.toLowerCase().includes(query));
              if (!items.length) return null;
              return (
                <section className={`nav-group${collapsed ? " collapsed" : ""}`} key={group.label}>
                  {group.collapsible ? (
                    <button className="nav-group-toggle" aria-expanded={!collapsed}
                            aria-label={`${group.label} sections`}
                            onClick={() => setClosedGroups((prev) => ({ ...prev, [group.label]: !prev[group.label] }))}>
                      <span>{group.label}</span>
                      <Icon name="chevron" size={13} />
                    </button>
                  ) : (
                    <h2>{group.label}</h2>
                  )}
                  {!collapsed && items.map((item) => (
                    <button key={item.name}
                            className={`nav-item${tab === item.name ? " active" : ""}`}
                            aria-current={tab === item.name ? "page" : undefined}
                            onClick={() => {
                              setTab(item.name);
                              setNavOpen(false);
                              if (item.name === "Audit log") loadAudit();
                              if (item.name === "System") loadSystem();
                              if (item.name === "Inbox") loadInbox();
                              if (item.name === "Blender") loadBlender();
                              if (item.name === "Voice") loadVoice();
                            }}>
                      <Icon name={item.icon} />
                      <span>{item.name}</span>
                      {item.name === "Approval queue" && queue.filter((q) => !q.expired).length > 0 && (
                        <span className="nav-count" aria-hidden="true">
                          {queue.filter((q) => !q.expired).length}
                        </span>
                      )}
                    </button>
                  ))}
                </section>
              );
            })}
            {sectionQuery && !TABS.some((t) => t.toLowerCase().includes(sectionQuery.trim().toLowerCase())) && (
              <p className="nav-empty small">No sections match “{sectionQuery}”.</p>
            )}
          </div>
          <div className="sidebar-foot">
            <span className="tag green"><span className="status-dot" /> Local only</span>
            <p className="small">Drafts need your approval. Nothing posts by itself.</p>
          </div>
        </nav>

        <div className="workspace">
          <header className="top">
            <button ref={menuButtonRef} className="icon-btn menu-toggle" aria-label="Toggle navigation"
                    aria-expanded={navOpen} onClick={() => setNavOpen(!navOpen)}>
              <Icon name={navOpen ? "close" : "menu"} />
            </button>
            <div className="header-title">
              <span className="eyebrow">Studio / {tab}</span>
              <h1>{tab}</h1>
            </div>
            <div className="spacer" />
            <div className="header-status">
              <span className={`badge ${health?.dry_run === true ? "ok" : "warn"}`}
                    title={health?.dry_run === true ? "Payloads are built but nothing is sent to Instagram." : "Live publishing is enabled."}>
                {health?.dry_run === true ? "Test mode"
                  : health?.dry_run === false ? "Live mode"
                  : "Mode unknown"}
              </span>
              <span className={`badge ${health?.global_kill_switch ? "bad" : "ok"}`}
                    title="Global kill switch halts generation, scheduling and publishing.">
                {health?.global_kill_switch ? "Safety stop: active" : "Safety check: pass"}
              </span>
            </div>
            <div className="header-actions">
              <button className="btn sm secondary header-refresh" onClick={refresh} title="Refresh dashboard data">
                <Icon name="activity" size={15} /> Refresh
              </button>
              <div className="theme-switcher">
              <button className="theme-toggle"
                      aria-label={`Color theme: ${themeLabel(theme)}. Change theme`}
                      aria-haspopup="menu"
                      aria-expanded={showThemeDropdown}
                      onClick={() => setShowThemeDropdown(!showThemeDropdown)}>
                <Icon name="spark" size={15} />
                <span>{themeLabel(theme)}</span>
                <svg width="10" height="10" viewBox="0 0 12 12" fill="none" aria-hidden="true">
                  <path d="M2 4l4 4 4-4" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
                </svg>
              </button>
              {showThemeDropdown && (
                <div className="theme-dropdown" role="menu" aria-label="Color themes" onClick={(e) => e.stopPropagation()}>
                  {[["day", "Light (default)"], ["night", "Dark"], ["glass", "Glass"]].map(([value, label]) => (
                    <button className="theme-option" role="menuitem" key={value}
                            aria-current={theme === value ? "true" : undefined}
                            onClick={() => { window.__studio_theme?.set(value); setShowThemeDropdown(false); }}>
                      <span className={`theme-swatch swatch-${value}`} aria-hidden="true" />
                      {label}
                    </button>
                  ))}
                </div>
              )}
              </div>
            </div>
          </header>

          <main id="main-content">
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
            <p className="page-sub overview-sub">What needs you now, then the numbers that matter.</p>

            {focusItems.length > 0 && (
              <section className="attention" aria-label="Needs your attention">
                <div className="attention-head">
                  <span className="icon-tile accent"><Icon name="bell" size={16} /></span>
                  <strong>Needs your attention</strong>
                </div>
                <div className="attention-rows">
                  {focusItems.map((item) => (
                    <div className={`attention-row tone-${item.tone}`} key={item.title}>
                      <span className="attention-icon"><Icon name={item.icon} size={16} /></span>
                      <div className="attention-copy">
                        <strong>{item.title}</strong>
                        <span>{item.body}</span>
                      </div>
                      <button className={`btn sm${item.primary ? "" : " secondary"}`} onClick={item.onClick}>{item.action}</button>
                    </div>
                  ))}
                </div>
              </section>
            )}

            <section className="kpi-strip" aria-label="Key numbers">
              {primaryMetrics.map((m) => {
                const meta = metricMeta(m.metric);
                const measured = m.value !== null && m.value !== undefined;
                const digits = meta.digits ?? 0;
                const value = measured ? Number(m.value) : null;
                const tone = value > 0 && m.metric === "approval_pending" ? "pending" : "";
                return (
                  <div className={`kpi-cell${tone ? ` tone-${tone}` : ""}`} key={m.metric} title={meta.hint}>
                    <span className="kpi-label">{meta.label}</span>
                    <div className="kpi-number">
                      {measured ? Number(m.value).toFixed(digits) : "—"}
                    </div>
                  </div>
                );
              })}
              {!primaryMetrics.length && (
                <div className="kpi-cell"><span className="kpi-label">No metrics yet</span><div className="kpi-number">—</div></div>
              )}
            </section>

            {secondaryMetrics.length > 0 && (
              <details className="more-numbers">
                <summary>{secondaryMetrics.length} more numbers</summary>
                <div className="metric-rows">
                  {secondaryMetrics.map((m) => {
                    const meta = metricMeta(m.metric);
                    const measured = m.value !== null && m.value !== undefined;
                    return (
                      <div className="metric-row" key={m.metric}>
                        <span>{meta.label}</span>
                        <strong>{measured ? `${Number(m.value).toFixed(meta.digits ?? 0)}${meta.unit ? ` ${meta.unit}` : ""}` : "—"}</strong>
                      </div>
                    );
                  })}
                </div>
              </details>
            )}

            <div className="card card-create">
              <div className="card-title">
                <span className="icon-tile accent"><Icon name="spark" size={17} /></span>
                <div>
                  <h3>Generate a draft</h3>
                  <p className="small muted">Pick a persona and a brief. Every draft goes to the approval queue first.</p>
                </div>
              </div>
              <GenerateForm personas={personas} busy={busy} prefill={briefPrefill}
                featureVideo={Boolean(health?.feature_video)} onGenerate={generate} />
            </div>

            <details className="jobs-fold">
              <summary>Recent jobs</summary>
              <JobMonitor jobId={activeJobId} onTerminal={handleJobTerminal} />
            </details>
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
                {voice?.indicf5?.available || voice?.kokoro?.available ? (
                  <p className="small">
                    {voice?.indicf5?.available
                      ? <>
                          Hindi voice ready — IndicF5 on{" "}
                          <strong>{voice.indicf5.device || "local"}</strong>
                          {voice.indicf5.loaded ? " (model loaded)" : " (loads on first render)"}
                          {" — cloned from Ananya's Hindi reference."}{" "}
                          Hinglish is transliterated and spoken here too, word-exact;
                          English uses Chatterbox
                          {voice?.expressive?.available ? "" : " (not running)"}.
                        </>
                      : <>
                          Voice ready — Kokoro 82M on{" "}
                          <strong>{voice.kokoro.device || "cpu"}</strong>
                          {voice.kokoro.loaded ? " (model loaded)" : " (loads on first render)"}.
                          Warm female, {voice.kokoro_voices?.en || "af_heart"} (English) ·{" "}
                          {voice.kokoro_voices?.hi || "hf_alpha"} (Hindi), −16 LUFS.
                        </>}
                  </p>
                ) : voice?.expressive?.available ? (
                  <p className="small">
                    Expressive voice ready — Chatterbox multilingual v2 on{" "}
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
                      <option value="auto">Auto — best voice for the language</option>
                      <option value="indicf5">IndicF5 — Hindi + Hinglish (cloned, studio)</option>
                      <option value="kokoro">Kokoro — warm female (CPU, EN + Hindi)</option>
                      <option value="chatterbox">Chatterbox — expressive (GPU, English; Hinglish if the IndicF5 switch is off)</option>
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
          <>
            <div className="page-head compact">
              <div>
                {filteredQueue.length > 0 &&
                  <p className="page-sub">Review each draft before it moves on. Old drafts stay listed but cannot be approved.</p>}
              </div>
              <div className="queue-stats">
                <span className="queue-stat"><strong>{actionableCount}</strong> awaiting review</span>
              </div>
            </div>
            <div className="card">
              <div className="row" style={{ justifyContent: "space-between", marginBottom: 10, flexWrap: "wrap" }}>
                {filteredQueue.length > 0 && (
                  <h3 style={{ margin: 0 }}>Drafts awaiting your review ({actionableCount})</h3>
                )}
                {filteredQueue.length > 0 && (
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
                )}
              </div>
              {filteredQueue.length > 0 && (
                <p className="small muted">{selectedIds.length} selected. You decide each draft; nothing publishes by itself.</p>
              )}
              {filteredQueue.length === 0 ? (
                <div className="empty-state">
                  <span className="icon-tile accent"><Icon name="check" size={20} /></span>
                  <strong>You're all caught up.</strong>
                  <p className="small muted">New drafts will appear here. Nothing is published without your approval.</p>
                </div>
              ) : (
                <div className="table-wrap">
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
            </div>
          </>
        )}

        {tab === "Content" && (
          <div className="card">
            <div className="row content-toolbar" style={{ justifyContent: "space-between", flexWrap: "wrap" }}>
              <div className="row" style={{ flexWrap: "wrap" }}>
                <select aria-label="Filter by status" value={contentStatus}
                        onChange={(e) => { setContentStatus(e.target.value); setContentLimit(25); }}>
                  <option value="all">All statuses</option>
                  <option value="approved">Approved</option>
                  <option value="rejected">Rejected</option>
                  <option value="draft">Draft</option>
                  <option value="published">Published</option>
                </select>
                <input aria-label="Search content" placeholder="Search captions or IDs…"
                       value={contentQuery} onChange={(e) => { setContentQuery(e.target.value); setContentLimit(25); }}
                       style={{ width: 220 }} />
                <span className="small muted">Showing {shownContent.length} of {visibleContent.length}</span>
              </div>
              <button className="btn sm secondary" disabled={!content.some((c) => c.status === "approved")}
                      title="Download a ZIP of approved items for manual posting. Nothing is uploaded."
                      onClick={() => exportBundle(content.filter((c) => c.status === "approved").map((c) => c.id))}>
                Export approved bundle
              </button>
            </div>
            <p className="small muted">Manual export is the supported publishing path — nothing uploads by itself.</p>
            {health?.dry_run === true
              ? <p className="small muted">Dry-run: publishing only builds a payload; nothing is sent to Instagram.</p>
              : health?.dry_run === false
              ? <p className="small muted">Live mode: publishing uses the official Graph API and still needs an approved item, a per-account token and a public image URL.</p>
              : null}
            {visibleContent.length === 0 ? (
              <div className="empty-state">
                <span className="icon-tile accent"><Icon name="layers" size={20} /></span>
                <strong>No matching content.</strong>
                <p className="small muted">Try a different status or search term.</p>
              </div>
            ) : (
              <>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th></th><th>kind</th><th>status</th><th title="Why the content gate or consistency check blocked this item">reason</th><th>label</th>
                        <th title="Hover a preview to read the full caption">preview</th>
                        <th>consistency</th>{hasPublished && <th>posted as</th>}<th></th>
                      </tr>
                    </thead>
                    <tbody>
                      {shownContent.map((c) => (
                        <tr key={c.id}>
                          <td>{c.payload_path && c.kind === "image"
                            ? <Thumb path={c.payload_path} width={56} alt="Generated item preview" />
                            : <span className="small muted">—</span>}</td>
                          <td><span className="tag">{c.kind}</span></td>
                          <td><span className={`tag ${c.status === "published" ? "green" : c.status === "rejected" ? "red" : "blue"}`}>{c.status}</span>
                            {c.staging_only && <span className="tag" title="Blender scene render: staging only, not persona media (R10)">staging only</span>}</td>
                          <td className="small">
                            {c.status === "rejected" && c.rejection_reason
                              ? <span className="rejection-reason" title={c.rejection_reason}>{c.rejection_reason}</span>
                              : c.status === "rejected"
                                ? <span className="muted">no reason recorded</span>
                                : <span className="muted">—</span>}
                          </td>
                          <td>{c.disclosure
                            ? <span className="tag green">AI label</span>
                            : <span className="tag red">missing</span>}</td>
                          <td className="small"><span className="cell-preview" title={c.caption || ""}>{c.caption ? previewText(c.caption) : <span className="muted">(image only)</span>}</span></td>
                          <td><Score value={c.consistency_score} threshold={scoreThreshold} /></td>
                          {hasPublished && <td className="mono">{c.published_as || "—"}</td>}
                          <td>
                            {c.status === "approved" && (
                              <div className="row">
                                <button className="btn sm secondary" title="Download this approved item as a manual export bundle" onClick={() => exportBundle([c.id])}>Export</button>
                                <button className="btn sm" title={health?.dry_run === true ? "Logs a payload locally; nothing is sent" : "Publishes via the official Instagram Graph API"} onClick={() => publish(c.id)}>
                                  {health?.dry_run === true ? "Dry-run publish" : "Publish"}
                                </button>
                              </div>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="row" style={{ marginTop: 12, gap: 8 }}>
                  {visibleContent.length > shownContent.length && (
                    <button className="btn sm secondary" onClick={() => setContentLimit(visibleContent.length)}>
                      Show all {visibleContent.length} items
                    </button>
                  )}
                  {contentLimit > 25 && (
                    <button className="btn sm secondary" onClick={() => setContentLimit(25)}>Show first 25</button>
                  )}
                </div>
              </>
            )}
          </div>
        )}

        {tab === "Publish" && (
          <Publish notify={setToast} onChanged={() => { refresh(); }} reloadToken={reloadToken}
                   onFindItem={(id) => { setContentQuery(id); setContentStatus("all"); setTab("Content"); }} />
        )}

        {tab === "Feedback" && (
          <FeedbackCapture notify={setToast} reloadToken={reloadToken} />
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
            <p className="page-sub">Choose when drafts are made. Posting always needs your approval.</p>
            <p className="small muted">Changes save as soon as you make them.</p>

            <section className="schedule-block">
              <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap" }}>
                <div>
                  <strong>Automatic drafts</strong>
                  <div className="small muted" style={{ marginTop: 3 }}>
                    {schedulerCtl === null ? "Status unavailable"
                      : schedulerCtl.switch_armed
                        ? `On · next check ${formatWhen(schedulerCtl.jobs?.[0]?.next_run)}`
                        : "Off — start each pass with Run now"}
                  </div>
                </div>
                <span className={`tag ${schedulerCtl?.switch_armed ? "green" : "red"}`}>
                  {schedulerCtl === null ? "Unknown" : schedulerCtl.switch_armed ? "On" : "Off"}
                </span>
              </div>
              <p className="small muted" style={{ marginTop: 8 }}>
                When on, each active persona's cadence creates drafts only. It never publishes, replies or comments.
              </p>
              {schedulerCtl?.global_kill_switch && (
                <p className="small muted">Safety stop is active — automatic drafts cannot be turned on until it is cleared.</p>
              )}
              {schedulerCtl?.switch_armed && automationMode?.mode === "manual" && (
                <p className="small muted">Operating mode is Manual, so the timer will not fire. Switch to Assisted below.</p>
              )}
              <div className="row" style={{ gap: 10, marginTop: 10, flexWrap: "wrap", alignItems: "center" }}>
                {schedulerCtl?.switch_armed ? (
                  <button className="btn sm danger" onClick={() => changeSchedulerArm(false)}>
                    Turn off automatic drafts
                  </button>
                ) : (
                  <>
                    <label className="small check-line">
                      <input type="checkbox" checked={armChecked}
                             onChange={(e) => setArmChecked(e.target.checked)}
                             aria-label="Confirm turning on automatic drafts" />
                      I understand drafts will be created on a timer
                    </label>
                    <button className="btn sm" disabled={!armChecked || !schedulerCtl}
                            onClick={() => changeSchedulerArm(true)}>
                      Turn on automatic drafts
                    </button>
                  </>
                )}
              </div>
            </section>

            <section className="schedule-block">
              <div className="row" style={{ justifyContent: "space-between" }}>
                <strong>Operating mode</strong>
                <span className={`tag ${automationMode?.mode === "manual" ? "blue" : "green"}`}>
                  {automationMode?.mode === "manual" ? "Manual" : "Assisted"}
                </span>
              </div>
              <p className="small muted" style={{ marginTop: 8 }}>
                Manual: nothing runs on a timer until you press Run now. Assisted: an active schedule creates drafts at its set time.
                There is no unattended-publish mode.
              </p>
              <div className="segmented" style={{ marginTop: 8 }}>
                <button className={`btn sm ${automationMode?.mode === "manual" ? "active" : "secondary"}`}
                        aria-pressed={automationMode?.mode === "manual"}
                        disabled={automationMode?.mode === "manual"}
                        onClick={() => changeAutomationMode("manual")}>Manual</button>
                <button className={`btn sm ${automationMode?.mode === "assisted" ? "active" : "secondary"}`}
                        aria-pressed={automationMode?.mode === "assisted"}
                        disabled={automationMode?.mode === "assisted"}
                        onClick={() => changeAutomationMode("assisted")}>Assisted</button>
              </div>
            </section>

            <h3 className="section-title">Persona schedules</h3>
            <p className="small muted" style={{ marginTop: -6 }}>The next check can be later than the time set below.</p>
            <div className="grid cols-2 schedule-grid">
              {schedules.map((s) => (
                <div className="card schedule-card" key={s.slug}>
                  <div className="row" style={{ justifyContent: "space-between", gap: 8, flexWrap: "wrap" }}>
                    <div>
                      <strong>{s.display_name}</strong>
                      <div className="small muted">{s.slug}</div>
                    </div>
                    <div className="row" style={{ gap: 8 }}>
                      {savedSchedule === s.slug && <span className="tag green" role="status">Saved</span>}
                      <button className={`btn sm ${s.enabled ? "ok" : "secondary"}`}
                              aria-label={`Automatic drafts for ${s.display_name || s.slug}`}
                              onClick={() => updateSchedule(s.slug, { enabled: !s.enabled })}>
                        {s.enabled ? "Auto on" : "Auto off"}
                      </button>
                    </div>
                  </div>
                  <div className="schedule-fields">
                    <label>Every
                      <select value={s.every_days}
                              onChange={(e) => updateSchedule(s.slug, { every_days: parseInt(e.target.value) })}>
                        <option value={1}>day</option>
                        <option value={2}>2 days</option>
                        <option value={3}>3 days</option>
                        <option value={7}>week</option>
                      </select>
                    </label>
                    <label>At
                      <input type="time" value={s.time}
                             onChange={(e) => updateSchedule(s.slug, { time: e.target.value })} />
                    </label>
                  </div>
                  <p className="small muted">Next check: <span title={s.next_run || ""}>{formatWhen(s.next_run)}</span></p>
                  {!s.next_run && s.projected_slot && (
                    <p className="small muted">Would run at <span title={s.projected_slot}>{formatWhen(s.projected_slot)}</span> once turned on.</p>
                  )}
                  {!s.will_run_automatically && (
                    <p className="small muted">Not running yet — waiting on {s.blocked_by?.length ? s.blocked_by.join(", ") : "the scheduler switch"}.</p>
                  )}
                </div>
              ))}
            </div>

            <section className="schedule-block" style={{ marginTop: 16 }}>
              <strong>Recent runs</strong>
              <table style={{ marginTop: 8 }}>
                <thead>
                  <tr><th>When</th><th>Started by</th><th>Items</th><th>Result</th><th>Error</th></tr>
                </thead>
                <tbody>
                  {scheduleRuns.length === 0 ? (
                    <tr><td colSpan={5} className="muted">No runs yet</td></tr>
                  ) : (
                    scheduleRuns.slice(0, 10).map((run) => (
                      <tr key={run.id}>
                        <td>{formatWhen(run.started_at)}</td>
                        <td><span className="tag blue">{run.trigger}</span></td>
                        <td>{run.items_created || 0}</td>
                        <td>{run.ok ? <span className="tag green">Done</span> : <span className="tag red">Failed</span>}</td>
                        <td className="small muted">{run.error || "—"}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </section>

            <div style={{ marginTop: 16 }}>
              <button className="btn" onClick={() => runScheduleNow()}>Run now — drafts only</button>
              <p className="small muted">Creates drafts immediately. Nothing is published.</p>
            </div>
          </div>
        )}
        {tab === "System" && (
          <div className="card">
            <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>
              <h3 style={{ margin: 0 }}>Diagnostics</h3>
              <div className="row">
                <button className="btn sm secondary" onClick={() => loadSystem()} disabled={systemBusy}>Reload status</button>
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
        </div>
      </div>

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
    <div className="generate-form">
      <label>Persona</label>
      <select value={slug} onChange={(e) => setSlug(e.target.value)}>
        {personas.map((p) => <option key={p.slug} value={p.slug}>{p.display_name}</option>)}
      </select>
      <label>Type</label>
      <select value={kind} onChange={(e) => setKind(e.target.value)}>
        <option value="image">image</option>
        <option value="caption">caption</option>
        <option value="story">story</option>
        <option value="reply">reply (draft)</option>
        <option value="video" disabled={!featureVideo}>
          {featureVideo ? "video" : "video (unavailable)"}
        </option>
      </select>
      <label>Brief (optional)</label>
      <textarea rows={3} value={prompt} onChange={(e) => setPrompt(e.target.value)}
                placeholder="e.g. the 6 am market run, a rejected sketch, a quiet monologue" />
      <div style={{ marginTop: 12 }}>
        <button className="btn secondary" disabled={busy || !slug || (kind === "video" && !featureVideo)}
          onClick={() => onGenerate(slug, kind, prompt)}>
          {busy ? "Queuing…" : "Generate draft"}
        </button>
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
