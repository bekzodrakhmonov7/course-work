import { forwardRef, type ButtonHTMLAttributes } from "react";
import { cn } from "@/lib/utils";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "ghost" | "destructive";
  size?: "sm" | "md" | "lg";
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = "primary", size = "md", disabled, children, ...props }, ref) => {
    return (
      <button
        ref={ref}
        disabled={disabled}
        className={cn(
          "inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-md font-medium transition-colors duration-150",
          "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent",
          "disabled:cursor-not-allowed disabled:opacity-45",
          variant === "primary" &&
            "bg-accent text-on-accent hover:bg-accent-hover",
          variant === "secondary" &&
            "border border-line-strong bg-white text-fg hover:bg-surface-muted",
          variant === "ghost" && "text-fg-muted hover:bg-surface-muted hover:text-fg",
          variant === "destructive" &&
            "border border-line-strong bg-white text-danger hover:border-danger/30 hover:bg-danger-subtle",
          size === "sm" && "h-7 px-2.5 text-xs",
          size === "md" && "h-8 px-3 text-sm",
          size === "lg" && "h-9 px-3.5 text-sm",
          className
        )}
        {...props}
      >
        {children}
      </button>
    );
  }
);

Button.displayName = "Button";
