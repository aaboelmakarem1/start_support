# Bundled fonts (Spec 1.5, decision U2, 2026-12-08)

Self-hosted so the agent UI makes no request to Google Fonts. Both are licensed under the
SIL Open Font License 1.1 (`OFL.txt` in each folder). Files are unchanged from the npm
packages below (variable `wght` axis, latin and latin-ext subsets only).

| Font | Source package | Weights |
|---|---|---|
| Space Grotesk | `@fontsource-variable/space-grotesk` 5.3.1 | 300-700 |
| JetBrains Mono | `@fontsource-variable/jetbrains-mono` 5.3.1 | 100-800 |

Inter is not bundled here: Frappe ships it. IBM Plex Sans Arabic is deferred to the Arabic
portal (Phase 3, Spec 1.5 F-5).
