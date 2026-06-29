import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./app/**/*.{js,ts,jsx,tsx,mdx}",
    "./components/**/*.{js,ts,jsx,tsx,mdx}"
  ],
  theme: {
    extend: {
      colors: {
        memora: {
          ink: "#11161C",
          night: "#171D25",
          charcoal: "#24323A",
          slate: "#526573",
          mist: "#DCD7C7",
          paper: "#F1EBD8",
          sage: "#91A18E",
          amber: "#C9A66B"
        }
      },
      boxShadow: {
        surface: "0 18px 50px rgba(0, 0, 0, 0.28)",
        lift: "0 14px 30px rgba(0, 0, 0, 0.22)"
      },
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "sans-serif"]
      }
    }
  },
  plugins: []
};

export default config;
