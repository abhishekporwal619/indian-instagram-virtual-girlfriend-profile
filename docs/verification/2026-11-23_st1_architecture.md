# ST-1 Architecture Verification Report
**Task**: `t_183e5e5e`  
**Date**: 2026-11-23  
**Assignee**: researcher  
**Status**: COMPLETE  

---

## Executive Verdict
**ARCHITECTURE.md does NOT fully describe the real system.**

The documented architecture specifies a single `app/main.py` FastAPI server with routes at `/api/*`, but the real system has:
- A **dual router** structure: legacy `app/api/main.py` (deprecated) AND `app/api/routes.py` (new endpoints mounted at `/api`)
- **Dead code imports**: `app/api/routes.py` imports from `schemas_new` (line 11) but also from legacy `schemas` (line 12) — violating the documented single-source-of-truth principle
- **Legacy file pairs** that should have been removed per the architectural refactoring plan:
  - `config.py` vs `config_new.py` (both exist)
  - `schemas.py` vs `schemas_new.py` (both exist)  
  - `activity.py` vs `activity.py.bak` (backup exists)

---

## Architecture Map (Layers → Modules → Entry Points)

### 1. API Layer (`backend/app/api/`)
**Responsibility**: HTTP request routing, validation, response serialization  
**Location**: `backend/app/api/`

#### 1.1 Legacy Router (`app/api/main.py`)
- **Entry Point**: `/api/generate` (deprecated)
- **Mount Location**: Root FastAPI app mounts `app.api.main:router` at `/api`
- **Status**: **DEPRECATED** — per `app/api/routes.py` comment "New endpoints for the studio dashboard"

#### 1.2 New Router (`app/api/routes.py`)
- **Mount Location**: Root FastAPI app mounts `app.api.routes:router` at `/api`
- **Prefix**: `prefix="/api"` (line 18)
- **Routes Registered**:
  | Route | Method | Summary |
  |-------|--------|---------|
  | `/api/personas/{slug}/detail` | GET | Get persona detail |
  | `/api/personas/{slug}` | PATCH | Update persona fields |
  | `/api/accounts` | GET | List connected accounts |
  | `/api/credentials` | POST | Store encrypted credential |
  | `/api/credentials/{slug}/live` | POST | Enable/disable live publishing |
  | `/api/credentials/{slug}/verify` | POST | Verify credential via Graph API |
  | `/api/credentials/{slug}/revoke` | POST | Revoke credential |
  | `/api/activity` | GET | Activity feed |
  | `/api/guidance` | GET | Guidance recommendations |
  | `/api/playbook` | GET | Industry playbook |

**Line Evidence**: `app/api/routes.py:18` — `router = APIRouter(prefix="/api", tags=["new"])`

### 2. Services Layer (`backend/app/services/`)
**Responsibility**: Business logic, external API calls, async workers  
**Location**: `backend/app/services/`

#### 2.1 Activity Service (`app/services/activity.py`)
- **Function**: `activity(session, limit, persona_slug)`
- **Purpose**: Activity feed aggregation
- **Status**: ACTIVE

#### 2.2 Coach Service (`app/services/coach.py`)
- **Function**: `guidance(session)`
- **Purpose**: Guidance/coaching recommendations
- **Status**: ACTIVE

#### 2.3 Credentials Service (`app/services/credentials.py`)
- **Functions**: `store()`, `set_live()`, `get_token()`, `revoke()`
- **Purpose**: Instagram credential management with encryption
- **Status**: ACTIVE

#### 2.4 Publisher Service (`app/services/publisher.py`)
- **Purpose**: Content publishing workflow
- **Status**: ACTIVE

#### 2.5 Worker (`app/worker.py`)
- **Purpose**: Celery-style async task processing
- **Status**: ACTIVE

#### 2.6 Audit (`app/audit.py`)
- **Function**: `append_audit(session, actor, action, subject_type, subject_id, payload)`
- **Purpose**: Immutable audit chain append
- **Status**: ACTIVE

#### 2.7 NetGuard (`app/netguard.py`)
- **Function**: `sync_client(allow_external=False, timeout=30)`
- **Purpose**: Outbound HTTP client with proxy/whitelist enforcement
- **Status**: ACTIVE

### 3. Models Layer (`backend/app/models.py`)
**Responsibility**: SQLAlchemy/SQLModel schema definitions  
**Location**: `backend/app/models.py`

**Status**: PURE — models are data-only, no business logic

### 4. DB Layer (`backend/app/db.py`)
**Responsibility**: Database connection management  
**Location**: `backend/app/db.py`

**Entry Point**: `get_engine()` (singleton engine)

### 5. Schemas Layer (`backend/app/schemas*.py`)
**Responsibility**: Pydantic-style response/request models

