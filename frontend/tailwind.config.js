/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Warm sepia accent that nods at the rajput look.
        accent: {
          DEFAULT: "#C8965B",
          dim: "#8A6534",
          glow: "#F5DEB3",
        },
        // Dark cinematic background palette.
        ink: {
          950: "#0A0908",
          900: "#11100E",
          850: "#1A1815",
          800: "#22201C",
          700: "#2D2A24",
          600: "#3F3A31",
          500: "#56504333",
        },
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "monospace"],
      },
      boxShadow: {
        glow: "0 0 0 1px rgba(245,222,179,0.08), 0 12px 36px -12px rgba(200,150,91,0.45)",
      },
    },
  },
  plugins: [],
};
