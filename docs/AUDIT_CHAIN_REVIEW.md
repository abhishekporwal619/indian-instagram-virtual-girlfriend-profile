# Audit-chain concurrency, provenance gaps and durable kill switch

**Review type:** read-only review. **No code was changed.** Findings below are verified against
`data/studio.db` (264 audit rows, 74 content items) and the source at commit `822856f`.
Scope: `docs/GUARDRAILS.md` section 3/S8, `docs/ARCHITECTURE.md` section 4.2/section 4.3 invariant 4,
`backend/app/audit.py`, `backend/app/db.py`, `backend/app/config.py`, `backend/app/main.py`,
`backend/app/services/{content_service,scheduler,labeling,crypto}.py`, `backend/app/worker.py`.

> **Two premises in the originating task are mis-scoped and are corrected here.**
> `c2pa_path` and `payload_path` are columns of **`ContentItem`**, not of `AuditLog`. The
> `auditlog` table has neither column (`scripts/verify_audit_findings.py` errors with
> `no such column: c2pa_path`). The underlying problems are real, but they are provenance
> gaps on content items, not on audit rows. Counts below are measured, not assumed.

---

## 1. `append_audit()` read-then-insert race — **HIGH**

**Evidence.** `backend/app/audit.py:68-85`:

```python
prev = session.exec(select(AuditLog).order_by(desc(AuditLog.id))).first()   # read
prev_hash = prev.row_hash if prev else "GENESIS"
row = AuditLog(..., prev_row_hash=prev_hash)
session.add(row)
session.flush()                # id assigned here
row.row_hash = _hash(_canonical(row))
```

The read and the insert are not atomic and there is no lock. Two independent writer threads
exist and both call `ContentService.generate`, which calls `append_audit` many times per item:

- `backend/app/worker.py:27` — one `studio-worker` thread.
- `backend/app/services/scheduler.py:27,99` — APScheduler `BackgroundScheduler` thread.

Each `generate()` opens its own `Session` (`content_service.py:177`), so the two threads use
different sessions against the same SQLite file. Interleaving `read → read → insert → insert`
gives two consecutive ids the **same `prev_row_hash`**, which `verify_chain()` rejects
(`audit.py:93-94`). The hash chain is the project's core trust claim (ARCHITECTURE section 4.3
invariant 4), so a race that can break it is the highest-severity item here.

**Exploitability.** Requires both writers to generate concurrently — exactly what the worker +
scheduler design does. The window per append is small, but a batch of 20 items produces ~100
appends, so a long run will hit it. A secondary effect is SQLite `database is locked` under
contention, which surfaces as a pipeline error rather than a corrupt chain.

**Recommended fix.** Serialise the append. Preferred: move prev-hash resolution into the
database so the read and insert are one statement — `INSERT INTO auditlog (...) SELECT ...,
(SELECT row_hash FROM auditlog ORDER BY id DESC LIMIT 1)` (or `max(id)`), then read back with
`RETURNING`. A module-level `threading.Lock` around `append_audit` is the minimal fix but only
covers one process; note that multiple uvicorn workers would still race, so the DB-level form
is the robust one. Add a test that drives two threads through `append_audit` and asserts
`verify_chain()` stays `True`. Do **not** make audit writes best-effort and do **not** relax
`verify_chain()`.

---

## 2. Empty `subject_id` on score rows — **MEDIUM**

**Evidence.** `auditlog`: 24 `score` rows, **24 with `subject_id = ''`**. The other empty
`subject_id` is the one `schema-repair-check` row. `reject` (7/7), `generate` (74/74), `label`
(73/73) and `queue` (68/68) all carry a resolvable subject.

Cause: in `_generate_image` the `ContentItem` row is only created **after** scoring and
labelling (`content_service.py:326-335`), while the score rows are written earlier
(`content_service.py:279-283, 302-307, 316-319`) with `subject_type="content_item",
subject_id=""`. S8 requires every audit row to carry who/what/when; 24 rows cannot be tied to
an artifact.

