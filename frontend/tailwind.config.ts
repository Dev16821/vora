import type { Config } from 'tailwindcss'

export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        bg: 'var(--v-bg)',
        surface: 'var(--v-surface)',
        card: 'var(--v-card)',
        card2: 'var(--v-card2)',
        line: 'var(--v-line)',
        ink: 'var(--v-ink)',
        muted: 'var(--v-muted)',
        faint: 'var(--v-faint)',
        accent: 'var(--v-accent)',
        'accent-ink': 'var(--v-accent-ink)',
        ok: 'var(--v-ok)',
        warn: 'var(--v-warn)',
        err: 'var(--v-err)',
        info: 'var(--v-info)',
      },
      borderRadius: {
        card: '14px',
      },
      fontSize: {
        xxs: ['0.6875rem', { lineHeight: '1rem' }],
      },
      transitionTimingFunction: {
        vora: 'cubic-bezier(0.2, 0.7, 0.3, 1)',
      },
    },
  },
  plugins: [],
} satisfies Config
