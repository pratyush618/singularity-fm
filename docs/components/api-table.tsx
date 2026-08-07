"use client";

import { type ComponentProps, useCallback, useEffect, useRef, useState } from "react";

/**
 * The table used throughout the docs.
 *
 * Reference pages carry wide four-column tables that cannot shrink to a phone
 * without becoming unreadable, so the table scrolls inside its own box rather
 * than stretching the page. Because a horizontally scrolled table gives no hint
 * that content continues past the edge, the sides fade while there is more to
 * reach — the affordance a plain `overflow-x: auto` is missing.
 *
 * Registered as the `table` element in mdx-components, so every Markdown table
 * gets this automatically and pages stay plain Markdown.
 */
export function APITable(props: ComponentProps<"table">) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const [edges, setEdges] = useState({ start: false, end: false });

  const sync = useCallback(() => {
    const el = scrollRef.current;
    if (!el) {
      return;
    }
    const max = el.scrollWidth - el.clientWidth;
    // A sub-pixel gap is not real overflow; the tolerance stops the fade
    // flickering on fractional layout widths.
    setEdges({ start: el.scrollLeft > 1, end: el.scrollLeft < max - 1 });
  }, []);

  useEffect(() => {
    const el = scrollRef.current;
    if (!el) {
      return;
    }
    sync();
    const observer = new ResizeObserver(sync);
    observer.observe(el);
    // The table itself changes width on font load, not just the container.
    if (el.firstElementChild) {
      observer.observe(el.firstElementChild);
    }
    return () => observer.disconnect();
  }, [sync]);

  return (
    <div className="api-table" data-fade-start={edges.start} data-fade-end={edges.end}>
      <div className="api-table__scroll" ref={scrollRef} onScroll={sync}>
        <table {...props} />
      </div>
    </div>
  );
}
