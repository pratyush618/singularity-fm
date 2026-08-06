import { createFromSource } from "fumadocs-core/search/server";
import { source } from "@/lib/source";

// Prebuilt search index, emitted as a plain `static.json` file at export
// time. There is no server on GitHub Pages, so the client downloads this
// once and queries it in-browser (see `search` options in app/layout.tsx).
export const revalidate = false;

export const { staticGET: GET } = createFromSource(source);
