import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { readFileSync } from "fs";
import path from "path";
/// <reference types="vitest" />
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";

import {
  OWN_MODULES,
  PACKAGE_MODULES,
  RUNTIME_GLOBAL,
} from "./src/runtime/modules.ts";

/**
 * Fails the build when a lazy chunk imports the entry chunk. Django
 * loads the entry as index.js?v=<version>, so a chunk's plain
 * "./index.js" would be a second copy of the whole app. Modules the
 * entry and a lazy chunk share go to the "shared" chunk instead.
 */
function noEntryImports(): Plugin {
  return {
    name: "dcs-no-entry-imports",
    apply: "build",
    generateBundle(_, bundle) {
      const entries = Object.values(bundle).filter(
        (chunk) => chunk.type === "chunk" && chunk.isEntry,
      );

      for (const chunk of Object.values(bundle)) {
        if (chunk.type !== "chunk" || chunk.isEntry) continue;

        const entry = entries.find((e) => chunk.imports.includes(e.fileName));

        if (entry) {
          this.error(
            `${chunk.fileName} imports the entry chunk ${entry.fileName}; ` +
              "move the modules they share into the shared chunk.",
          );
        }
      }
    },
  };
}

const IDENTIFIER = /^[A-Za-z_$][\w$]*$/;

function shim(
  specifier: string,
  names: readonly string[],
  withDefault: boolean,
) {
  const exported = names.filter(
    (name) => name !== "default" && IDENTIFIER.test(name),
  );
  const lines = [
    `// ${specifier}, shared by the admin with custom widgets and formats.`,
    `const m = window[${JSON.stringify(RUNTIME_GLOBAL)}][${JSON.stringify(specifier)}];`,
  ];

  if (withDefault) {
    lines.push("export default m.default ?? m;");
  }
  lines.push(`export const { ${exported.join(", ")} } = m;`);

  return lines.join("\n") + "\n";
}

/**
 * Writes the modules custom widgets and formats import (runtime/*.js):
 * each re-exports what installRuntime() put on the window, so
 * "react" in a project's script is the admin's own copy. Also copies
 * their TypeScript declarations.
 */
function runtimeModules(): Plugin {
  return {
    name: "dcs-runtime-modules",
    apply: "build",
    async generateBundle() {
      for (const [specifier, file] of Object.entries(PACKAGE_MODULES)) {
        const names =
          specifier === "react/jsx-dev-runtime"
            ? ["Fragment", "jsxDEV"]
            : Object.keys(await import(specifier));

        this.emitFile({
          type: "asset",
          fileName: `runtime/${file}.js`,
          source: shim(
            specifier,
            names,
            specifier === "react" || specifier === "react-dom",
          ),
        });
      }

      for (const [specifier, { file, exports }] of Object.entries(
        OWN_MODULES,
      )) {
        this.emitFile({
          type: "asset",
          fileName: `runtime/${file}.js`,
          source: shim(specifier, exports, false),
        });
      }

      this.emitFile({
        type: "asset",
        fileName: "runtime/content-studio.d.ts",
        source: readFileSync(
          path.resolve(
            import.meta.dirname,
            "runtime-types/content-studio.d.ts",
          ),
          "utf8",
        ),
      });
    },
  };
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss(), noEntryImports(), runtimeModules()],
  build: {
    outDir: path.resolve(
      import.meta.dirname,
      "../content_studio/static/content_studio",
    ),
    // Preload links would use absolute /assets/ URLs, which Django does
    // not serve; lazy chunks load relative to index.js without them.
    modulePreload: false,
    rolldownOptions: {
      output: {
        entryFileNames: "assets/[name].js",
        assetFileNames: "assets/[name].[ext]",
        // Lazy chunks (the code editor) must not import the entry: see
        // noEntryImports. The libraries they share with it go here.
        codeSplitting: {
          groups: [
            {
              name: "shared",
              // Keyboard key names: the rich text and code editors.
              test: /node_modules[\\/]w3c-keyname[\\/]/,
            },
          ],
        },
      },
    },
  },
  resolve: {
    alias: {
      "@": path.resolve(import.meta.dirname, "./src"),
    },
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}"],
    setupFiles: ["src/test/setup.ts"],
  },
});
