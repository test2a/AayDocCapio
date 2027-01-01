import { useState, type FormEvent } from "react";
import { useMutation } from "@tanstack/react-query";
import { Eye, EyeOff, KeyRound, ShieldCheck } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { BrandLogo } from "@/components/layout/BrandLogo";
import { ThemeToggle } from "@/components/layout/ThemeToggle";
import { ApiError, api } from "@/lib/api";
import { useBranding } from "@/lib/hooks";

interface LoginPageProps {
  onSuccess: () => void;
}

export function LoginPage({ onSuccess }: LoginPageProps) {
  const [token, setToken] = useState("");
  const [showToken, setShowToken] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);

  // Branding is an authenticated endpoint; on this screen it usually
  // fails and the bundled defaults are used instead.
  const brandingQuery = useBranding(false);

  const loginMutation = useMutation({
    mutationFn: (value: string) => api.login(value),
    onSuccess,
  });

  const errorMessage = validationError ??
    (loginMutation.error
      ? loginMutation.error instanceof ApiError
        ? loginMutation.error.message
        : "Sign-in did not work. Please try again."
      : null);

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setValidationError(null);
    if (token.trim().length === 0) {
      setValidationError("Enter the access token to continue.");
      return;
    }
    loginMutation.mutate(token);
  }

  return (
    <div className="relative flex min-h-screen items-center justify-center bg-background px-4 py-10">
      <div className="absolute right-4 top-4">
        <ThemeToggle persist={false} />
      </div>
      <div className="w-full max-w-md">
        <div className="mb-6 flex justify-center">
          <BrandLogo branding={brandingQuery.data} logoClassName="h-12" />
        </div>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <KeyRound className="size-5 text-primary" aria-hidden="true" />
              Sign in to {brandingQuery.data?.app_name?.trim() || "AayDocCapio"}
            </CardTitle>
            <CardDescription>
              Enter the access token set in the desktop app to continue in
              this browser.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSubmit} noValidate className="space-y-4">
              {errorMessage ? (
                <Alert variant="destructive">
                  <AlertTitle>Could not sign in</AlertTitle>
                  <AlertDescription>{errorMessage}</AlertDescription>
                </Alert>
              ) : null}

              <div className="space-y-2">
                <Label htmlFor="token">Access token</Label>
                <div className="relative">
                  <Input
                    id="token"
                    name="token"
                    type={showToken ? "text" : "password"}
                    autoComplete="current-password"
                    value={token}
                    onChange={(event) => setToken(event.target.value)}
                    placeholder="Enter access token"
                    aria-invalid={errorMessage ? true : undefined}
                    className="pr-10"
                  />
                  <button
                    type="button"
                    aria-label={showToken ? "Hide token" : "Show token"}
                    onClick={() => setShowToken((value) => !value)}
                    className="absolute right-1 top-1/2 inline-flex size-7 -translate-y-1/2 items-center justify-center rounded-sm text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    {showToken ? (
                      <EyeOff className="size-4" aria-hidden="true" />
                    ) : (
                      <Eye className="size-4" aria-hidden="true" />
                    )}
                  </button>
                </div>
              </div>

              <Button type="submit" className="w-full" disabled={loginMutation.isPending}>
                {loginMutation.isPending ? "Signing in…" : "Sign in"}
              </Button>
            </form>

            <p className="mt-4 flex items-start gap-2 text-xs leading-relaxed text-muted-foreground">
              <ShieldCheck className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              The token is checked by the server on this computer. After you
              sign in, this browser stays signed in until you sign out.
            </p>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
