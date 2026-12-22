/** @type {import('tailwindcss').Config} */
export default {
  darkMode: ['class'],
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'ui-sans-serif', 'system-ui', '-apple-system', 'BlinkMacSystemFont', '"Segoe UI"', 'sans-serif'],
      },
      colors: {
        navy: {
          950: '#081822',
          900: '#0d2230',
          800: '#102b38',
          700: '#183d4f',
        },
        clinic: {
          canvas: '#f4f7f8',
          surface: '#ffffff',
          line: '#dbe4e8',
          teal: '#0f766e',
          'teal-strong': '#0d625b',
        },
        ink: '#0d2230',
        panel: '#102b38',
        accent: '#0f766e',
        mint: '#0f766e',
        muted: '#607381',
      },
      boxShadow: {
        soft: '0 12px 32px rgba(13, 34, 48, 0.08)',
        elevated: '0 20px 50px rgba(13, 34, 48, 0.16)',
      },
      borderRadius: {
        '2xl': '1rem',
      },
    },
  },
  plugins: [],
}
