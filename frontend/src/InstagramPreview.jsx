import React from "react";
import { assetUrl } from "./api.js";

// The review surface, drawn as the post itself.
//
// Why: "would I stop scrolling for this?" is not a question you can answer from a
// caption textarea. So approval happens against a card that has the same geometry as
// Instagram — 40px avatar, handle, 1:1 media, action row, bold-handle caption — and
// the operator judges the thing they will actually paste in.
//
// Two rules keep the replica honest:
//   1. Decorative controls only. The heart, bubble, share and bookmark are drawn, not
//      wired: nothing in the studio may react to a *preview* as if it were a post.
//   2. No invented engagement. A draft says "not posted yet"; a post with no recorded
//      reading says so. It never renders a plausible 0 or a guess.

const ICONS = {
  heart: "M16.792 3.904A4.989 4.989 0 0 1 21.5 9.122c0 3.072-2.652 4.959-5.197 7.222-2.512 2.243-3.865 3.469-4.303 3.752-.477-.309-2.143-1.823-4.303-3.752C5.141 14.072 2.5 12.167 2.5 9.122a4.989 4.989 0 0 1 4.708-5.218 4.21 4.21 0 0 1 3.675 1.941c.84 1.175.98 1.763 1.12 1.763s.278-.588 1.11-1.766a4.17 4.17 0 0 1 3.679-1.938m0-2a6.04 6.04 0 0 0-4.797 2.127 6.052 6.052 0 0 0-4.787-2.127A6.985 6.985 0 0 0 .5 9.122c0 3.61 2.55 5.827 5.015 7.97.283.246.569.494.853.747l1.027.918a44.998 44.998 0 0 0 3.518 3.018 2 2 0 0 0 2.174 0 45.263 45.263 0 0 0 3.626-3.115l.922-.824c.293-.26.59-.519.885-.774 2.334-2.025 4.98-4.32 4.98-7.94a6.985 6.985 0 0 0-6.708-7.218Z",
  comment: "M20.656 17.008a9.993 9.993 0 1 0-3.59 3.615L22 22Z",
  share: "M22 3 9.218 10.083M22 3l-7.083 12.781M22 3l-19 8.5 5.5 2.5m0 0 2.5 5.5 3.4-6.1",
  bookmark: "M20 21 12 13.44 4 21V3h16Z",
  more: "M12 6h.01M12 12h.01M12 18h.01",
  check: "M20 6 9 17l-5-5",
  alert: "M12 8v5M12 16h.01",
  external: "M14 3h7v7M21 3 10 14M18 14v6a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h6",
};

