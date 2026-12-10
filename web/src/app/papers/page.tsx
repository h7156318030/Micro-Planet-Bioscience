"use client";

import { useEffect } from "react";

/** The paper library is the Papers tab of the Library page now. The old address goes there, with the same papers. */
export default function PapersRedirect() {
  useEffect(() => {
    window.location.replace("/knowledge?tab=papers");
  }, []);
  return null;
}
