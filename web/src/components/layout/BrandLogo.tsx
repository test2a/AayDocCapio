import { useTheme } from "@/lib/theme";
import { cn } from "@/lib/utils";
import type { BrandingResponse } from "@/types";

interface BrandLogoProps {
  branding?: BrandingResponse;
  /** Show the firm name under the app name. */
  showFirmName?: boolean;
  className?: string;
  logoClassName?: string;
}

const DEFAULT_APP_NAME = "AayDocCapio";

/**
 * Brand lockup used in the sidebar and on the sign-in/onboarding screens.
 * Prefers the server-provided logo URL; otherwise uses the bundled
 * light/dark SVG that matches the active theme.
 */
export function BrandLogo({
  branding,
  showFirmName = true,
  className,
  logoClassName,
}: BrandLogoProps) {
  const { resolvedTheme } = useTheme();
  const appName = branding?.app_name?.trim() ? branding.app_name : DEFAULT_APP_NAME;
  const logoSrc =
    branding?.logo_url && branding.logo_url.trim().length > 0
      ? branding.logo_url
      : resolvedTheme === "dark"
        ? "/brand/AayDoc-Capio-Dark.svg"
        : "/brand/AayDoc-Capio-Light.svg";

  return (
    <div className={cn("flex min-w-0 flex-col gap-1", className)}>
      <img
        src={logoSrc}
        alt={appName}
        className={cn("h-9 w-auto max-w-full object-contain object-left", logoClassName)}
      />
      {showFirmName && branding?.firm_name?.trim() ? (
        <p className="truncate text-xs text-muted-foreground">{branding.firm_name}</p>
      ) : null}
    </div>
  );
}
