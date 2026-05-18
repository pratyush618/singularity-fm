import defaultComponents from "fumadocs-ui/mdx";
import { Callout } from "fumadocs-ui/components/callout";
import { Cards, Card } from "fumadocs-ui/components/card";
import { Steps, Step } from "fumadocs-ui/components/steps";
import { Tab, Tabs } from "fumadocs-ui/components/tabs";
import { Mermaid } from "@/components/mermaid";
import { APIParamTable } from "@/components/api-param-table";
import { ConfigMatrix } from "@/components/config-matrix";
import { CodeVariants } from "@/components/code-variants";
import { ExceptionHierarchy } from "@/components/exception-hierarchy";
import type { MDXComponents } from "mdx/types";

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
    APIParamTable,
    ConfigMatrix,
    CodeVariants,
    ExceptionHierarchy,
    ...components,
  };
}
