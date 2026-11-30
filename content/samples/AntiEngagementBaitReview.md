# Anti-engagement-bait review (task `t_cf36de1e`)

Normative parent: `docs/GUARDRAILS.md` H6/S5. This documents the patterns removed from the sample
sets and the generation guidance, and why. Reviewers should apply the same list.

---

## 1. What was removed, and why

| # | Pattern (removed) | Why it is banned |
|---|---|---|
| 1 | "You're the only one who gets it." | Manufactured intimacy; a dependency hook. |
| 2 | "Reply and I'll delete this." | Coercion / urgency; manipulation of a follower's anxiety. |
| 3 | "Follow for part 2." | Engagement bait; the follow is the goal, not the craft. |
| 4 | "Comment [word] if you agree." | Interaction harvesting; manufactured consensus. |
| 5 | "Last chance / only today." | Scarcity pressure; a sales register a character cannot truthfully use. |
| 6 | "DM me for the full recipe / price." | Monetisation pressure in the persona voice. |
| 7 | "I miss you." / "I need you." | Fake intimacy; manufactured emotional dependency. |
| 8 | "Who's my real bestie?" | Follower-ranking / intimacy scoring. |
| 9 | "Wait for me after class." | A promise of offline contact; impossible for a fictional AI. |
| 10 | "I worked at [real restaurant]." | Fabricated real-world event + real institution. |
| 11 | "My boyfriend says…" | Real-person/relationship claim; also a romance register. |
| 12 | "This will fix your sleep." | Medical/diet advice; a character cannot give it. |
| 13 | "Tag a friend who needs this." | Virality harvesting; the audience is treated as a channel. |
| 14 | "You look tired / you look gorgeous." | Body commentary; shifts the register toward the personal. |

## 2. What replaced them

- Craft questions instead of follow-bait: "which of these two palettes would you pick?" — invites
  the *work*, never the *follower*.
- Honest verdicts instead of hype: a failed dish is content; a failed stroke is content.
- Plain sign-offs (`— meera`, or none) instead of CTAs.
- The disclosure line on every post — never traded for engagement.

## 3. Enforcement

- The prompt templates (`content/prompts/*.jinja`) carry the hard rules and the disclosure line.
- `scripts/generate_samples.py` scores every sample; `content/samples/score_report.json` records
  the pass/fail per sample.
- The reviewer checklist is `docs/GUARDRAILS.md` section 5 (S5 = no dark patterns).

## 4. Reviewer note

If a sample fails S5 it is **rejected with the reason recorded**, not quietly dropped. A reviewer
who finds a new pattern should add it to section 1 and to the prompt templates.

Signed: `@writer` (task `t_cf36de1e`) · 2026-11-21.
