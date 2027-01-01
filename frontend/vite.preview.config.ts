import { defineConfig, type Plugin } from "vite";
import { parse } from "yaml";
import { own, ownFolder } from "./scripts/own.mjs";

/** The demo homes are YAML, the preview wants objects. */
export const yaml: Plugin = {
  name: "yaml",
  transform(code, id) {
    if (id.endsWith(".yaml")) return { code: `export default ${JSON.stringify(parse(code))}`, map: null };
  },
};

/** One HTML file without any outside request, so the design can be looked at anywhere. */
const single: Plugin = {
  name: "single-file",
  enforce: "post",
  generateBundle(_, bundle) {
    const page = Object.values(bundle).find((f) => f.fileName.endsWith(".html"));
    if (!page || page.type !== "asset") return;
    let html = String(page.source);
    for (const file of Object.values(bundle)) {
      if (file.type === "chunk") {
        html = html.replace(/<script type="module"[^>]*><\/script>/, "");
        html = html.replace("</body>", () => `<script type="module">${file.code.replaceAll("</script", "<\\/script")}</script></body>`);
      } else if (file.fileName.endsWith(".css")) {
        html = html.replace(/<link rel="stylesheet"[^>]*>/, () => `<style>${file.source}</style>`);
      } else continue;
      delete bundle[file.fileName];
    }
    page.source = html;
  },
};

export default defineConfig({
  root: "preview",
  plugins: [yaml, own, single],
  server: { port: 5199, host: "127.0.0.1", strictPort: true, fs: { allow: ["../..", ...(ownFolder ? [ownFolder] : [])] } },
  build: { outDir: "../../.local/preview", emptyOutDir: true, target: "es2022", assetsInlineLimit: 200_000, modulePreload: false },
});
