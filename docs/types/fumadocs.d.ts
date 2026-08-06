// Type augmentation: extend fumadocs-core's PageData with the MDX runtime
// fields that fumadocs-mdx attaches at runtime. The auto-generated
// `.source/index.ts` carries `@ts-nocheck`, so the inferred type loses these
// fields at the consumer side — re-declare them here to keep call sites typed.

import type { TOCItemType } from "fumadocs-core/server";
import type { MDXContent } from "mdx/types";

declare module "fumadocs-core/source" {
  interface PageData {
    body: MDXContent;
    toc: TOCItemType[];
    full?: boolean;
    _exports?: Record<string, unknown>;
  }
}
