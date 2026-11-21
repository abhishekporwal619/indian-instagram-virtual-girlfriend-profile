import axios from "axios";

const http = axios.create({ baseURL: "/api", timeout: 30000 });

export const api = {
  health: () => http.get("/health").then((r) => r.data),
  personas: () => http.get("/personas").then((r) => r.data),
  generate: (payload) => http.post("/generate", payload).then((r) => r.data),
  job: (id) => http.get(`/jobs/${id}`).then((r) => r.data),
  content: (params = {}) => http.get("/content", { params }).then((r) => r.data),
  queue: (persona) => http.get("/approval-queue", { params: { persona_slug: persona } }).then((r) => r.data),
  decide: (payload) => http.post("/approve", payload).then((r) => r.data),
  batch: (payload) => http.post("/batch-approve", payload).then((r) => r.data),
  publish: (id) => http.post(`/publish/${id}`).then((r) => r.data),
  killSwitch: (payload) => http.post("/kill-switch", payload).then((r) => r.data),
  audit: (limit = 200) => http.get("/audit", { params: { limit } }).then((r) => r.data),
  auditVerify: () => http.get("/audit/verify").then((r) => r.data),
  metrics: () => http.get("/metrics").then((r) => r.data),
  inbox: (persona) => http.get("/inbox", { params: { persona_slug: persona } }).then((r) => r.data),
  suggestReply: (persona, text) =>
    http.post("/inbox/suggest-reply", null, { params: { persona_slug: persona, text } }).then((r) => r.data),
};

export const assetUrl = (p) => (p ? `/assets/${p.replace(/^\/?assets\//, "")}` : "");
