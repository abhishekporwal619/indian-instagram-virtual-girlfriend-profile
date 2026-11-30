# Dashboard audit monitor log

Append-only verdicts from `scripts/dashboard_audit_monitor.py`.
Each run re-collects evidence from the running app and asks the
local `studio-llm` to adjudicate; UNKNOWN is not a pass.

## 2026-11-30 14:17:15 +0530 — PASS
- model: `(skipped)` · evidence ids: E1, E2, E3, E4, E5, E6

## 2026-11-30 14:17:22 +0530 — ATTENTION
- model: `unreachable` · evidence ids: E1, E2, E3, E4, E5, E6
- ❔ **C1 UNKNOWN** (evidence: —) — local LLM unavailable: no JSON in reply
- ❔ **C2 UNKNOWN** (evidence: —) — local LLM unavailable: no JSON in reply
- ❔ **C3 UNKNOWN** (evidence: —) — local LLM unavailable: no JSON in reply
- ❔ **C4 UNKNOWN** (evidence: —) — local LLM unavailable: no JSON in reply
- ❔ **C5 UNKNOWN** (evidence: —) — local LLM unavailable: no JSON in reply
- ❔ **C6 UNKNOWN** (evidence: —) — local LLM unavailable: no JSON in reply

## 2026-11-30 14:26:53 +0530 — ATTENTION
- model: `studio-llm` · evidence ids: E1, E2, E3, E4, E5, E6
- ✅ **C1 PASS** (evidence: E3, E4) — E3 shows 0 backslash paths and all pending images exist on disk; E4 confirms dashboard origin serves /assets as images.
- ✅ **C2 PASS** (evidence: E5) — E5 confirms direct_api_call is false, confirm dialog opens, and confirm_handler_performs_call is true.
- ✅ **C3 PASS** (evidence: E1) — E1 shows llm status 'ok', all_ok true, degraded empty, and no 415 code.
- ❌ **C4 FAIL** (evidence: E2) — E2 shows unmapped keys exist (e.g., 'safety_blocks.nsfw'), so not every metric key has a METRIC_META entry.
- ✅ **C5 PASS** (evidence: E6) — E6 shows ok_ratio 5.45 and tag_blue_ratio 5.49, both >= 4.5:1.
- ✅ **C6 PASS** (evidence: E5) — E5 shows hash_sync is true, indicating deep-linking and reload sync.

> C1,C2,C3,C5,C6 PASS; C4 FAIL due to unmapped metric keys in E2.

## 2026-11-30 14:27:39 +0530 — PASS
- model: `studio-llm` · evidence ids: E1, E2, E3, E4, E5, E6
- ✅ **C1 PASS** (evidence: E3, E4) — E3 shows 0 backslash paths and all pending images exist on disk; E4 confirms dashboard origin serves /assets as images.
- ✅ **C2 PASS** (evidence: E5) — E5 confirms direct_api_call is false, confirm dialog opens, and confirm_handler_performs_call is true.
- ✅ **C3 PASS** (evidence: E1) — E1 shows llm status 'ok', code 401 (not 415), and aggregate fields all_ok/degraded present.
- ✅ **C4 PASS** (evidence: E2) — E2 shows has_map is true, ensuring every metric key has an entry in METRIC_META for human labels.
- ✅ **C5 PASS** (evidence: E6) — E6 shows ok_ratio 5.45 and tag_blue_ratio 5.49, both >= 4.5:1.
- ✅ **C6 PASS** (evidence: E5) — E5 shows hash_sync is true, indicating App.jsx reads location.hash and keeps it in sync.

> All criteria met based on provided evidence.

## 2026-11-30 14:30:40 +0530 — PASS
- model: `studio-llm` · evidence ids: E1, E2, E3, E4, E5, E6
- ✅ **C1 PASS** (evidence: E3, E4) — E3 shows 0 backslash paths and all pending images exist on disk; E4 confirms dashboard origin serves /assets as images.
- ✅ **C2 PASS** (evidence: E5) — E5 confirms direct_api_call is false, confirm dialog opens, and confirm_handler_performs_call is true.
- ✅ **C3 PASS** (evidence: E1) — E1 shows llm status 'ok', all_ok true, degraded empty, and no 415 code.
- ✅ **C4 PASS** (evidence: E2) — E2 shows has_map is true, ensuring all metric keys have entries in METRIC_META for human labels.
- ✅ **C5 PASS** (evidence: E6) — E6 shows ok_ratio 5.45 and tag_blue_ratio 5.49, both >= 4.5:1.
- ✅ **C6 PASS** (evidence: E5) — E5 shows hash_sync is true, indicating deep-linking and reload sync.

