import js from "@eslint/js";
import { defineConfig, globalIgnores } from "eslint/config";
import reactHooks from "eslint-plugin-react-hooks";
import reactRefresh from "eslint-plugin-react-refresh";
import globals from "globals";
import tseslint from "typescript-eslint";

export default defineConfig([
  globalIgnores(["dist", "src/lib/api-schema.d.ts"]),
  { files: ["scripts/*.mjs"], languageOptions: { globals: globals.node } },
  {
    files: ["**/*.{ts,tsx}"],
    extends: [
      js.configs.recommended,
      tseslint.configs.strict,
      reactHooks.configs.flat.recommended,
      reactRefresh.configs.vite,
    ],
    languageOptions: { globals: globals.browser },
    rules: {
      // Rules the security plan relies on.
      "no-eval": "error",
      "no-implied-eval": "error",
      "no-new-func": "error",
      "no-console": "error",
      "no-restricted-properties": [
        "error",
        {
          property: "dangerouslySetInnerHTML",
          message: "Render text and elements instead of HTML strings.",
        },
        {
          property: "innerHTML",
          message: "Render text and elements instead of HTML strings.",
        },
      ],
      "no-restricted-syntax": [
        "error",
        {
          selector: "JSXAttribute[name.name='dangerouslySetInnerHTML']",
          message: "Render text and elements instead of HTML strings.",
        },
      ],
      "no-restricted-globals": [
        "error",
        {
          name: "fetch",
          message: "Use lib/api.ts: it adds the sign-in and the organisation.",
        },
        {
          name: "localStorage",
          message: "Nothing about a person or an organisation is stored.",
        },
        {
          name: "sessionStorage",
          message: "Nothing about a person or an organisation is stored.",
        },
      ],
    },
  },
  {
    // The one place that talks to the network.
    files: ["src/lib/http.ts", "tests/*.ts"],
    rules: { "no-restricted-globals": "off" },
  },
  {
    // Route tables and contexts export more than components on purpose.
    files: ["src/routes/*.tsx"],
    rules: { "react-refresh/only-export-components": "off" },
  },
]);
