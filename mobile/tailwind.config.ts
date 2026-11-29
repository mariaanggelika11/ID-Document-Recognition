import type { Config } from "tailwindcss";

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}", "../frontend/components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: { ink: "#14213d", accent: "#2563eb" },
      fontFamily: { sans: ["Arial", "Helvetica", "sans-serif"] },
    },
  },
  plugins: [],
} satisfies Config;
