import { useEffect, useState } from "react";

export type ThemeMode = "dark" | "light";

/** Current theme from the `dark` class fumadocs' provider puts on `<html>`. */
function readTheme(): ThemeMode {
  if (typeof document === "undefined") {
    return "dark";
  }
  return document.documentElement.classList.contains("dark") ? "dark" : "light";
}

/**
 * Reactive current theme, kept in sync with `<html class="dark">` changes.
 *
 * Observing the attribute rather than reading the provider's context keeps this
 * free of a `next-themes` import — that package is a transitive dependency of
 * fumadocs-ui, not a declared one, so pnpm's strict layout would not resolve it.
 */
export function useThemeMode(): ThemeMode {
  // Starts "dark" to match the prerendered HTML; the effect corrects it on mount.
  const [mode, setMode] = useState<ThemeMode>("dark");
  useEffect(() => {
    setMode(readTheme());
    const observer = new MutationObserver(() => setMode(readTheme()));
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["class"],
    });
    return () => observer.disconnect();
  }, []);
  return mode;
}