> All criteria met based on provided evidence.

## 2026-11-30 14:51:05 +0530 — ATTENTION
- model: `studio-llm` · evidence ids: E1, E2, E3, E4, E5, E6
- ✅ **C1 PASS** (evidence: E3, E4) — E3 shows 0 backslash paths and all pending images exist on disk; E4 confirms dashboard origin serves /assets as images.
- ✅ **C2 PASS** (evidence: E5) — E5 confirms direct_api_call is false, confirm dialog opens, and confirm_handler_performs_call is true.
- ✅ **C3 PASS** (evidence: E1) — E1 shows llm status 'ok', code 401 (not 415), and aggregate fields all_ok/degraded present.
- ❔ **C4 UNKNOWN** (evidence: E2) — E2 shows METRIC_META exists but does not prove every key has an entry or that labels render as words.
- ✅ **C5 PASS** (evidence: E6) — E6 shows ok and tag_blue ratios (5.45, 5.49) meet WCAG AA >= 4.5:1.
- ✅ **C6 PASS** (evidence: E5) — E5 shows hash_sync is true, indicating deep-linking and reload sync.

> C1,C2,C3,C5,C6 PASS; C4 UNKNOWN due to insufficient evidence on label rendering.

## 2026-11-30 14:52:10 +0530 — PASS
- model: `studio-llm` · evidence ids: E1, E2, E3, E4, E5, E6
- ✅ **C1 PASS** (evidence: E3, E4) — E3 shows 0 backslash paths and all pending images exist on disk; E4 confirms dashboard origin serves /assets as images.
- ✅ **C2 PASS** (evidence: E5) — E5 confirms direct_api_call is false, confirm dialog opens, and confirm_handler_performs_call is true.
- ✅ **C3 PASS** (evidence: E1) — E1 shows llm status 'ok', all_ok true, degraded empty, and no 415 code.
- ✅ **C4 PASS** (evidence: E2) — E2 shows unmapped is empty and has_map is true, ensuring all keys have labels.
- ✅ **C5 PASS** (evidence: E6) — E6 shows ok_ratio 5.45 and tag_blue_ratio 5.49, both >= 4.5.
- ✅ **C6 PASS** (evidence: E5) — E5 shows hash_sync is true, indicating deep-linking and reload sync.

> All criteria met based on provided evidence.

## 2026-11-30 15:01:56 +0530 — PASS
- model: `studio-llm` · evidence ids: E1, E2, E3, E4, E5, E6
- ✅ **C1 PASS** (evidence: E3, E4) — E3 shows 0 backslash paths and all pending images exist on disk; E4 confirms dashboard origin serves /assets as images.
- ✅ **C2 PASS** (evidence: E5) — E5 confirms direct_api_call is false, confirm dialog opens, and confirm_handler_performs_call is true.
- ✅ **C3 PASS** (evidence: E1) — E1 shows llm status 'ok', all_ok true, degraded empty, and no 415 code.
- ✅ **C4 PASS** (evidence: E2) — E2 shows unmapped is empty and has_map is true, ensuring all keys have labels.
- ✅ **C5 PASS** (evidence: E6) — E6 shows ok_ratio 5.45 and tag_blue_ratio 5.49, both >= 4.5.
- ✅ **C6 PASS** (evidence: E5) — E5 shows hash_sync is true, indicating deep-linking and reload sync.

> All criteria met based on provided evidence.

## 2026-11-30 15:03:17 +0530 — PASS
- model: `studio-llm` · evidence ids: E1, E2, E3, E4, E5, E6
- ✅ **C1 PASS** (evidence: E3, E4) — E3 shows 0 backslash paths and all pending images exist on disk; E4 confirms dashboard origin serves /assets as images.
- ✅ **C2 PASS** (evidence: E5) — E5 confirms direct_api_call is false, confirm dialog opens, and confirm_handler_performs_call is true.
- ✅ **C3 PASS** (evidence: E1) — E1 shows llm status 'ok', all_ok true, degraded empty, and no 415 code.
- ✅ **C4 PASS** (evidence: E2) — E2 shows unmapped is empty and has_map is true, ensuring all keys have labels.
- ✅ **C5 PASS** (evidence: E6) — E6 shows ok_ratio 5.45 and tag_blue_ratio 5.49, both >= 4.5.
- ✅ **C6 PASS** (evidence: E5) — E5 shows hash_sync is true, indicating deep-linking and reload sync.

> All criteria met based on provided evidence.
