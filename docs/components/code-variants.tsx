"use client";

import { useState } from "react";

interface Variant {
  label: string;
  description?: string;
  code: string;
  highlights?: number[];
}

export function CodeVariants({ variants }: { variants: Variant[] }) {
  const [active, setActive] = useState(0);
  const variant = variants[active];
  const highlight = new Set(variant.highlights ?? []);
  const lines = variant.code.split("\n");

  return (
    <div className="my-4 overflow-hidden rounded-md border border-fd-border">
      <div role="tablist" className="flex gap-1 border-b border-fd-border bg-fd-muted/40 px-2">
        {variants.map((v, i) => (
          <button
            key={v.label}
            role="tab"
            aria-selected={i === active}
            onClick={() => setActive(i)}
            className={`px-3 py-2 text-sm transition ${
              i === active
                ? "border-b-2 border-fd-primary text-fd-foreground"
                : "text-fd-muted-foreground hover:text-fd-foreground"
            }`}
          >
            {v.label}
          </button>
        ))}
      </div>
      {variant.description && (
        <p className="border-b border-fd-border px-4 py-2 text-sm text-fd-muted-foreground">
          {variant.description}
        </p>
      )}
      <pre className="overflow-x-auto bg-fd-card p-0 text-sm">
        <code className="block">
          {lines.map((line, idx) => {
            const lineNum = idx + 1;
            const isHighlight = highlight.has(lineNum);
            return (
              <span
                key={`${active}-${lineNum}`}
                className={`flex ${isHighlight ? "bg-fd-primary/10" : ""}`}
              >
                <span className="select-none px-3 py-0.5 text-right text-fd-muted-foreground/60 tabular-nums">
                  {lineNum}
                </span>
                <span className="flex-1 whitespace-pre py-0.5 pr-3">{line}</span>
              </span>
            );
          })}
        </code>
      </pre>
    </div>
  );
}
