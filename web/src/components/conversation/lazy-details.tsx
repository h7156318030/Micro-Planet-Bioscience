"use client";

import { useState, type DetailsHTMLAttributes, type ReactNode } from "react";

/** A <details> whose content is mounted the first time it opens and stays mounted after that.
 *  A closed section costs one summary line in the DOM, not its whole tree (a conversation with 140 steps had 9,000 nodes
 *  before, most of them inside closed sections). Open it and the content appears as before. */
export function LazyDetails({
  open,
  summary,
  summaryClassName,
  children,
  ...rest
}: Omit<DetailsHTMLAttributes<HTMLDetailsElement>, "open" | "children"> & {
  open?: boolean;
  summary: ReactNode;
  summaryClassName?: string;
  children: ReactNode;
}) {
  const [opened, setOpened] = useState(!!open);
  return (
    <details
      {...rest}
      open={open}
      onToggle={(e) => {
        if (e.currentTarget.open) setOpened(true);
      }}
    >
      <summary className={summaryClassName}>{summary}</summary>
      {opened ? children : null}
    </details>
  );
}
