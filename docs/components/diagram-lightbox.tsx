"use client";

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

const MIN_SCALE = 0.2;
const MAX_SCALE = 4;
const STEP = 1.25;

/**
 * Natural size of a rendered chart, read from the `viewBox` Mermaid emits.
 *
 * Parsing the markup avoids measuring the DOM, so the first paint is already
 * at the right zoom instead of jumping once a layout effect measures it.
 */
export function naturalSize(svg: string): { width: number; height: number } | null {
  const box = /viewBox="([^"]+)"/.exec(svg);
  if (!box) {
    return null;
  }
  const [, , width, height] = box[1]
    .trim()
    .split(/[\s,]+/)
    .map(Number);
  return Number.isFinite(width) && Number.isFinite(height) && width > 0 && height > 0
    ? { width, height }
    : null;
}

const clamp = (value: number) => Math.min(MAX_SCALE, Math.max(MIN_SCALE, value));

interface Props {
  svg: string;
  /** Natural size, or null when the chart carries no usable viewBox. */
  size: { width: number; height: number } | null;
  onClose: () => void;
}

export function DiagramLightbox({ svg, size, onClose }: Props) {
  const stageRef = useRef<HTMLDivElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  // 0 means "not measured yet"; the layout effect below sets the opening zoom
  // before the browser paints.
  const [scale, setScale] = useState(0);

  /** Zoom about the centre of the stage, so the view does not jump. */
  const zoomTo = useCallback((next: number) => {
    setScale((current) => {
      const target = clamp(next);
      const stage = stageRef.current;
      if (stage && current > 0) {
        const ratio = target / current;
        const { scrollLeft, scrollTop, clientWidth, clientHeight } = stage;
        stage.scrollLeft = (scrollLeft + clientWidth / 2) * ratio - clientWidth / 2;
        stage.scrollTop = (scrollTop + clientHeight / 2) * ratio - clientHeight / 2;
      }
      return target;
    });
  }, []);

  // Centring is a one-shot: it happens when the opening zoom lands, and again
  // after Reset. Doing it on every zoom would fight zoomTo's anchoring.
  const needsCentring = useRef(true);

  // Open filling the stage width: a tall flowchart is then readable and simply
  // scrolls, which beats fitting it entirely and shrinking the text to nothing.
  const fitWidth = useCallback(() => {
    const stage = stageRef.current;
    needsCentring.current = true;
    if (!stage || !size) {
      setScale(1);
      return;
    }
    const available = stage.clientWidth - 32;
    setScale(clamp(available / size.width));
  }, [size]);

  useLayoutEffect(() => {
    fitWidth();
  }, [fitWidth]);

  useLayoutEffect(() => {
    const stage = stageRef.current;
    if (!stage || scale <= 0 || !needsCentring.current) {
      return;
    }
    needsCentring.current = false;
    stage.scrollLeft = (stage.scrollWidth - stage.clientWidth) / 2;
  }, [scale]);

  useEffect(() => {
    closeRef.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
        return;
      }
      if (event.key === "+" || event.key === "=") {
        zoomTo(scale * STEP);
      } else if (event.key === "-") {
        zoomTo(scale / STEP);
      } else if (event.key === "Tab") {
        // Keep focus inside the dialog.
        const focusable = panelRef.current?.querySelectorAll<HTMLElement>("button");
        if (!focusable?.length) {
          return;
        }
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        const target = event.shiftKey
          ? document.activeElement === first && last
          : document.activeElement === last && first;
        if (target) {
          event.preventDefault();
          target.focus();
        }
      }
    };
    document.addEventListener("keydown", onKey);
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = previousOverflow;
    };
  }, [onClose, scale, zoomTo]);

  // Ctrl/⌘ + wheel zooms, matching the gesture browsers already use for zoom;
  // a plain wheel keeps scrolling the stage.
  const onWheel = (event: React.WheelEvent) => {
    if (!event.ctrlKey && !event.metaKey) {
      return;
    }
    event.preventDefault();
    zoomTo(scale * (event.deltaY < 0 ? STEP : 1 / STEP));
  };

  // Drag to pan. Pointer capture keeps the gesture alive past the stage edge.
  const drag = useRef<{ x: number; y: number; left: number; top: number } | null>(null);

  const onPointerDown = (event: React.PointerEvent<HTMLDivElement>) => {
    if (event.button !== 0) {
      return;
    }
    const stage = event.currentTarget;
    drag.current = {
      x: event.clientX,
      y: event.clientY,
      left: stage.scrollLeft,
      top: stage.scrollTop,
    };
    stage.setPointerCapture(event.pointerId);
    stage.dataset.panning = "true";
  };

  const onPointerMove = (event: React.PointerEvent<HTMLDivElement>) => {
    const start = drag.current;
    if (!start) {
      return;
    }
    const stage = event.currentTarget;
    stage.scrollLeft = start.left - (event.clientX - start.x);
    stage.scrollTop = start.top - (event.clientY - start.y);
  };

  const endDrag = (event: React.PointerEvent<HTMLDivElement>) => {
    drag.current = null;
    delete event.currentTarget.dataset.panning;
  };

  const width = size && scale > 0 ? `${Math.round(size.width * scale)}px` : "100%";

  return (
    <div
      className="mermaid-modal"
      role="dialog"
      aria-modal="true"
      aria-label="Enlarged diagram"
      onClick={(event) => {
        // Only a click on the scrim itself dismisses — not one that bubbled
        // up from the toolbar or the chart.
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div className="mermaid-modal__bar" ref={panelRef}>
        <button
          type="button"
          className="mermaid-modal__btn"
          onClick={() => zoomTo(scale / STEP)}
          disabled={scale <= MIN_SCALE}
          aria-label="Zoom out"
        >
          −
        </button>
        <span className="mermaid-modal__zoom" aria-live="polite">
          {Math.round(scale * 100)}%
        </span>
        <button
          type="button"
          className="mermaid-modal__btn"
          onClick={() => zoomTo(scale * STEP)}
          disabled={scale >= MAX_SCALE}
          aria-label="Zoom in"
        >
          +
        </button>
        <button type="button" className="mermaid-modal__btn" onClick={fitWidth}>
          Reset
        </button>
        <button
          ref={closeRef}
          type="button"
          className="mermaid-modal__btn"
          onClick={onClose}
          aria-label="Close enlarged diagram"
        >
          Close
        </button>
      </div>
      <div
        className="mermaid-modal__stage"
        ref={stageRef}
        onWheel={onWheel}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={endDrag}
        onPointerCancel={endDrag}
      >
        <div
          className="mermaid-modal__canvas"
          style={{ width }}
          // biome-ignore lint/security/noDangerouslySetInnerHtml: mermaid produces trusted SVG from author content
          dangerouslySetInnerHTML={{ __html: svg }}
        />
      </div>
    </div>
  );
}
