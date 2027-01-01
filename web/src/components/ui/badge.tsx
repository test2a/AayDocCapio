import type { HTMLAttributes } from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-[11px] font-medium leading-5 transition-colors focus:outline-none focus:ring-2 focus:ring-ring focus:ring-offset-2",
  {
    variants: {
      variant: {
        default:
          "border-transparent bg-primary text-primary-foreground",
        secondary:
          "border-transparent bg-secondary text-secondary-foreground",
        outline: "border-input/80 text-foreground",
        gold: "border-transparent bg-accent text-accent-foreground",
        info: "border-transparent bg-info/15 text-info dark:bg-info/20",
        success:
          "border-emerald-700/20 bg-emerald-100 text-emerald-900 dark:border-emerald-400/20 dark:bg-emerald-950 dark:text-emerald-200",
        warning:
          "border-amber-700/20 bg-amber-100 text-amber-950 dark:border-amber-400/20 dark:bg-amber-950 dark:text-amber-200",
        destructive:
          "border-transparent bg-destructive text-destructive-foreground",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  },
);

export interface BadgeProps
  extends HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

function Badge({ className, variant, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />;
}

export { Badge, badgeVariants };
