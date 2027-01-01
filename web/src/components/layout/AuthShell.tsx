import type { ReactNode } from "react";
import { FolderLock, Scale, ShieldCheck, type LucideIcon } from "lucide-react";
import { BrandLogo } from "@/components/layout/BrandLogo";
import { ThemeToggle } from "@/components/layout/ThemeToggle";
import type { BrandingResponse } from "@/types";

interface AuthPoint {
  icon: LucideIcon;
  title: string;
  body: string;
}

interface AuthShellProps {
  branding?: BrandingResponse;
  headline: string;
  description: string;
  points?: AuthPoint[];
  children: ReactNode;
}

const DEFAULT_POINTS: AuthPoint[] = [
  {
    icon: FolderLock,
    title: "Client vault and files",
    body: "Passwords and dates of birth stay on this server and never travel back to the browser.",
  },
  {
    icon: Scale,
    title: "Deadlines and drafting",
    body: "Income Tax, GST and tribunal cases sit beside the templates and calendar you work from.",
  },
  {
    icon: ShieldCheck,
    title: "Built for your local network",
    body: "Use it from another device on this network while the desktop app keeps running.",
  },
];

export function AuthShell({
  branding,
  headline,
  description,
  points = DEFAULT_POINTS,
  children,
}: AuthShellProps) {
  return (
    <div className="relative min-h-screen bg-background">
      <div className="absolute right-4 top-4 z-20">
        <ThemeToggle persist={false} />
      </div>

      <div className="mx-auto grid min-h-screen max-w-[1440px] lg:grid-cols-[minmax(0,1.06fr)_minmax(0,0.94fr)]">
        <aside className="relative hidden overflow-hidden bg-brand-panel px-10 py-12 text-brand-panel-foreground lg:flex lg:flex-col lg:justify-between xl:px-16">
          <div className="relative z-10 inline-flex w-fit items-center rounded-xl bg-background px-4 py-3 shadow-sm">
            <BrandLogo branding={branding} logoClassName="h-8" showFirmName={false} />
          </div>

          <div className="relative z-10 max-w-xl py-12">
            <div className="mb-8 h-1 w-14 rounded-full bg-brand-line" aria-hidden="true" />
            <h2 className="text-balance text-4xl font-semibold leading-[1.12] tracking-[-0.025em] xl:text-5xl">
              {headline}
            </h2>
            <p className="mt-5 max-w-lg text-pretty text-base leading-relaxed text-brand-panel-foreground/80">
              {description}
            </p>

            <ul className="mt-10 space-y-5">
              {points.map(({ icon: Icon, title, body }) => (
                <li key={title} className="flex items-start gap-4">
                  <span
                    className="flex size-10 shrink-0 items-center justify-center rounded-lg border border-brand-panel-foreground/15 bg-brand-panel-foreground/5 text-brand-line"
                    aria-hidden="true"
                  >
                    <Icon className="size-5" />
                  </span>
                  <span className="min-w-0">
                    <span className="block text-sm font-semibold">{title}</span>
                    <span className="mt-1 block text-pretty text-sm leading-relaxed text-brand-panel-foreground/70">
                      {body}
                    </span>
                  </span>
                </li>
              ))}
            </ul>
          </div>

          <p className="relative z-10 text-xs text-brand-panel-foreground/60">
            AayDocCapio stays on this computer. The desktop app keeps working
            alongside this browser view.
          </p>
        </aside>

        <section className="flex min-h-screen items-center justify-center px-4 pb-14 pt-20 sm:px-8 lg:py-14">
          <div className="w-full max-w-md">
            <div className="mb-8 flex justify-center lg:hidden">
              <BrandLogo branding={branding} logoClassName="h-11" />
            </div>
            {children}
          </div>
        </section>
      </div>
    </div>
  );
}
