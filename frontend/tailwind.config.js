import animate from 'tailwindcss-animate';

/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        'surface-base': 'rgb(var(--surface-base) / <alpha-value>)',
        'surface-sunken': 'rgb(var(--surface-sunken) / <alpha-value>)',
        'surface-card': 'rgb(var(--surface-card) / <alpha-value>)',
        'surface-raised': 'rgb(var(--surface-raised) / <alpha-value>)',
        'surface-hover': 'rgb(var(--surface-hover) / <alpha-value>)',
        'surface-selected': 'rgb(var(--surface-selected) / <alpha-value>)',
        'surface-slot': 'rgb(var(--surface-slot) / <alpha-value>)',
        'content-primary': 'rgb(var(--content-primary) / <alpha-value>)',
        'content-secondary': 'rgb(var(--content-secondary) / <alpha-value>)',
        'content-muted': 'rgb(var(--content-muted) / <alpha-value>)',
        'content-on-accent': 'rgb(var(--content-on-accent) / <alpha-value>)',
        'border-subtle': 'rgb(var(--border-subtle) / var(--border-subtle-alpha, 0.06))',
        'border-strong': 'rgb(var(--border-strong) / var(--border-strong-alpha, 0.12))',
        accent: 'rgb(var(--accent) / <alpha-value>)',
        'accent-focus': 'rgb(var(--accent-focus) / <alpha-value>)',
        'status-ok': 'rgb(var(--status-ok) / <alpha-value>)',
        'status-busy': 'rgb(var(--status-busy) / <alpha-value>)',
        'status-error': 'rgb(var(--status-error) / <alpha-value>)',
        'engine-local': 'rgb(var(--engine-local) / <alpha-value>)',
        'engine-colab': 'rgb(var(--engine-colab) / <alpha-value>)',
        'engine-api': 'rgb(var(--engine-api) / <alpha-value>)',
        studio: {
          canvas: 'rgb(var(--surface-base) / <alpha-value>)',
          card: 'rgb(var(--surface-card) / <alpha-value>)',
          subtle: 'rgb(var(--surface-hover) / <alpha-value>)',
          active: 'rgb(var(--surface-selected) / <alpha-value>)',
          placeholder: 'rgb(var(--content-muted) / <alpha-value>)',
          border: 'rgb(var(--border-strong) / var(--border-strong-alpha, 0.12))',
          divider: 'rgb(var(--border-subtle) / var(--border-subtle-alpha, 0.06))',
        },
      },
      borderRadius: {
        dock: '24px',
        slot: '12px',
        menu: '16px',
        pill: '9999px',
      },
      boxShadow: {
        card: '0 1px 3px 0 rgba(0, 0, 0, 0.04), 0 1px 2px -1px rgba(0, 0, 0, 0.04)',
        'tab-active': '0 4px 6px -1px rgba(0, 0, 0, 0.06), 0 2px 4px -2px rgba(0, 0, 0, 0.04)',
        dropdown: '0 12px 24px -4px rgba(0, 0, 0, 0.08), 0 4px 8px -2px rgba(0, 0, 0, 0.04)',
        'floating-dock': '0 20px 32px -6px rgba(0, 0, 0, 0.12), 0 8px 16px -4px rgba(0, 0, 0, 0.05)',
        raised: '0 16px 40px -8px rgba(0, 0, 0, 0.45)',
      },
      fontFamily: {
        sans: ['Inter', '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'Roboto', 'sans-serif'],
      },
      animation: {
        in: 'fade-in 150ms ease-out, zoom-in-95 150ms ease-out',
        out: 'fade-out 150ms ease-in, zoom-out-95 150ms ease-in',
        'pulse-glow': 'pulse-glow 2s cubic-bezier(0.4, 0, 0.6, 1) infinite',
      },
      keyframes: {
        'fade-in': { '0%': { opacity: '0' }, '100%': { opacity: '1' } },
        'fade-out': { '0%': { opacity: '1' }, '100%': { opacity: '0' } },
        'zoom-in-95': { '0%': { transform: 'scale(0.95)' }, '100%': { transform: 'scale(1)' } },
        'zoom-out-95': { '0%': { transform: 'scale(1)' }, '100%': { transform: 'scale(0.95)' } },
        'pulse-glow': {
          '0%, 100%': { opacity: '1', transform: 'scale(1)' },
          '50%': { opacity: '0.6', transform: 'scale(0.98)' },
        },
      },
    },
  },
  plugins: [animate],
};
