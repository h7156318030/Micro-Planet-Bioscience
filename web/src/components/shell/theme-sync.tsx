"use client";

import { useEffect, useState } from "react";
import { getPrefs } from "@/lib/api";
import { BACKGROUND_EVENT, DARK_QUERY, applyLook, cachedBackground, cachedLook } from "@/lib/theme";

/** Applies the saved look on every page: from the cache at once, then from the server. With "auto", follows the system's light or dark
 *  setting while the page is open. Also shows the background picture the user chose in this browser, behind the page. */
export function ThemeSync() {
  const [background, setBackground] = useState<string | null>(null);

  useEffect(() => {
    const cached = cachedLook();
    if (cached) applyLook(cached);
    getPrefs()
      .then((v) => applyLook({ style: v.prefs.style, appearance: v.prefs.appearance, palette: v.prefs.palette }))
      .catch(() => {});
    const media = window.matchMedia(DARK_QUERY);
    const onSystemChange = () => {
      const root = document.documentElement;
      if (!root.dataset.appearance || root.dataset.appearance === "auto") root.dataset.scheme = media.matches ? "dark" : "light";
    };
    media.addEventListener("change", onSystemChange);
    return () => media.removeEventListener("change", onSystemChange);
  }, []);

  // The background: read once, then again whenever the settings page changes it.
  useEffect(() => {
    const read = () => {
      const picture = cachedBackground();
      setBackground(picture);
      if (picture) document.documentElement.dataset.bg = "image";
      else delete document.documentElement.dataset.bg;
    };
    read();
    window.addEventListener(BACKGROUND_EVENT, read);
    return () => window.removeEventListener(BACKGROUND_EVENT, read);
  }, []);

  if (!background) return null;
  // A fixed picture behind the page, with a veil of the paper colour so the text stays easy to read.
  return (
    <div
      aria-hidden="true"
      className="pointer-events-none fixed inset-0 z-0"
      style={{
        backgroundImage: `linear-gradient(color-mix(in srgb, var(--paper) 84%, transparent), color-mix(in srgb, var(--paper) 84%, transparent)), url("${background}")`,
        backgroundSize: "cover",
        backgroundPosition: "center",
      }}
    />
  );
}
