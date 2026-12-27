const defaultTheme = require("tailwindcss/defaultTheme");

/**
 * Colours and fonts from the Figma design (docs/design/figma-design-notes.md).
 * The first group are the Figma variables; `caution`, `info`, `ok` and `error` are not in
 * the design: they mark warnings, notices and results, and are chosen to look clearly
 * different from the brand red.
 *
 * @type {import('tailwindcss').Config}
 */
module.exports = {
  content: [
    "./app/**/*.{js,ts,jsx,tsx,mdx}",
    "./components/**/*.{js,ts,jsx,tsx,mdx}",
    "./lib/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    // 90% of Tailwind's defaults (640, 768, 1024, 1280, 1536): the site is drawn at
    // --ui-scale (app/globals.css), but breakpoints look at the real window. Keep in step.
    screens: { sm: "576px", md: "691px", lg: "922px", xl: "1152px", "2xl": "1382px" },
    extend: {
      colors: {
        // Figma variables
        canvas: "#0f0e15", // --bg-dark
        surface: "#1a1921", // --surface-dark
        line: "#2b2a35", // --border-dark
        ink: "#f2f0f7", // --text-light
        muted: "#9a98a8", // --text-muted
        accent: { DEFAULT: "#dc2626", light: "#ff6b63" }, // --accent-red, --accent-red-light
        "button-black": "#111111", // --button-black
        "nav-ink": "#14131a", // --nav-text
        hero: { top: "#ee9a92", middle: "#f6dedf", bottom: "#f4e2e8", glow: "#3d1e27" }, // --hero-*; glow: under the hero
        rail: { active: "#342227", "active-line": "#733a41" }, // the upload drop zone while dragging
        // the floating top bar and side bar (Figma "Floating bars v3 (plain)"), and the assistant button
        bar: { DEFAULT: "#24252c", line: "#383944", tile: "#2d2e36", soft: "#c2c2cf", avatar: "#15151b" },
        // not in the design: states
        caution: "#fbbf24", // warnings and "needs review" (amber, with an icon and a label)
        info: "#7dd3fc", // notices
        ok: "#6ee7b7", // done, saved
        error: "#fca5a5", // something failed (with an icon and a label)
      },
      boxShadow: {
        // the landing page's (Figma 2:37 and its hover variants)
        nav: "0 8px 28px #120a122b",
        preview: "0 30px 45px #ff6b638c",
        "glow-button": "0 10px 28px #dc262673",
        "glow-card": "0 14px 40px #dc262659",
        bar: "0 8px 24px -4px rgba(0,0,0,.5)", // the floating bars and the assistant button
      },
      fontFamily: {
        sans: ["Inter", ...defaultTheme.fontFamily.sans],
        display: ['"Space Grotesk"', "Inter", ...defaultTheme.fontFamily.sans],
      },
      keyframes: {
        "fade-in": { from: { opacity: "0" }, to: { opacity: "1" } },
        unlock: { from: { opacity: "0.35" }, to: { opacity: "1" } },
        dot: { "0%, 80%, 100%": { opacity: "0.25" }, "40%": { opacity: "1" } },
        "panel-in": {
          from: { opacity: "0", transform: "translateX(16px)" },
          to: { opacity: "1", transform: "translateX(0)" },
        },
        // the landing page's entrance (Figma 2:109 to 2:37): fade in while rising
        "enter-headline": { from: { opacity: "0", transform: "translateY(32px)" } },
        "enter-preview": { from: { opacity: "0", transform: "translateY(112px)" } },
      },
      animation: {
        // the design's page change: dissolve, 0.25 s, ease out
        "fade-in": "fade-in 0.25s ease-out",
        "panel-in": "panel-in 0.25s ease-out",
        // a side bar step that opens: from the locked 35% to full white
        unlock: "unlock 0.2s ease-in-out",
        // "Processing" while the part model is generated
        dot: "dot 1.2s ease-in-out infinite",
        // the hero's animation starts first; the headline follows it, then the button
        "enter-headline": "enter-headline 0.6s ease-out 0.9s backwards",
        "enter-button": "enter-headline 0.6s ease-out 1.4s backwards",
        "enter-preview": "enter-preview 0.6s ease-out",
      },
    },
  },
  plugins: [],
};