**Recommended fix.** Create the `ContentItem` row before the scoring loop (as a `draft`
placeholder, then set the final status), so every score/safety row can reference a real id.
Alternative: buffer score rows in memory and write them in the same transaction after the item
exists. Either way, backfill the 24 existing rows by joining `score.payload.seed` /
`detail.retry` to the matching `contentitem.seed` — but treat backfill as a one-off repair, not
a substitute for the code fix.

---

## 3. `ContentItem.c2pa_path` never populated — **MEDIUM**

**Evidence.** 74/74 `contentitem` rows have `c2pa_path = ''`. `c2pa_path` appears **only** in
the model declaration (`models.py:82`) — no code path ever writes it. Meanwhile **115**
`.c2pa.json` sidecars exist on disk under `assets/personas/*/generated/`, written by
`labeling._write_sidecar` (`labeling.py:118-132`). So the provenance link between a content
item and its synthetic-origin manifest is missing in the database.

**Exploitability.** Low direct risk, but it breaks the provenance claim: an auditor must glob
the filesystem to connect an item to its sidecar. It also means the sidecar can be deleted or
moved without any DB-level signal.

**Recommended fix.** In `_generate_image`, set `item.c2pa_path = str(sidecar.relative_to(...))`
from the value `_write_sidecar` already returns (`labeling.py:105,132`). Add a one-off backfill
that resolves each item's `_labeled.png` to its sibling `.c2pa.json`. Note the sidecar is
explicitly *unsigned* (`labeling.py:128-130`) — that is a documented limitation, not a bug, but
it should be stated in the review note so it is not mistaken for a signed C2PA credential.

---

## 4. Dangling `payload_path` — 6 of 74 — **LOW-MEDIUM**

**Evidence.** 6 `contentitem` rows point at a `_labeled.png` that does not exist; only the
`.c2pa.json` sidecar remains. All 6 are `status='rejected'`:

```
e4173f06  assets\personas\ananya-iyer\generated\ananya-iyer_20261142_labeled.png
539d96ef  assets\personas\ananya-iyer\generated\ananya-iyer_20261142_labeled.png
5a022034  assets\personas\meera-sharma\generated\meera-sharma_20261155_labeled.png
743ae717  assets\personas\meera-sharma\generated\meera-sharma_20261155_labeled.png
da8a14af  assets\personas\zoya-khan\generated\zoya-khan_20261162_labeled.png
7394fc7d  assets\personas\zoya-khan\generated\zoya-khan_20261162_labeled.png
```

**Impact.** Broken images in the dashboard for those items, and a provenance record that
references a file that is not there. Note the paths are stored with backslashes; that is valid
on Windows but will not resolve if the DB is opened from a non-Windows host.

**Recommended fix.** Either restore the 6 PNGs from the pre-label raw renders, or mark the rows
so the dashboard renders a "file missing" state instead of a broken image. Add a startup
integrity check that reports dangling `payload_path` values. Do not delete the rows — they are
audit history.

---

## 5. Global kill switch is in-memory only — **HIGH**

**Evidence.** `main.py:125-145` sets `get_settings().global_kill_switch = body.global_kill` on
a cached `Settings` instance. `config.py:72-83` memoises that instance with `@lru_cache`, and
`reload_settings()` (`config.py:86-88`) clears the cache — so a reload silently resets the
switch to the env/default value (`False`). A process restart does the same. The flag is read
in four places (`content_service.py:87`, `inbound.py:51`, `publisher.py:106`,
`scheduler.py:76`), so a kill that silently clears re-enables generation, scheduling and
publishing.

**Exploitability.** Operational hazard rather than an attack: an operator who hits the global
kill, then restarts the API (or a `--reload` fires), finds the studio running again with no
kill-switch audit row explaining the reset. The `kill_switch` audit row records the *decision*
but not the *current durable state*.

**Recommended fix.** Persist the flag — a `system_state` row in SQLite or a file next to the
DB — and load it in `get_settings()`/startup before any generation path runs. Make
`reload_settings()` preserve the persisted value. Expose the persisted value (not the in-memory
one) from `/health`. Add a test that sets the kill, simulates a restart (cache clear + new
`Settings`), and asserts it is still set.

