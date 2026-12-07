# Start Support — design handoff for Claude Code (2026-12-06)

This pack hands the approved-for-review design to your local project, so Claude Code can build the UI to match it.

## What's inside

| Path | What |
|---|---|
| `CLAUDE.md` | UI rules for Claude Code: tokens, colours, behaviour, RTL, accessibility. Merge it into your project's CLAUDE.md. |
| `tokens/tokens.json` | Source of truth for colours (dark + light), type, spacing, radius, shadows. |
| `tokens/tokens.css` | The same tokens as CSS variables. Import once at app root. |
| `tokens/tailwind.preset.js` | Tailwind preset mapping the variables to classes (Frappe UI uses Tailwind). |
| `styles/start-support-components.css` | Reference CSS for the 9 core components (`ss-btn`, `ss-badge`, `ss-sla`, `ss-row`, `ss-msg`, `ss-steps`…), to port into Vue components. |
| `assets/` | StartERP logo and mark, copied unchanged from starterp.co. Dark grounds only. |
| `screens/INDEX.md` | Every screen mapped to its PRD section, what to build and the data it needs. |
| `screens/*.dc.html` | Markup of each screen, for reference only (they rely on a design-canvas runtime, so they won't run as-is). |

## Suggested way to use it

1. Copy the folder into your repo as `design/` (e.g. `apps/start_support/design/`).
2. Merge `design/CLAUDE.md` into the root CLAUDE.md, or add a line there: "UI work follows design/CLAUDE.md".
3. Phase 0 first (PRD §21 and §22): confirm Frappe/ERPNext v16, Custom App installation, scheduler, workers and how the SPA will be served on ama.erp. The UI plan depends on it.
4. Then, per phase, ask Claude Code to build one screen at a time from `screens/INDEX.md`, starting with the shared shell (header, sidebar, tokens), then the Ticket Workspace and Inbox in Phase 1.

## Notes
- Tailwind colour classes map to CSS variables, so opacity modifiers like `bg-accent/20` won't work. Use the `*-subtle` tokens instead.
- The "Start Support" lockup (mark plus Space Grotesk wordmark), the light theme and the violet internal colour are proposals, not approved brand.
- All sample data is fictional.