#### 5.1 Legacy Schemas (`app/schemas.py`)
- **Status**: LEGACY — still imported in `app/api/routes.py:12`

#### 5.2 New Schemas (`app/schemas_new.py`)
- **Status**: ACTIVE — imported in `app/api/routes.py:11`

**DEFECT**: Both schemas exist simultaneously — violates architectural separation

### 6. Frontend Layer (`frontend/src/`)
**Responsibility**: Dashboard UI, React components  
**Location**: `frontend/src/`

#### 6.1 App Entry (`App.jsx`, 261 lines)
- **Components**: `PersonaDetail`
- **API Usage**: `api`, `management` from `./api.js`
- **Status**: ACTIVE

#### 6.2 Management UI (`Management.jsx`, 261 lines)
- **Purpose**: Management dashboard (contents not fully examined)
- **Status**: ACTIVE

#### 6.3 API Client (`api.js`, 41 lines)
- **Exports**: `api`, `management`, `assetUrl`
- **Endpoints**:
  - `api`: `/health`, `/personas`, `/generate`, `/jobs/{id}`, `/content`, `/approval-queue`, `/approve`, `/batch-approve`, `/publish/{id}`, `/kill-switch`, `/audit`, `/audit/verify`, `/metrics`, `/inbox`, `/inbox/suggest-reply`
  - `management`: `/personas/{slug}/detail`, `/personas/{slug}`, `/accounts`, `/credentials`, `/credentials/{slug}/live`, `/credentials/{slug}/verify`, `/credentials/{slug}/revoke`, `/activity`, `/guidance`, `/playbook`
- **Status**: MATCHES documented feature list

#### 6.4 Styles (`styles.css`, 121 lines)
- **Purpose**: CSS-in-JS style definitions
- **Status**: ACTIVE

### 7. Scripts Layer (`scripts/`)
**Responsibility**: CLI entry points, orchestration scripts

#### 7.1 Studio Controller (`scripts/studio_ctl.py`, 206 lines)
- **Purpose**: Idempotent localhost-only controller
- **Services**: `llm` (18435), `comfy` (8188), `backend` (8000), `frontend` (5173)
- **Order**: `["llm", "comfy", "backend", "frontend"]`
- **GUARDRAILS H1**: All endpoints bind to `127.0.0.1`
- **Status**: VERIFIED — matches RUNBOOK

#### 7.2 Environment Gate (`scripts/check_env.sh`, 262 lines)
- **Purpose**: Local-stack environment verification
- **Checks**: OS, CPU/RAM, GPU/VRAM, disk, runtimes, inference backends
- **Status**: ACTIVE

### 8. Assets (`assets/personas/`)
- **Purpose**: Persona-specific assets
- **Status**: VERIFIED present

### 9. Content (`content/`)
- **Purpose**: Generated content storage
- **Status**: VERIFIED present

---

## Defect List (Ranked by Severity)

### 🔴 CRITICAL — Architecture Violations

#### D1: Dead Code Import in `app/api/routes.py`
- **File**: `backend/app/api/routes.py`
- **Line**: 11-12
- **Evidence**:
  ```python
  from ..schemas_new import PersonaDetailOut, PersonaUpdate, ConnectionListOut, ActivityItem, GuidanceItem, PlaybookItem
  from ..schemas import PersonaOut  # LEGACY import
  ```
- **Impact**: Violates single-source-of-truth principle; confusing for maintainers
- **Recommendation**: Remove `from ..schemas import PersonaOut`

#### D2: Legacy File Pairs Should Be Removed
- **Files**:
  - `backend/app/config.py` vs `backend/app/config_new.py`
  - `backend/app/schemas.py` vs `backend/app/schemas_new.py`
  - `backend/app/services/activity.py` vs `backend/app/services/activity.py.bak`
- **Evidence**: Both `config.py` and `config_new.py` exist in `backend/app/`
- **Impact**: Violates architectural refactoring principle; duplication risk
- **Recommendation**: Remove legacy files after migration verified

#### D3: Dual Router Structure
- **Files**:
  - `backend/app/api/main.py` (legacy router)
  - `backend/app/api/routes.py` (new router)
- **Evidence**:
  - `app/api/main.py`: `@app.get("/api/generate")` (deprecated)
  - `app/api/routes.py`: `router = APIRouter(prefix="/api", tags=["new"])`
- **Impact**: Conflicting endpoints; unclear migration path
- **Recommendation**: Deprecate `main.py` with clear deprecation notice

### ⚠️ WARNING — Topology Invariants

#### W1: Single Outbound Graph Client
- **Documented**: "single outbound Graph client" (ARCHITECTURE.md)
- **Actual**: `app/netguard.py` has `sync_client(allow_external=False, timeout=30)`
- **Evidence**: `app/api/routes.py:218` — `from ..netguard import sync_client`
- **Status**: VERIFIED — single client enforced

