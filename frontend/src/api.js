import axios from "axios";

// Single API origin. In development the Vite proxy forwards `/api` verbatim to the
// backend (no path rewrite); in production FastAPI serves both the built SPA and
// the `/api` routes, so the browser talks to one origin either way.
const http = axios.create({ baseURL: "/api", timeout: 30000 });

// Optional local PIN (R7). Kept in sessionStorage only — never persisted to disk.
http.interceptors.request.use((config) => {
  const pin = sessionStorage.getItem("studio_pin");
  if (pin) config.headers["X-Studio-PIN"] = pin;
  return config;
});
http.interceptors.response.use(undefined, (error) => {
  if (error.response?.status === 401) {
    sessionStorage.removeItem("studio_pin");
    window.dispatchEvent(new Event("studio-pin-required"));
  }
  return Promise.reject(error);
});

export const management = {
  persona: (slug) => http.get(`/personas/${slug}`).then((r) => r.data),
  createPersona: (body) => http.post("/personas", body).then((r) => r.data),
  personaDetail: (slug) => http.get(`/personas/${slug}/detail`).then((r) => r.data),
  updatePersona: (slug, body) => http.patch(`/personas/${slug}`, body).then((r) => r.data),
  accounts: () => http.get("/accounts").then((r) => r.data),
  storeCredential: (slug, body) => http.post(`/accounts/${slug}/credentials`, body).then((r) => r.data),
  credentialLive: (slug, live) => http.post(`/accounts/${slug}/live`, { live }).then((r) => r.data),
  verifyCredential: (slug, dryRun = true) => http.post(`/accounts/${slug}/verify`, null, { params: { dry_run: dryRun } }).then((r) => r.data),
  revokeCredential: (slug) => http.post(`/accounts/${slug}/revoke`).then((r) => r.data),
  activity: (limit = 50, personaSlug) => http.get("/activity", { params: { limit, persona_slug: personaSlug } }).then((r) => r.data),
  guidance: () => http.get("/guidance").then((r) => r.data),
  playbook: () => http.get("/playbook").then((r) => r.data),
  listIdentityKits: () => http.get("/identity-kits").then((r) => r.data),
  runIdentityKitMatrix: (kitId) => http.post(`/identity-kits/${kitId}/run`).then((r) => r.data),
  library: (params) => http.get("/library", { params }).then((r) => r.data),
  libraryFile: (key) => http.get(`/library/${key}`).then((r) => r.data),
  librarySave: (key, content) => http.put(`/library/${key}`, { content }).then((r) => r.data),
};

