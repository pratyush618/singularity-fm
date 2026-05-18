import { defineConfig, defineDocs } from "fumadocs-mdx/config";
import type { Root, Code, Parent } from "mdast";
import type { MdxJsxFlowElement } from "mdast-util-mdx-jsx";

export const { docs, meta } = defineDocs({
  dir: "content/docs",
});

function remarkMermaid() {
  return (tree: Root) => {
    const visit = (node: Parent) => {
      if (!("children" in node)) return;
      for (let i = 0; i < node.children.length; i++) {
        const child = node.children[i];
        if (child.type === "code" && (child as Code).lang === "mermaid") {
          const chart = (child as Code).value;
          const replacement: MdxJsxFlowElement = {
            type: "mdxJsxFlowElement",
            name: "Mermaid",
            attributes: [
              {
                type: "mdxJsxAttribute",
                name: "chart",
                value: chart,
              },
            ],
            children: [],
          };
          node.children.splice(i, 1, replacement);
        } else if ("children" in child) {
          visit(child as Parent);
        }
      }
    };
    visit(tree);
  };
}

export default defineConfig({
  mdxOptions: {
    remarkPlugins: [remarkMermaid],
  },
});
