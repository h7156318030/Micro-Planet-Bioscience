"use client";

import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

/** The setup banners and the first-run redirect belong to the workspace; the chat window of the floating ball (/agent) shows none of them. */
export function HideOnAgent({ children }: { children: ReactNode }) {
  const path = usePathname();
  return path === "/agent" || path === "/agent/" ? null : <>{children}</>;
}
