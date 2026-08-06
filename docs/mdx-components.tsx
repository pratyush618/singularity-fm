import { Callout } from "fumadocs-ui/components/callout";
import { Card, Cards } from "fumadocs-ui/components/card";
import { Step, Steps } from "fumadocs-ui/components/steps";
import { Tab, Tabs } from "fumadocs-ui/components/tabs";
import defaultComponents from "fumadocs-ui/mdx";
import type { MDXComponents } from "mdx/types";
import { APIParamTable } from "@/components/api-param-table";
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
    APIParamTable,
    ConfigMatrix,
    CodeVariants,
    ExceptionHierarchy,
    ...components,
  };
}
