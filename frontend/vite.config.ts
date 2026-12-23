import { copyFileSync } from "node:fs";
import { defineConfig } from "vite";

/** The panel for Home Assistant. Goes into the integration, but not into the repository: releases build it anew. */
export default defineConfig({
  base: "./",
  plugins: [{ name: "font-license", closeBundle: () => copyFileSync("node_modules/@fontsource-variable/geist/LICENSE", "../custom_components/tars/www/geist-license.txt") }],
  build: {
    outDir: "../custom_components/tars/www", emptyOutDir: true, target: "es2022", assetsInlineLimit: 0, modulePreload: false,
    rollupOptions: { input: "src/panel.ts", preserveEntrySignatures: "strict", output: { format: "es", entryFileNames: "tars.js", assetFileNames: "[name][extname]", inlineDynamicImports: true } },
  },
});