export const api = {
  authStatus: () => http.get("/auth/status").then((r) => r.data),
  submitPin: (pin) => http.get("/personas", { headers: { "X-Studio-PIN": pin } }).then(() => true),
  health: () => http.get("/health").then((r) => r.data),
  personas: () => http.get("/personas").then((r) => r.data),
  generate: (payload) => http.post("/generate", payload).then((r) => r.data),
  job: (id) => http.get(`/jobs/${id}`).then((r) => r.data),
  content: (params = {}) => http.get("/content", { params }).then((r) => r.data),
  contentEdit: (id, caption) => http.post(`/content/${id}/edit`, { caption }).then((r) => r.data),
  contentLineage: (id) => http.get(`/content/${id}/lineage`).then((r) => r.data),
  // The same item drawn as an Instagram card — what review approves against.
  contentPreview: (id) => http.get(`/content/${id}/preview`).then((r) => r.data),
  // Live posts still waiting for a human-recorded reading (the feedback loop's inbox).
  feedbackPosts: (persona, limit = 30) => http.get(`/feedback/${persona}/posts`, { params: { limit } }).then((r) => r.data),
  feedback: (body) => http.post("/feedback", body).then((r) => r.data),
  // What the studio has learned so far, plus the exact block injected into the next brief.
  feedbackSummary: (persona) => http.get(`/feedback/${persona}`).then((r) => r.data),
  queue: (persona) => http.get("/approval-queue", { params: { persona_slug: persona } }).then((r) => r.data),
  decide: (payload) => http.post("/approve", payload).then((r) => r.data),
  batch: (payload) => http.post("/batch-approve", payload).then((r) => r.data),
  publish: (id) => http.post(`/publish/${id}`).then((r) => r.data),
  // Manual hand-off: what is postable now, the packet for one item, and the permalink
  // a human pasted back after posting it themselves.
  publishReady: () => http.get("/publish/ready").then((r) => r.data),
  publishPacket: (id) => http.get(`/publish/packet/${id}`).then((r) => r.data),
  publishManual: (body) => http.post("/publish/manual", body).then((r) => r.data),
  // Approved captions need media before they can be posted; pairing attaches each one
  // to an uncaptioned render (the composed image still needs its own approval).
  publishPairingPlan: () => http.get("/publish/pairing-plan").then((r) => r.data),
  publishPairing: (body = {}) => http.post("/publish/pairing", body).then((r) => r.data),
  publishPairedDetail: (imageId) => http.get(`/publish/pairing/${imageId}`).then((r) => r.data),
  publishUnpair: (imageId) => http.post(`/publish/pairing/${imageId}/unpair`).then((r) => r.data),
  killSwitch: (payload) => http.post("/kill-switch", payload).then((r) => r.data),
  audit: (params = {}) => http.get("/audit", {
    params: typeof params === "number" ? { limit: params } : params,
  }).then((r) => r.data),
  auditVerify: () => http.get("/audit/verify").then((r) => r.data),
  auditExport: (payload) => http.post("/audit/export", payload, { responseType: "blob" }).then((r) => r.data),
  exportBundle: (ids) => http.post("/export/bundle", { ids }, { responseType: "blob" })
    .then((r) => ({ blob: r.data, headers: r.headers })),
  systemHealth: () => http.get("/system/health").then((r) => r.data),
  systemLogs: (params = {}) => http.get("/system/logs", { params }).then((r) => r.data),
  systemSettings: () => http.get("/system/settings").then((r) => r.data),
  systemBackups: () => http.get("/system/backups").then((r) => r.data),
  systemBackup: (payload = {}) => http.post("/system/backup", payload).then((r) => r.data),
  systemRestore: (payload) => http.post("/system/restore", payload).then((r) => r.data),
  metrics: () => http.get("/metrics").then((r) => r.data),
  inbox: (persona) => http.get("/inbox", { params: { persona_slug: persona } }).then((r) => r.data),
  suggestReply: (persona, text) =>
    http.post("/inbox/suggest-reply", null, { params: { persona_slug: persona, text } }).then((r) => r.data),
  // Phase 4: Schedule cadence endpoints
  schedules: () => http.get("/schedules").then((r) => r.data),
  updateSchedule: (slug, body) => http.patch(`/schedules/${slug}`, body).then((r) => r.data),
  runSchedule: () => http.post("/schedule/run").then((r) => r.data),
  scheduleRuns: () => http.get("/schedule/runs").then((r) => r.data),
  automationMode: () => http.get("/system/mode").then((r) => r.data),
  setAutomationMode: (mode) => http.post("/system/mode", { mode }).then((r) => r.data),
  // Decision C7: operator arm/disarm for the draft scheduler (drafts only, never publishes).
  // `confirm: true` is sent because the backend rejects an unconfirmed arm action.
  schedulerState: () => http.get("/system/scheduler").then((r) => r.data),
  setSchedulerArm: (armed) =>
    http.post("/system/scheduler", { armed, confirm: true }).then((r) => r.data),
  // Owner-authorized internal guardrail override (one toggle)
  guardrails: () => http.get("/guardrails").then((r) => r.data),
  setGuardrails: (enabled) => http.post("/guardrails", { enabled }).then((r) => r.data),
  // Blender: local headless renders -> approval queue (drafts only)
  blenderStatus: () => http.get("/blender/status").then((r) => r.data),
  blenderRender: (payload) => http.post("/blender/render", payload).then((r) => r.data),
  // Browser automation: drive a real browser window to post Reels
  browserCalibration: () => http.get("/browser/calibration").then((r) => r.data),
  browserUpdateCalibration: (points) => http.post("/browser/calibration", { points }).then((r) => r.data),
  browserCalibrate: (windowTitle = "Instagram") => http.post("/browser/calibrate/interactive", { window_title: windowTitle }).then((r) => r.data),
  browserFindWindow: (titleSubstring = "Instagram") => http.get("/browser/window/find", { params: { title_substring: titleSubstring } }).then((r) => r.data),
  browserActivateWindow: (titleSubstring = "Instagram") => http.post("/browser/window/activate", { title_substring: titleSubstring }).then((r) => r.data),
  browserPublish: (contentId, windowTitle = "Instagram", scheduleAt) => http.post("/browser/publish", { content_id: contentId, window_title: windowTitle, schedule_at: scheduleAt }).then((r) => r.data),
  // Phase 3: local Piper TTS. Renders a WAV on this machine only — nothing is
  // uploaded, nothing enters the approval queue, and no publish path exists.
  voiceStatus: () => http.get("/voice/status").then((r) => r.data),
  voiceClips: () => http.get("/voice/clips").then((r) => r.data),
  voicePreview: (text, persona_slug, opts = {}) =>
    http.post("/voice/preview", { text, persona_slug, ...opts }).then((r) => r.data),
  // Phase 3 reel assembly: local ffmpeg mux of a rendered WAV onto a local video.
  voiceVideos: () => http.get("/voice/videos").then((r) => r.data),
  voiceMux: (video, audio) =>
    http.post("/voice/mux", { video, audio }).then((r) => r.data),
};

export const assetUrl = (p) => {
  if (!p) return "";
  // payload_path is written by several services; some persisted values use
  // Windows separators ("assets\\personas\\x.png"). Normalise them, strip a
  // leading assets/ and encode, so the URL always resolves under /assets.
  const rel = String(p).replace(/\\/g, "/").replace(/^\/?assets\//, "");
  return `/assets/${rel.split("/").map(encodeURIComponent).join("/")}`;
};