function Icon({ name, size = 24, stroke = 1.8 }) {
  const d = ICONS[name];
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true" focusable="false"
         style={{ display: "block" }}>
      <path d={d} fill="none" stroke="currentColor" strokeWidth={stroke}
            strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function compactNumber(n) {
  if (n === null || n === undefined) return "—";
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1).replace(/\.0$/, "")}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1).replace(/\.0$/, "")}K`;
  return String(n);
}

function when(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleString(undefined, {
    day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
  });
}

function Avatar({ persona, size = 40 }) {
  const src = persona?.avatar ? assetUrl(persona.avatar) : "";
  const letter = (persona?.name || persona?.handle || "?").trim().charAt(0).toUpperCase();
  return (
    <span className="ig-avatar" style={{ width: size, height: size }}>
      {src ? <img src={src} alt="" loading="lazy" /> : <span>{letter}</span>}
    </span>
  );
}

// The four numbers a human reads off the live post, shown as *recorded*, with the
// moment of recording — a reading is a photograph, not a live count.
export function ReadingStrip({ reading, compact = false }) {
  if (!reading) {
    return (
      <div className="ig-reading empty">
        <span className="tag amber">no reading yet</span>
        <span className="small muted">
          Record what the post did and the next draft learns from it. Nothing is predicted here.
        </span>
      </div>
    );
  }
  const rate = reading.rate === null || reading.rate === undefined
    ? "—" : `${(reading.rate * 100).toFixed(2)}%`;
  return (
    <div className={`ig-reading${compact ? " compact" : ""}`}>
      <div className="ig-reading-grid">
        <div><span className="k">likes</span><b>{compactNumber(reading.likes)}</b></div>
        <div><span className="k">saves</span><b>{compactNumber(reading.saves)}</b></div>
        <div><span className="k">comments</span><b>{compactNumber(reading.comments)}</b></div>
        <div><span className="k">reach</span><b>{compactNumber(reading.reach)}</b></div>
        <div><span className="k">engagement</span><b>{rate}</b></div>
      </div>
      {reading.note ? <p className="ig-reading-note">“{reading.note}”</p> : null}
      <div className="row small muted" style={{ gap: 8, flexWrap: "wrap" }}>
        <span>read {when(reading.captured_at)}</span>
        {reading.permalink ? (
          <a href={reading.permalink} target="_blank" rel="noreferrer" className="ig-link">
            open post <Icon name="external" size={12} stroke={2} />
          </a>
        ) : null}
      </div>
    </div>
  );
}

export default function InstagramPreview({
  card,
  size = "full",
  footer = null,
  hideReading = false,
  note = "",
}) {
  if (!card) return null;
  const persona = card.persona || {};
  const reading = card.reading;
  const published = Boolean(card.published);
  const media = card.media?.url ? assetUrl(card.media.url) : "";

  // The likes line is the most load-bearing sentence on the card: it is where a
  // replica would be tempted to lie, so it only ever states a recorded fact.
  let likesLine;
  if (reading) {
    likesLine = <b>{compactNumber(reading.likes)} likes</b>;
  } else if (published) {
    likesLine = <span className="ig-soft">Published · no reading recorded yet</span>;
  } else {
    likesLine = <span className="ig-soft">Not posted yet — this is the draft</span>;
  }

  return (
    <article className={`ig-card${size === "compact" ? " compact" : ""}`} aria-label="Instagram preview">
      <header className="ig-head">
        <Avatar persona={persona} size={size === "compact" ? 32 : 40} />
        <div className="ig-id">
          <div className="ig-handle">{persona.handle || "handle"}</div>
          <div className="ig-sub">
            {published ? "posted" : "draft"}
            {card.kind ? ` · ${card.kind}` : ""}
          </div>
        </div>
        <span className="ig-more" aria-hidden="true"><Icon name="more" size={18} stroke={2.4} /></span>
      </header>

      <div className="ig-media" style={{ aspectRatio: "1 / 1" }}>
        {media ? (
          <img src={media} alt={card.caption ? card.caption.slice(0, 120) : "post media"} loading="lazy" />
        ) : (
          <div className="ig-media-empty">
            <span className="small muted">no rendered media attached</span>
          </div>
        )}
      </div>

      {/* Drawn, not wired: a preview must not behave like a post. */}
      <div className="ig-actions" aria-hidden="true" title="Preview only — these controls are not live">
        <span className="ig-act"><Icon name="heart" /></span>
        <span className="ig-act"><Icon name="comment" /></span>
        <span className="ig-act"><Icon name="share" /></span>
        <span className="ig-act right"><Icon name="bookmark" /></span>
      </div>

      <div className="ig-body">
        <div className="ig-likes">{likesLine}</div>

        <p className="ig-caption">
          <span className="ig-handle inline">{persona.handle || "handle"}</span>{" "}
          <span className="ig-caption-text">{card.caption || "—"}</span>
        </p>

        <div className="ig-meta">
          {card.has_disclosure ? (
            <span className="ig-flag ok"><Icon name="check" size={12} stroke={2.6} /> AI disclosure present</span>
          ) : (
            <span className="ig-flag warn"><Icon name="alert" size={12} stroke={2.6} /> AI disclosure missing</span>
          )}
          {card.permalink ? (
            <a className="ig-link" href={card.permalink} target="_blank" rel="noreferrer">
              permalink <Icon name="external" size={11} stroke={2.2} />
            </a>
          ) : (
            <span className="ig-soft">{(card.created_at && when(card.created_at)) || ""}</span>
          )}
        </div>

        {note ? <p className="small muted" style={{ margin: "6px 0 0" }}>{note}</p> : null}
      </div>

      {!hideReading ? (
        <div className="ig-foot">
          <ReadingStrip reading={reading} compact={size === "compact"} />
        </div>
      ) : null}

      {footer ? <div className="ig-foot actions">{footer}</div> : null}
    </article>
  );
}