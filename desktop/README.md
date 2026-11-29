# AI Instagram Studio — desktop launcher

Double-click `AI Instagram Studio.cmd` in this folder (or the shortcut on your Windows Desktop).

It:

1. Starts the local backend/frontend if they are not already running.
2. Opens `http://127.0.0.1:5173` in a dedicated Edge/Chrome app window — it looks like a desktop app, with no browser tabs or address bar.
3. Uses the existing React UI; there is no second UI to maintain.

To stop the local services, run `Stop AI Instagram Studio.cmd`.

## Manual / assisted mode

Open the **Schedule** tab in the app:

- **Manual** — no scheduled draft jobs. You press *Generate now* / *Run now* yourself.
- **Assisted** — draft jobs run on each persona's configured cadence.

In both modes, **nothing is published without your explicit approval**. There is no unattended-publish mode: `docs/GUARDRAILS.md` H4 forbids it, and H7 forbids auto-DM/auto-comment on third parties. The browser window never automates instagram.com; all Instagram writes go through the official Graph API from the backend after approval.

Logs: `desktop/launcher.log`.
