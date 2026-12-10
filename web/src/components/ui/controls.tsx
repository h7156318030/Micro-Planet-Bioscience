import type { ButtonHTMLAttributes, ReactNode } from "react";
import { Icon, type IconName } from "@/components/ui/icon";

/** The three button roles of the app: primary (the one action of a place), secondary (outline), ghost (text only). Two sizes.
 *  Every button in the new shell uses these, so the same action looks the same wherever it sits (UI kit, 2026-11-13). */
export type ButtonVariant = "primary" | "secondary" | "ghost";
export type ButtonSize = "sm" | "md";

const VARIANT: Record<ButtonVariant, string> = {
  primary: "bg-accent text-white shadow-sm hover:opacity-90 dark:text-black",
  secondary: "border border-line bg-card text-ink hover:border-accent",
  ghost: "text-soft hover:bg-card hover:text-ink",
};
const SIZE: Record<ButtonSize, string> = {
  sm: "rounded-full px-3 py-1 text-xs",
  md: "rounded-xl px-3.5 py-2 text-sm font-medium",
};

/** The class string for a button, for places that style a link or a label the same way. */
export function buttonClass({ variant = "secondary", size = "md", block = false }: { variant?: ButtonVariant; size?: ButtonSize; block?: boolean } = {}) {
  return [
    "inline-flex items-center justify-center gap-2 transition-colors disabled:cursor-not-allowed disabled:opacity-40",
    VARIANT[variant],
    SIZE[size],
    block ? "w-full" : "",
  ].join(" ");
}

export function Button({
  variant,
  size,
  block,
  className = "",
  type = "button",
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: ButtonVariant; size?: ButtonSize; block?: boolean }) {
  return <button type={type} {...rest} className={`${buttonClass({ variant, size, block })} ${className}`} />;
}

/** A round button with only an icon. The label is required: it is the tooltip and the name for screen readers. */
export function IconButton({
  icon,
  label,
  active = false,
  className = "",
  ...rest
}: Omit<ButtonHTMLAttributes<HTMLButtonElement>, "children"> & { icon: IconName; label: string; active?: boolean }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      {...rest}
      className={`grid h-8 w-8 place-items-center rounded-full text-soft transition-colors hover:bg-card hover:text-ink disabled:opacity-40 ${
        active ? "text-accent" : ""
      } ${className}`}
    >
      <Icon name={icon} size={18} />
    </button>
  );
}

/** A selectable pill: a filter, a view or a mode. Selected is accent-filled text; unselected is outline. */
export function Chip({
  selected = false,
  children,
  className = "",
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { selected?: boolean; children: ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      {...rest}
      className={`rounded-full border px-2.5 py-0.5 text-xs transition-colors ${
        selected ? "border-accent bg-accent-soft text-accent" : "border-line text-soft hover:border-accent"
      } ${className}`}
    >
      {children}
    </button>
  );
}
