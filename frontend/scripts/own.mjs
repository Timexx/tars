// Extras somebody is building right now, for looking at them without Home Assistant: TARS_EXTRAS=/a/folder npm run
// preview:dev, then ?extras=own. See "Look at it without Home Assistant" in docs/extras.md.
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { join, resolve } from "node:path";
import { parse } from "yaml";

const ID = "virtual:own-extras";
export const ownFolder = process.env.TARS_EXTRAS ? resolve(process.env.TARS_EXTRAS) : undefined;

/** A module with all of them: what their extra.yaml says, their code, and what preview.js plays for them. */
/** @type {import("vite").Plugin} */
export const own = {
  name: "own-extras",
  /** A new folder, another extra.yaml or a preview.js that wasn't there: the list is made anew. */
  configureServer(server) {
    if (!ownFolder) return;
    server.watcher.add(ownFolder);
    server.watcher.on("all", (_, file) => {
      if (!file.startsWith(ownFolder) || !/(extra\.yaml|preview\.js)$/.test(file)) return;
      const list = server.moduleGraph.getModuleById(`\0${ID}`);
      if (list) server.moduleGraph.invalidateModule(list);
      server.ws.send({ type: "full-reload" });
    });
  },
  resolveId: (id) => (id === ID ? `\0${ID}` : undefined),
  load(id) {
    if (id !== `\0${ID}`) return;
    if (!ownFolder) return "export const own = {}; export const icons = undefined;";
    const found = readdirSync(ownFolder, { withFileTypes: true }).filter((e) => /^[a-z][a-z0-9_]*$/.test(e.name) && existsSync(join(ownFolder, e.name, "extra.yaml"))).map((e) => e.name);
    const at = (name, file) => JSON.stringify(join(ownFolder, name, file)), has = (name, file) => existsSync(join(ownFolder, name, file));
    for (const name of found) this.addWatchFile(join(ownFolder, name, "extra.yaml"));
    return `${found.map((name, i) => (has(name, "preview.js") ? `import * as played${i} from ${at(name, "preview.js")};` : `const played${i} = {};`)).join("\n")}
export const own = { ${found.map((name, i) => `${name}: { about: ${JSON.stringify(parse(readFileSync(join(ownFolder, name, "extra.yaml"), "utf8")))}, played: played${i}, main: () => import(${at(name, "main.js")}) }`).join(", ")} };
export const icons = () => import("@mdi/js");`;
  },
};
