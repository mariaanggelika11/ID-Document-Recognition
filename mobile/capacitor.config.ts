import type { CapacitorConfig } from "@capacitor/cli";

const config: CapacitorConfig = {
  appId: "tech.bulmar.clearline",
  appName: "Clearline",
  webDir: "dist",
  loggingBehavior: "none",
  server: { hostname: "localhost", androidScheme: "https" },
  android: { allowMixedContent: false },
  plugins: {
    SystemBars: { insetsHandling: "css", initialViewportFitValueHint: "cover" },
  },
};

export default config;
