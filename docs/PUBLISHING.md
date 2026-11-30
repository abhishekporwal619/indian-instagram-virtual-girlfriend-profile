# Publishing lanes

Three lanes are named in the UI, and exactly one of them is live today. This page
records what each lane does, why the third one is closed, and how the manual lane keeps
the two hard invariants from `docs/COMPANION_POLICY.md` intact.

| lane | state | what happens |
| --- | --- | --- |
| **manual** | active | The operator posts in their own browser. The studio builds a hand-off packet (labelled media + caption + sidecars) and records the permalink afterwards. |
| **graph api** | dry-run | `backend/app/services/publisher.py` builds the exact Graph API payload and sends nothing (`STUDIO_DRY_RUN=true`). Needs per-account tokens and a public image URL before it can be switched live. |
| **browser automation** | not implemented | Driving instagram.com on the operator's behalf is excluded by `.hermes.md`: it breaks Instagram's terms and puts every persona account at risk of a permanent ban. |

## Why the automation lane is closed

The other two lanes are recoverable mistakes. A wrong caption can be edited; a wrong
Graph API call can be retried. An account banned for automated client behaviour is gone
along with its followers and its history — and it takes the persona with it. The rule in
`.hermes.md` is therefore not a preference to be routed around, it is the boundary that
keeps the studio's whole output from being deleted by a third party. Reopening it needs
an explicit written amendment from the owner, not an inference from a chat message.

## The manual lane, end to end

Backend: `backend/app/services/handoff.py`, routes in `backend/app/api/core.py`.

- `GET /api/publish/ready` — approved items plus the lane state. Each row says whether it
  is postable *and why not* (`media missing on disk`, `caption draft — attach it to an
  image before posting`, `no approval row decided by 'user'`). Items are never hidden:
  a blocked row is more useful than a shorter list.
- `GET /api/publish/packet/{id}` — the hand-off. Media URL, byte count and SHA-256, the
  caption with the persona's disclosure line appended, the AI-label plate and C2PA
  sidecar, the approval note, and four steps in order. Refuses with 422 if the item is
  not approved, or if its media is gone from disk.
- `POST /api/publish/manual` — records a post the operator made. The permalink is
  validated against `instagram.com/(p|reel|tv)/<shortcode>` before anything is written,
  query strings are stripped, and the same permalink recorded twice is idempotent. A
  second *different* permalink for the same item is refused rather than overwritten.

Frontend: `frontend/src/Publish.jsx`, tab `Publish` (route `#/publish`).

Invariants on this path:

- **H3 (disclosure)** — `handoff.disclosed_caption()` appends the persona's disclosure
  line exactly the way `publisher.build_graph_payload` does, so the two lanes cannot
  drift. The packet shows `AI disclosure included` or blocks the item.
- **H4 (human approval)** — `record_manual()` calls `approval.assert_publishable()`, the
  same gate the Graph API path uses. An item with no approval row decided by `user`
  cannot become published by any route. `tests/test_handoff.py::test_record_manual_cannot_bypass_approval`
  pins this.

Every recorded post writes an `AuditLog` row (`action="publish_manual"`) carrying the
queue id, the note, the permalink and a SHA-256 of the caption, and stores the same
under `ContentItem.detail["publish"]`. `content_published` counts all published items;
`content_published_manual` counts the `manual:` ones, so the dashboard cannot imply the
Graph API did work it never did.

## Pairing captions with renders

An approved caption is not postable — Instagram needs media. `services/pairing.py` (tab
`Publish` → *Caption drafts with no image*) attaches each approved caption that has no
image to an uncaptioned render of the same persona.

- The caption's own row keeps its status and text; it records `detail.paired_into`.
- The image receives the caption text, records `detail.paired_from`, and **keeps its
  draft status** — pairing composes an item for review, it never publishes. Approving it
  in the queue is still the human step (H4).
- The rendered image is picked newest-first, only if the file resolves on disk and the
  image has no caption of its own; one render is never used for two captions.
- Deterministic ordering means the dry run (`GET /api/publish/pairing-plan`) is exactly
  what the button does. Re-running pairs nothing twice.
- Unmatched captions are reported with a reason (`no uncaptioned render available for
  this persona`) rather than quietly skipped.

After pairing, `handoff.ready` reports those captions as
`paired into image 5919a41c — approve that image to post it`, so the blocked row tells you
where the caption went instead of leaving you to guess. Note that renaming or deleting
the paired image does not unpair the caption; `detail.paired_into` is a pointer, not a
foreign key.

## Verifying the lane without touching real data

```bash
PYTHONPATH=. .venv/Scripts/python.exe -m pytest backend/tests/test_handoff.py -q
```

To exercise the real HTTP layer against realistic data, copy the DB and point a probe at
the copy (`STUDIO_DB_PATH=data/probe_live.db`), then delete it. That covers the whole
write path — 422 on a bad permalink, record, idempotent re-record, refusal of a second
different permalink, `status=published`, `content_published_manual=1`, and the audit row
— without marking any real item published.

`STUDIO_DB_PATH` must be a path SQLAlchemy can round-trip: Windows absolute paths get
percent-encoded into a filename that SQLite then creates fresh, so use a relative path
from the project root when pointing a probe at a copy.