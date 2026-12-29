/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'Segoe UI', 'sans-serif'],
      },
      colors: {
        primary: {
          DEFAULT: '#059669',
          hover: '#047857',
          soft: '#ECFDF5',
        },
        secondary: '#0D9488',
        accent: '#10B981',
        surface: '#FFFFFF',
        canvas: '#F8FAFC',
        ink: '#0F172A',
        muted: '#64748B',
        line: '#E2E8F0',
        // Re-mapped legacy brand tokens to light-theme Emerald + Slate palette
        brand: {
          bg: '#FFFFFF',
          deep: '#F8FAFC',
          teal: '#059669',
          emerald: '#10B981',
          rose: '#DC2626',
          accent: '#0D9488',
          border: '#E2E8F0',
        },
      },
      boxShadow: {
        card: '0 1px 2px 0 rgba(15, 23, 42, 0.04), 0 1px 3px 0 rgba(15, 23, 42, 0.05)',
        'card-hover': '0 4px 12px -2px rgba(15, 23, 42, 0.08), 0 2px 4px -2px rgba(15, 23, 42, 0.04)',
        glass: '0 1px 3px 0 rgba(15, 23, 42, 0.06), 0 1px 2px -1px rgba(15, 23, 42, 0.04)',
        glow: '0 4px 14px rgba(5, 150, 105, 0.18)',
      },
    },
  },
  plugins: [],
};
