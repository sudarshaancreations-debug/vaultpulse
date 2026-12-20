import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        pearl: "#F5F6F8",
        ink: "#1D2129",
        muted: "#6B7280",
        amberGold: "#D9A44E",
        crimson: "#C83A32",
      },
      backdropBlur: {
        glass: "48px",
      },
    },
  },
  plugins: [],
};

export default config;
