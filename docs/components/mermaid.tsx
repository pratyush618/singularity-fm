"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { DiagramLightbox, naturalSize } from "@/components/diagram-lightbox";
import { applyDiagramTheme, diagramThemeCss, diagramThemeVariables } from "@/lib/mermaid-theme";
import { useThemeMode } from "@/lib/theme";

type Mermaid = Awaited<typeof import("mermaid")>["default"];

// Mermaid is heavy and only needed once a page actually contains a diagram, so
// it loads on demand and is shared from then on.
//
// The ELK layout engine is deliberately not wired up. Charts used to ask for
// `layout: elk` in their front matter, but @mermaid-js/layout-elk 0.2.2 throws
// "Converting circular structure to JSON" against mermaid 11 — it stringifies
// layout nodes that `addVertex` has already tagged with a live d3 selection.
// Without a registered loader mermaid silently falls back to dagre, which is
// what those charts have always rendered with, so the front matter was removed
// rather than left as config that does nothing.
let mermaidPromise: Promise<Mermaid> | undefined;

function loadMermaid(): Promise<Mermaid> {
  mermaidPromise ??= import("mermaid").then((module) => module.default);
  return mermaidPromise;
}

// `mermaid.initialize()` mutates a module-global config, so several diagrams on
// one page — each initializing and then awaiting `render()` — could let one
// chart's render observe another's config. Serializing each initialize+render
// pair keeps every chart on the config it just set.
let renderLock: Promise<unknown> = Promise.resolve();

function withRenderLock<T>(task: () => Promise<T>): Promise<T> {
  const run = renderLock.then(task, task);
  // Keep the chain alive even when a render rejects; the caller still sees it.
  renderLock = run.then(
    () => undefined,
    () => undefined,
  );
  return run;
}

export function Mermaid({ chart }: { chart: string }) {
  const id = useId();
  const resolvedTheme = useThemeMode();
  const [svg, setSvg] = useState<string>("");
  // Inline diagrams fit the column; clicking opens a full-viewport overlay where
  // the chart renders large (already "zoomed in") — readable without an inline
  // scrollbar. Click anywhere or press Escape to close.
  const [zoomed, setZoomed] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      const mermaid = await loadMermaid();
      if (typeof document !== "undefined" && document.fonts?.ready) {
        await document.fonts.ready;
      }
      const theme = resolvedTheme === "dark" ? "dark" : "light";
      try {
        const renderId = `m${id.replace(/[^a-zA-Z0-9]/g, "")}`;
        const rendered = await withRenderLock(async () => {
          mermaid.initialize({
            startOnLoad: false,
            theme: "base",
            themeVariables: diagramThemeVariables(theme),
            themeCSS: diagramThemeCss(theme),
            securityLevel: "loose",
            fontFamily: '"IBM Plex Sans", "Inter", system-ui, sans-serif',
            flowchart: { padding: 18, htmlLabels: true, useMaxWidth: true },
            sequence: {
              actorFontFamily: '"IBM Plex Sans", sans-serif',
              noteFontFamily: '"IBM Plex Sans", sans-serif',
              messageFontFamily: '"IBM Plex Sans", sans-serif',
            },
          });
          const { svg: out } = await mermaid.render(renderId, applyDiagramTheme(chart, theme));
          return out;
        });
        if (!cancelled) {
          setSvg(rendered);
        }
      } catch (err) {
        if (!cancelled) {
          setSvg(`<pre>Mermaid render error: ${(err as Error).message}</pre>`);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [chart, id, resolvedTheme]);

  const close = useCallback(() => {
    setZoomed(false);
    // The trigger remounts on close; focus it once React has put it back.
    requestAnimationFrame(() => triggerRef.current?.focus());
  }, []);

  // Only one SVG is in the DOM per state (inline OR lightbox), so there is no
  // duplicate-id copy to break the arrowhead/marker `url(#…)` references.
  return (
    <>
      {!zoomed && (
        <button
          ref={triggerRef}
          type="button"
          className="mermaid-fig"
          aria-label="Enlarge diagram"
          onClick={() => setZoomed(true)}
          // biome-ignore lint/security/noDangerouslySetInnerHtml: mermaid produces trusted SVG from author content
          dangerouslySetInnerHTML={{ __html: svg }}
        />
      )}
      {zoomed &&
        createPortal(
          <DiagramLightbox svg={svg} size={naturalSize(svg)} onClose={close} />,
          document.body,
        )}
    </>
  );
}
