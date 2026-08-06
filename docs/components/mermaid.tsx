"use client";

import { useEffect, useId, useRef, useState } from "react";

export function Mermaid({ chart }: { chart: string }) {
  const id = useId().replace(/:/g, "");
  const ref = useRef<HTMLDivElement>(null);
  const [svg, setSvg] = useState<string>("");

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const mermaid = (await import("mermaid")).default;
      mermaid.initialize({
        startOnLoad: false,
        theme: "dark",
        themeVariables: {
          background: "#0f1115",
          primaryColor: "#1a3a2a",
          primaryTextColor: "#d4d7dd",
          primaryBorderColor: "#2e7d32",
          lineColor: "#5a6070",
          mainBkg: "#1a1d25",
          nodeBorder: "#2e7d32",
        },
      });
      try {
        const { svg } = await mermaid.render(`m-${id}`, chart);
        if (!cancelled) setSvg(svg);
      } catch (e) {
        if (!cancelled) setSvg(`<pre>${(e as Error).message}</pre>`);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [chart, id]);

  return (
    <div
      ref={ref}
      className="my-6 overflow-x-auto rounded-lg border border-fd-border bg-fd-card p-4"
      // biome-ignore lint/security/noDangerouslySetInnerHtml: mermaid emits trusted SVG markup
      dangerouslySetInnerHTML={{ __html: svg }}
    />
  );
}
