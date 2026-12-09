import type { ButtonHTMLAttributes } from "react";

import { cn } from "@/lib/cn";

type Variant = "primary" | "secondary" | "quiet";

const styles: Record<Variant, string> = {
  primary: "bg-accent text-paper hover:bg-accent/90",
  secondary: "border border-ink/15 bg-paper text-ink hover:bg-ink/5",
  quiet: "border border-paper/30 bg-transparent text-paper hover:bg-paper/10",
};

export function Button({
  variant = "primary",
  className,
  type = "button",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return (
    <button
      type={type}
      className={cn(
        "inline-flex min-h-11 items-center justify-center rounded-md px-4 py-2 text-sm font-semibold disabled:opacity-50",
        styles[variant],
        className,
      )}
      {...props}
    />
  );
}
