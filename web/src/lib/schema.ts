/** Types from the API's OpenAPI schema (`npm run gen:api`). Never copy one by hand. */
import type { components } from "./api-schema";

export type Schema<K extends keyof components["schemas"]> =
  components["schemas"][K];
export type PageMetadata = Schema<"PaginationMetadata">;
