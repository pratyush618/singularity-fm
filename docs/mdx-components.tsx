import { Callout } from "fumadocs-ui/components/callout";
import { Card, Cards } from "fumadocs-ui/components/card";
import { Step, Steps } from "fumadocs-ui/components/steps";
import { Tab, Tabs } from "fumadocs-ui/components/tabs";
import defaultComponents from "fumadocs-ui/mdx";
import type { MDXComponents } from "mdx/types";
import { APITable } from "@/components/api-table";
import { CodeVariants } from "@/components/code-variants";
import { ConfigMatrix } from "@/components/config-matrix";
import { ExceptionHierarchy } from "@/components/exception-hierarchy";
import { Mermaid } from "@/components/mermaid";

export function getMDXComponents(components?: MDXComponents): MDXComponents {
  return {
    ...defaultComponents,
    Callout,
    Cards,
    Card,
    Steps,
    Step,
    Tabs,
    Tab,
    Mermaid,
    ConfigMatrix,
    CodeVariants,
    ExceptionHierarchy,
    // Every Markdown table renders through APITable, so pages stay plain
    // Markdown and no author has to remember to wrap one.
    table: APITable,
    APITable,
    ...components,
  };
}
