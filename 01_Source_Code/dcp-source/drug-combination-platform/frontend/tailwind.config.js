/** Design tokens for the ToxLens platform.
 *
 * The palette is the one the brief specifies: a deep-navy foundation, white and
 * neutral surfaces, a single controlled teal accent, and green / amber / red
 * reserved strictly for evidence semantics — supported, uncertain, significant.
 * Nothing here is decorative: a colour in this file means something.
 */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        /* Foundation */
        ink: {
          DEFAULT: '#0B1F3A',
          deep: '#071428',
          soft: '#1B3557',
          muted: '#4C6484',
          faint: '#7B8DA6',
        },
        paper: '#FFFFFF',
        mist: { DEFAULT: '#F4F6F9', deep: '#E9EEF4' },
        line: { DEFAULT: '#DCE3EC', strong: '#C3CEDC', dark: '#17304F' },
        /* Controlled scientific accent */
        accent: { DEFAULT: '#0E7C86', deep: '#0A5F67', soft: '#E3F2F3' },
        /* Evidence semantics */
        supported: { DEFAULT: '#1F7A4D', soft: '#E6F2EB' },
        caution: { DEFAULT: '#B26A00', soft: '#FBF2E0' },
        risk: { DEFAULT: '#B3261E', soft: '#FAEAE8' },
        neutralsig: { DEFAULT: '#5A6B81', soft: '#EEF1F5' },
      },
      fontFamily: {
        sans: ['"IBM Plex Sans"', 'system-ui', '-apple-system', 'Segoe UI', 'sans-serif'],
        mono: ['"IBM Plex Mono"', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'monospace'],
        serif: ['"IBM Plex Serif"', 'Georgia', 'serif'],
      },
      fontSize: {
        /* 1.25 scale, set for dense technical reading */
        '2xs': ['0.6875rem', { lineHeight: '1rem', letterSpacing: '0.01em' }],
        xs: ['0.75rem', { lineHeight: '1.125rem' }],
        sm: ['0.8125rem', { lineHeight: '1.25rem' }],
        base: ['0.9375rem', { lineHeight: '1.5rem' }],
        lg: ['1.0625rem', { lineHeight: '1.6rem' }],
        xl: ['1.25rem', { lineHeight: '1.75rem', letterSpacing: '-0.01em' }],
        '2xl': ['1.5625rem', { lineHeight: '2rem', letterSpacing: '-0.015em' }],
        '3xl': ['1.9375rem', { lineHeight: '2.375rem', letterSpacing: '-0.02em' }],
        '4xl': ['2.4375rem', { lineHeight: '2.875rem', letterSpacing: '-0.025em' }],
      },
      borderRadius: { sm: '2px', DEFAULT: '3px', md: '4px', lg: '6px' },
      maxWidth: { prose: '72ch', measure: '66ch' },
      boxShadow: {
        /* One shadow, for overlays only. Surfaces use 1px borders instead. */
        overlay: '0 12px 32px -8px rgba(7, 20, 40, 0.28)',
      },
      transitionDuration: { fast: '120ms' },
    },
  },
  plugins: [],
};
