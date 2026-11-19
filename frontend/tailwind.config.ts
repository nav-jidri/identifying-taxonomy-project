import type { Config } from 'tailwindcss'

export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      // Every colour is a CSS variable so the underwater pages can swap the whole palette (see index.css).
      colors: {
        deep: 'rgb(var(--c-deep) / <alpha-value>)',
        sea: { DEFAULT: 'rgb(var(--c-sea) / <alpha-value>)', soft: 'rgb(var(--c-sea-soft) / <alpha-value>)', wash: 'rgb(var(--c-sea-wash) / <alpha-value>)' },
        page: 'rgb(var(--c-page) / <alpha-value>)',
        surface: 'rgb(var(--c-surface) / <alpha-value>)',
        line: 'rgb(var(--c-line) / <alpha-value>)',
        ink: 'rgb(var(--c-ink) / <alpha-value>)',
        muted: 'rgb(var(--c-muted) / <alpha-value>)',
        track: 'rgb(var(--c-track) / <alpha-value>)',
        amber: { DEFAULT: 'rgb(var(--c-amber) / <alpha-value>)', wash: 'rgb(var(--c-amber-wash) / <alpha-value>)' },
        // Nautical-chart magenta: reserved for our model and the one hero accent.
        mark: { DEFAULT: 'rgb(var(--c-mark) / <alpha-value>)', wash: 'rgb(var(--c-mark-wash) / <alpha-value>)' },
        series: { mmseqs2: 'rgb(var(--c-faint) / <alpha-value>)', blast: 'rgb(var(--c-slate) / <alpha-value>)', cnn: 'rgb(var(--c-sea-soft) / <alpha-value>)' },
      },
      fontFamily: {
        display: ['"Source Serif 4"', 'Georgia', 'serif'],
        sans: ['Archivo', 'system-ui', '-apple-system', 'Segoe UI', 'sans-serif'],
      },
      fontSize: {
        caption: ['13.5px', { lineHeight: '20px' }],
        body: ['16px', { lineHeight: '26px' }],
        lede: ['18px', { lineHeight: '30px' }],
        subhead: ['21px', { lineHeight: '28px' }],
        section: ['29px', { lineHeight: '36px' }],
        display: ['44px', { lineHeight: '50px' }],
        hero: ['68px', { lineHeight: '70px' }],
      },
      maxWidth: {
        content: '1240px',
      },
      borderRadius: {
        card: '6px',
        control: '4px',
      },
      boxShadow: {
        tile: '0 1px 2px rgba(19, 41, 58, 0.04)',
        toast: '0 8px 24px rgba(19, 41, 58, 0.12)',
      },
      transitionTimingFunction: {
        entrance: 'cubic-bezier(0.22, 1, 0.36, 1)',
        state: 'cubic-bezier(0.4, 0, 0.2, 1)',
      },
      keyframes: {
        shimmer: {
          '0%': { backgroundPosition: '200% 0' },
          '100%': { backgroundPosition: '-200% 0' },
        },
      },
    },
  },
  plugins: [],
} satisfies Config
