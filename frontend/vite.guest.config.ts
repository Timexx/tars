import { copyFileSync, writeFileSync } from "node:fs";
import { build, defineConfig, type InlineConfig, type Plugin } from "vite";
import { WORDS } from "./src/guest/words.ts";

/** The page for guests. Goes into the integration like the panel, but the server only sends the files it knows by name
 *  (FILES in guests/door.py), and none of them has an ending. So every module is built on its own, into one file. */
const OUT = "../custom_components/tars/guests/page";

const part = (name: "start" | "camera" | "app", first = false): InlineConfig => ({
  base: "/guest/",
  build: {
    outDir: OUT, emptyOutDir: first, target: "es2022", modulePreload: false, sourcemap: false, copyPublicDir: false,
    rollupOptions: {
      input: `src/guest/${name}.ts`, preserveEntrySignatures: "strict",
      // the other modules stay what they are: a second request, only when it is needed
      external: ["./camera", "./app"],
      output: { format: "es", entryFileNames: name, codeSplitting: false },
    },
  },
});

/** Everything that is not code, and the two other modules. */
const rest: Plugin = {
  name: "guest-page",
  async closeBundle() {
    for (const name of ["camera", "app"] as const) await build({ configFile: false, logLevel: "warn", ...part(name) });
    copyFileSync("src/guest/page.html", `${OUT}/index`);
    copyFileSync("node_modules/@fontsource-variable/geist/files/geist-latin-wght-normal.woff2", `${OUT}/font`);
    for (const size of [180, 192, 512]) copyFileSync(`src/guest/icons/icon-${size}.png`, `${OUT}/icon-${size}`);
    for (const [at, lang] of ["en", "de"].entries()) {
      const name = WORDS["app.title"][at];
      writeFileSync(`${OUT}/manifest-${lang}`, JSON.stringify({
        id: "/guest", name, short_name: name, lang, display: "standalone", start_url: "/guest", scope: "/guest", background_color: "#1b1a18", theme_color: "#1b1a18",
        icons: [192, 512].map((size) => ({ src: `/guest/icon-${size}`, sizes: `${size}x${size}`, type: "image/png" })),
      }));
    }
  },
};

export default defineConfig({ ...part("start", true), plugins: [rest] });
