// Tailwind preset mapping Start Support tokens (CSS variables from tokens.css).
// Usage in tailwind.config.js: presets: [require('./tailwind.preset.js')]
// Frappe UI uses Tailwind, so these classes sit alongside its own (e.g. bg-surface-100, text-ink-2, rounded-lg, font-display).
module.exports = {
  "theme": {
    "extend": {
      "colors": {
        "bg-000": "var(--bg-000)",
        "bg-100": "var(--bg-100)",
        "surface-100": "var(--surface-100)",
        "surface-200": "var(--surface-200)",
        "surface-300": "var(--surface-300)",
        "border-subtle": "var(--border-subtle)",
        "border-control": "var(--border-control)",
        "ink": "var(--ink)",
        "ink-2": "var(--ink-2)",
        "ink-3": "var(--ink-3)",
        "ink-soft": "var(--ink-soft)",
        "accent": "var(--accent)",
        "accent-2": "var(--accent-2)",
        "accent-ink": "var(--accent-ink)",
        "accent-subtle": "var(--accent-subtle)",
        "on-accent": "var(--on-accent)",
        "focus": "var(--focus)",
        "success": "var(--success)",
        "success-subtle": "var(--success-subtle)",
        "warning": "var(--warning)",
        "warning-subtle": "var(--warning-subtle)",
        "risk": "var(--risk)",
        "risk-subtle": "var(--risk-subtle)",
        "danger": "var(--danger)",
        "danger-subtle": "var(--danger-subtle)",
        "info": "var(--info)",
        "info-subtle": "var(--info-subtle)",
        "internal": "var(--internal)",
        "internal-subtle": "var(--internal-subtle)",
        "paused": "var(--paused)"
      },
      "fontFamily": {
        "display": [
          "var(--font-display)"
        ],
        "sans": [
          "var(--font-sans)"
        ],
        "arabic": [
          "var(--font-arabic)"
        ],
        "mono": [
          "var(--font-mono)"
        ]
      },
      "borderRadius": {
        "sm": "var(--radius-sm)",
        "md": "var(--radius-md)",
        "lg": "var(--radius-lg)",
        "xl": "var(--radius-xl)",
        "pill": "var(--radius-pill)"
      },
      "spacing": {
        "ss-1": "var(--space-1)",
        "ss-2": "var(--space-2)",
        "ss-3": "var(--space-3)",
        "ss-4": "var(--space-4)",
        "ss-5": "var(--space-5)",
        "ss-6": "var(--space-6)",
        "ss-8": "var(--space-8)",
        "ss-12": "var(--space-12)"
      },
      "boxShadow": {
        "elevated": "var(--shadow-elevated)",
        "cta": "var(--shadow-cta)"
      }
    }
  }
};
