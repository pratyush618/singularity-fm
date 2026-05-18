import type { BaseLayoutProps } from "fumadocs-ui/layouts/shared";

export const baseOptions: BaseLayoutProps = {
  nav: {
    title: (
      <span className="font-semibold tracking-tight">Singularity</span>
    ),
  },
  links: [
    { text: "Docs", url: "/docs" },
    {
      text: "GitHub",
      url: "https://github.com/pratyush618/singularity-fm",
      external: true,
    },
  ],
};