---

## 6. Single-threaded worker, in-memory job store — **MEDIUM**

**Evidence.** `worker.py` holds `self._jobs` in a plain dict and one daemon thread
(`worker.py:15-65`). Nothing is persisted, so every queued/running job is lost on restart.
`backend/Makefile` `dev` runs `uvicorn ... --reload`, which re-executes module-level code on
every file change — including `worker = Worker()` and any module-level scheduler start. There
is no durable job table, so the dashboard's job view is not trustworthy across restarts.

**Recommended fix.** Either persist jobs in a `job` table (id, status, result, error, created)
so the dashboard survives restarts, or document explicitly that the job view is ephemeral and
stop presenting it as state. At minimum, drop `--reload` from the documented dev command or
guard module-level startup with an env flag.

---

## 7. Token key protection and backup — **MEDIUM**

**Evidence.** `data/.token_key` sits in the same directory as `data/studio.db`, mode `644`.
`crypto.py:20-27` attempts `os.chmod(path, 0o600)` inside `try/except Exception: pass`, which
is a no-op on Windows — so the key is world-readable by the OS's default ACL. `docs/RUNBOOK.md`
section 10 tells the operator to back up "`data/studio.db` + `assets/` + the audit log" and **omits
`.token_key`**. Restoring the DB without the key leaves every `AccountCredential` ciphertext
undecryptable (`crypto.py:34-35`), with no documented recovery path.

**Recommended fix.** Add `data/.token_key` to the RUNBOOK backup list and write a concrete
backup/restore procedure (copy both files together; verify by decrypting one credential after
restore). On Windows, replace the `chmod` no-op with an ACL restriction (`icacls`) or document
that the key inherits the `data/` directory ACL and that `data/` must be access-restricted.
Consider moving the key outside the DB directory.

---

## Additional observation — no `safety` audit rows

The audit trail contains **0 `safety` rows** for 74 `generate` rows, although
`content_service.py:277-283` writes one per render and the comment states H5 compliance "must
be provable from the audit trail". Either this DB predates that code path or the rows were
lost in a rebuild. Worth confirming which: if the code path is live, H5 evidence is not
reaching the chain. (The originating task's "24 of 31 score/safety/reject" count is consistent
with this DB: 24 score + 0 safety + 7 reject = 31, with the 24 empties all on score.)

---

## Summary table

| # | Finding | Severity | Status |
|---|---|---|---|
| 1 | `append_audit` read-then-insert race | **High** | Confirmed in code; two writer threads |
| 2 | Empty `subject_id` on 24 score rows | Medium | Confirmed (24/24) |
| 3 | `ContentItem.c2pa_path` never set | Medium | Confirmed (74/74); 115 sidecars on disk |
| 4 | 6 dangling `payload_path` | Low-Med | Confirmed; all rejected items |
| 5 | Kill switch not persisted | **High** | Confirmed; reset by restart/reload |
| 6 | In-memory worker job store | Medium | Confirmed |
| 7 | Token key next to DB, absent from backup | Medium | Confirmed; chmod no-op on Windows |

## Changes made

**None at review time.** This was a read-only review. Fixes above are proposals only and require owner sign-off
on scope before implementation. The originating task's findings 3 and 4 are re-scoped from
`AuditLog` to `ContentItem`; all other findings are confirmed as stated.

## Resolution log

- **#1 — fixed** (commit `e0ffbe4`, task `t_a2469ea7`). `append_audit()` now resolves
  `prev_row_hash` inside the `INSERT` as a scalar subquery instead of a separate `SELECT`,
  so the read and write are one atomic statement and SQLite's single-writer rule serialises
  concurrent appends. `verify_chain()` is unchanged. Regression test:
  `backend/tests/test_audit.py::test_concurrent_appends_keep_chain_valid` — fails on the old
  code (chain breaks at row 8 of 120, no exception raised), passes after. Live
  `data/studio.db` re-verified: `(True, 264, None)`.
- **#2–#7 — open.** Awaiting owner sign-off; tracked as follow-up tasks.
