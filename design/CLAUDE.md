# Start Support — UI design rules (for Claude Code)

Copy this file's content into the project's CLAUDE.md, or keep it as `design/CLAUDE.md` and reference it from there.
It covers the **UI only**. Architecture, DocTypes and backend rules come from the PRD (v2.0, §17–§29).

## Sources of truth
- Design tokens: `design/tokens/tokens.json`. `tokens.css` and `tailwind.preset.js` are generated from it, so never hand-edit values in them.
- Component styles: `design/styles/start-support-components.css` (`ss-*` classes). Port them to Vue components (Frappe UI or the approved SPA stack) and keep the class names and states.
- Screen references: `design/screens/*.dc.html` and the live canvas (links in `screens/INDEX.md`). These are **reference mockups, not production code**. They use a design-canvas runtime (`support.js`, `<x-dc>`, `{{holes}}`) that does not exist in the app.
- Brand: StartERP "forest" (starterp.co). Logo files are in `design/assets/` and are used unchanged, on dark grounds only.

## Visual rules
- **Dark first.** `data-theme="dark"` is the default. The light theme exists for the customer portal; confirm before using it in the internal app.
- **Never hard-code colours, radii or fonts.** Use the CSS variables (`var(--surface-100)`) or the Tailwind preset classes.
- **Lime is scarce.** Allow one primary button per view: `ss-btn--primary`, a gradient pill from `accent` to `accent-2` with `shadow-cta`. Use `accent-ink` for lime text.
- **Violet (`--internal`) means internal-only.** Use it only for internal notes, internal chat and @mentions, and never render it on customer-facing surfaces (portal, widget, emails, WhatsApp). If a customer-facing template needs violet, something is leaking.
- **Status colours carry SLA meaning only:** `success` healthy, `warning` warning, `risk` at risk, `danger` breached, `paused` paused. Always pair them with a text label; colour is never the only signal.
- **Type.** Headings use `--font-display` (Space Grotesk). UI and body use `--font-sans` (Inter). IDs, timers and table numbers use `--font-mono` with `font-variant-numeric: tabular-nums`. Arabic uses `--font-arabic` (IBM Plex Sans Arabic).
- **Shape.** Buttons, badges and eyebrows are pills. Cards are `--radius-lg` (16px), dialogs `--radius-xl`. Cards use borders, not shadows. `shadow-elevated` is only for dialogs and popovers.
- **Density.** Default list and table text is 13px (`body-sm`), and message bodies are 14px. Row height is `--row-height`, control height `--control-height`.

## Behaviour rules the screens assume
- **SLA countdowns are display-only.** Render `remaining_working_minutes` and `target_at` from the SLA service, re-sync on focus and every 60s, and never compute working time on the client (PRD §8.4).
- **The ticket stepper is derived, not editable.** Its stage comes from Ticket Events (PRD §6.3).
- **The composer has two modes:** Public reply and Internal note. In Internal mode the composer turns violet and the hint says "Only Start Dynamics staff will see this". The backend enforces the split whatever the UI does (PRD §12.3).
- **Navigation is permission-aware.** Hide items the user can't open, and rely on server checks rather than on hiding (PRD §4.1).
- **Lists paginate or virtualise.** Never load unbounded results (PRD §20.1).
- **Loading uses skeletons (`ss-skel`), never blank panels.** Errors show the server message and keep the user's input.
- **Modals** trap focus, close on Esc, warn on unsaved changes and block double submission (PRD §6.11).

## RTL and accessibility
- Use logical CSS properties only (`margin-inline-start`, `inset-inline-end`, `text-align: start`), so `dir="rtl"` mirrors the layout without overrides.
- Keep IDs and timers in Western digits inside Arabic UI (`dir="ltr"` on the span). Dates follow the locale.
- Use real `<button>`, `<a href>`, `<input>` and `<label>` elements, `aria-label` on icon-only buttons, and a visible 2px `--focus` ring.
- Every text token meets WCAG AA (4.5:1) on every surface in both themes. Don't introduce new text colours without checking contrast.
