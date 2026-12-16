// Writes src/lib/api-schema.d.ts from the API's OpenAPI schema.
//
// The committed schema is frontend/openapi.json, shared with the old app
// until it is removed. CI exports a fresh one and points OPENAPI_SCHEMA at it.
import { existsSync, writeFileSync } from "node:fs";
import { fileURLToPath, pathToFileURL } from "node:url";

import openapiTS, { astToString } from "openapi-typescript";

const schema =
  process.env.OPENAPI_SCHEMA ||
  fileURLToPath(new URL("../../frontend/openapi.json", import.meta.url));
const output = fileURLToPath(new URL("../src/lib/api-schema.d.ts", import.meta.url));

if (!existsSync(schema)) {
  console.error(`OpenAPI schema not found at ${schema}. See web/README.md.`);
  process.exit(1);
}
writeFileSync(output, astToString(await openapiTS(pathToFileURL(schema))));
console.log(`Types written from ${schema}`);
