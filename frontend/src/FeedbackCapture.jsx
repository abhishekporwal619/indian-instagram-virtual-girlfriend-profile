import React, { useCallback, useEffect, useState } from "react";
import { api } from "./api.js";
import InstagramPreview from "./InstagramPreview.jsx";

// The loop back into the next post.
//
// C1 requires the studio to learn from the *published* post, not from a guess. So this
// page asks the only question that can be answered honestly: "what did the post you
// actually posted do?" — and the operator types what Instagram showed them.
//
// Nothing here publishes, schedules, approves, or opens a browser tab. A reading is
// advisory text for the next draft: it is shown as recorded, and the learning block is
// displayed verbatim so it is obvious what will be handed to the writer (no raw metric
// values ever reach it — see backend/app/services/feedback.py).

const EMPTY = { likes: "", saves: "", comments: "", reach: "", note: "" };

function numberOrZero(value) {
  const n = Number.parseInt(value, 10);
  return Number.isFinite(n) && n >= 0 ? n : 0;
}

function ReadingForm({ post, busy, onSubmit }) {
  const [form, setForm] = useState(EMPTY);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  return (
    <form
      className="stack"
      style={{ gap: 8 }}
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit({
          content_item_id: post.id,
          likes: numberOrZero(form.likes),
          saves: numberOrZero(form.saves),
          comments: numberOrZero(form.comments),
          reach: numberOrZero(form.reach),
          note: form.note.trim(),
        });
        setForm(EMPTY);
      }}
    >
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        {[
          ["likes", "likes"],
          ["saves", "saves"],
          ["comments", "comments"],
          ["reach", "reach"],
        ].map(([key, label]) => (
          <label key={key} className="small" style={{ display: "grid", gap: 3 }}>
            <span className="muted">{label}</span>
            <input
              aria-label={`${label} on this post`}
              inputMode="numeric"
              placeholder="0"
              value={form[key]}
              onChange={set(key)}
              style={{ width: 78 }}
            />
          </label>
        ))}
      </div>
      <input
        aria-label="what you noticed"
        placeholder="what you noticed (optional) — e.g. the doorway shot held people"
        value={form.note}
        onChange={set("note")}
        maxLength={2000}
      />
      <div className="row" style={{ gap: 8 }}>
        <button className="btn sm ok" type="submit" disabled={busy}>
          Save reading
        </button>
        <span className="small muted">
          Goes to the next draft only. It cannot publish, schedule, or approve anything.
        </span>
      </div>
    </form>
  );
}

export default function FeedbackCapture({ notify = () => {}, reloadToken = 0 }) {
  const [personas, setPersonas] = useState([]);
  const [slug, setSlug] = useState("");
  const [board, setBoard] = useState(null);
  const [summary, setSummary] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [openFor, setOpenFor] = useState(null);

  useEffect(() => {
    let alive = true;
    api.personas()
      .then((list) => {
        if (!alive) return;
        const rows = Array.isArray(list) ? list : [];
        setPersonas(rows);
        if (!slug && rows.length) setSlug(rows[0].slug);
      })
      .catch((e) => alive && setError(e.message));
    return () => { alive = false; };
  }, [slug]);

  const load = useCallback(async () => {
    if (!slug) return;
    try {
      const [b, s] = await Promise.all([api.feedbackPosts(slug), api.feedbackSummary(slug)]);
      setBoard(b);
      setSummary(s);
      setError("");
    } catch (e) {
      setError(e.message);
    }
  }, [slug]);

  useEffect(() => { load(); }, [load, reloadToken]);

  const save = async (body) => {
    setBusy(true);
    try {
      await api.feedback(body);
      notify("Reading saved — the next draft will use it.");
      setOpenFor(null);
      await load();
    } catch (e) {
      notify(`Could not save the reading: ${e.message}`);
    } finally {
      setBusy(false);
    }
  };

  const unread = board?.unread_posts?.length ?? 0;

  return (
    <div className="stack" style={{ gap: 14 }}>
      <div className="card">
        <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 10 }}>
          <div>
            <h3 style={{ margin: 0 }}>Feedback loop</h3>
            <p className="small muted" style={{ margin: "4px 0 0" }}>
              Read what your real posts did and record it here. That is the only thing the
              next draft learns from — nothing is predicted, nothing is posted for you.
            </p>
          </div>
          <label className="small stack" style={{ gap: 3 }}>
            <span className="muted">persona</span>
            <select value={slug} onChange={(e) => setSlug(e.target.value)}>
              {personas.map((p) => (
                <option key={p.slug} value={p.slug}>
                  {p.display_name || p.slug} · {p.account_handle || p.slug}
                </option>
              ))}
            </select>
          </label>
        </div>

        {error ? <p className="small" style={{ color: "var(--bad)" }}>{error}</p> : null}

        {board && board.posts.length === 0 ? (
          <p className="small muted" style={{ marginBottom: 0 }}>
            No published posts yet. Approve one draft, post it yourself, record the
            permalink on the Publish page — then it appears here for a reading.
          </p>
        ) : null}

        {unread > 0 ? (
          <p className="small" style={{ marginBottom: 0 }}>
            <span className="tag amber">{unread} waiting</span>{" "}
            <span className="muted">
              {unread === 1 ? "One live post has" : `${unread} live posts have`} no reading yet.
              Until one is recorded, the next draft learns nothing new.
            </span>
          </p>
        ) : null}
      </div>

      {board?.posts?.map((post) => {
        const line = board.persona.disclosure_line || "";
        const card = {
          ...post,
          persona: board.persona,
          published: true,
          // The board endpoint does not repeat the disclosure verdict; derive it from
          // the same line the caption carries so the badge cannot disagree with the text.
          has_disclosure: Boolean(line) && (post.caption || "").includes(line),
          created_at: post.published_at,
        };
        const showForm = openFor === post.id;
        return (
          <div className="card" key={post.id} data-testid={`feedback-post-${post.id}`}>
            <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
              <strong className="small">
                {post.kind} · posted {new Date(post.published_at).toLocaleDateString()}
              </strong>
              <button
                className="btn sm secondary"
                onClick={() => setOpenFor(showForm ? null : post.id)}
              >
                {post.reading ? (showForm ? "Close" : "Add another reading") : (showForm ? "Close" : "Record reading")}
              </button>
            </div>
            <div style={{ marginTop: 10 }}>
              <InstagramPreview card={card} size="compact" />
            </div>
            {showForm ? (
              <div style={{ marginTop: 10 }}>
                <ReadingForm post={post} busy={busy} onSubmit={save} />
              </div>
            ) : null}
          </div>
        );
      })}

      {summary ? (
        <div className="card">
          <h4 style={{ marginTop: 0 }}>What the writer will be told next</h4>
          {summary.posts_read === 0 ? (
            <p className="small muted" style={{ marginBottom: 0 }}>
              Nothing yet — the prompt carries no performance guidance until a reading exists.
            </p>
          ) : (
            <>
              <pre className="small" style={{
                whiteSpace: "pre-wrap", background: "var(--panel-2)", padding: 10,
                borderRadius: 8, margin: 0,
              }}>{summary.learnings}</pre>
              <p className="small muted" style={{ marginBottom: 0 }}>
                {summary.posts_read} post{summary.posts_read === 1 ? "" : "s"} read · median
                likes {summary.median_likes} · average engagement{" "}
                {summary.average_rate === null ? "—" : `${summary.average_rate}%`}. The block
                above is the exact text injected into the next brief; it names no numbers.
              </p>
            </>
          )}
        </div>
      ) : null}
    </div>
  );
}