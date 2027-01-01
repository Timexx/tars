import { defineConfig } from "vitest/config";
import { own } from "./scripts/own.mjs";
import { yaml } from "./vite.preview.config.ts";

// the tests use the same invented homes as the preview
export default defineConfig({ plugins: [yaml, own] });