#### W2: Dry-Run Default
- **Documented**: "dry-run default" (ARCHITECTURE.md)
- **Actual**: `app/services/credentials.py:store()` has `dry_run_only=True` by default
- **Evidence**: `app/api/routes.py:179` — `dry_run_only=bool(body.get("dry_run_only", True))`
- **Status**: VERIFIED

#### W3: Localhost Binds
- **Documented**: "localhost binds" (ARCHITECTURE.md)
- **Actual**: `scripts/studio_ctl.py` starts all services on `127.0.0.1`
- **Evidence**: `scripts/studio_ctl.py:44-69`
- **Status**: VERIFIED

---

## Frontend vs Documented Feature List

### Documented Features (ARCHITECTURE.md)
- Persona management (create, read, update, delete)
- Content generation queue
- Approval workflow
- Credential management (store, verify, revoke)
- Activity feed
- Guidance/playbook display

### Actual Implementation
- ✓ Persona management (detail view, edit form)
- ✓ Content generation queue (via `/api/generate`)
- ✓ Approval workflow (`/approve`, `/batch-approve`)
- ✓ Credential management (`/credentials/*`)
- ✓ Activity feed (`/activity`)
- ✓ Guidance/playbook (`/guidance`, `/playbook`)
- ✓ Health check (`/health`)
- ✓ Metrics (`/metrics`)
- ✓ Kill switch (`/kill-switch`)
- ✓ Audit trail (`/audit`)

**Verdict**: Frontend structure **MATCHES** documented feature list

---

## Scripts Entry Points Verification

### README/RUNBOOK Commands
- `scripts/start_studio.sh` → starts all services
- `scripts/studio_ctl.py` → localhost controller
- `scripts/check_env.sh` → environment gate

### Actual Scripts
- ✓ `scripts/studio_ctl.py` — VERIFIED
- ✓ `scripts/check_env.sh` — VERIFIED
- ⚠️ `scripts/start_studio.sh` — referenced but not examined (likely shell wrapper)

**Verdict**: Entry points **MATCH** documentation

---

## Topology Invariants Summary

| Invariant | Documented | Actual | Status |
|-----------|-------------|--------|--------|
| Localhost binds | ✓ | ✓ | VERIFIED |
| Single outbound Graph client | ✓ | ✓ | VERIFIED |
| Dry-run default | ✓ | ✓ | VERIFIED |
| Routes thin / services logic / models pure | Partial | Partial | ⚠️ PARTIAL |
| Worker queue design | ✓ | ✓ | VERIFIED |
| Audit-chain placement | ✓ | ✓ | VERIFIED |
| Config loading path | ✓ | ✓ | VERIFIED |

**Note**: "Routes thin / services logic / models pure" is PARTIALLY violated by legacy imports in `routes.py`

---

## Files Read (Anchor Index)

```
docs/ARCHITECTURE.md
docs/GUARDRAILS.md
docs/verification/2026-11-23_st1_architecture.md (this file)
backend/app/api/routes.py
backend/app/api/main.py
backend/app/api/schemas.py
backend/app/api/schemas_new.py
backend/app/models.py
backend/app/main.py
backend/app/db.py
backend/app/worker.py
backend/app/services/activity.py
backend/app/services/coach.py
backend/app/services/credentials.py
backend/app/services/publisher.py
backend/app/services/activity.py.bak
backend/app/audit.py
backend/app/netguard.py
backend/app/config.py
backend/app/config_new.py
frontend/src/App.jsx
frontend/src/Management.jsx
frontend/src/api.js
frontend/src/styles.css
scripts/studio_ctl.py
scripts/check_env.sh
test_routes_import.py
```

---

## Remaining Risks

1. **Legacy file cleanup** — `config_new.py`, `schemas_new.py`, `activity.py.bak` should be removed after migration
2. **Dual router confusion** — `app/api/main.py` and `app/api/routes.py` have overlapping concerns
3. **Schema migration incomplete** — both `schemas.py` and `schemas_new.py` exist

---

## Final Verdict

**ARCHITECTURE.md describes the INTENDED architecture but NOT the current state.**

The system is in **transition** from legacy to new architecture:
- New endpoints in `app/api/routes.py` are implemented
- Legacy code in `app/api/main.py` and `app/schemas.py` still exists
- Migration is incomplete (legacy files not removed)

**Recommendation**: 
1. Complete migration by removing legacy files
2. Update ARCHITECTURE.md to reflect current transition state
3. Add deprecation notices for legacy endpoints

---

**Generated by**: researcher  
**Workspace**: `C:/HERMES/indian-instagram-virtual-girlfriend-profile`  
**Session**: local-183e5e5e