import { useState, type FormEvent } from "react";
import { useMutation } from "@tanstack/react-query";
import { Eye, EyeOff, KeyRound, ShieldCheck } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { AuthShell } from "@/components/layout/AuthShell";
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
    <AuthShell
      branding={brandingQuery.data}
      headline="Client work, documents and deadlines in one calm place."
      description="Sign in to this AayDocCapio server from any device on the same local network. The desktop app and its vault stay where they are."
    >
      <Card>
        <CardHeader className="space-y-2">
          <CardTitle className="flex items-center gap-2 text-xl">
            <span className="flex size-9 items-center justify-center rounded-lg bg-primary/10 text-primary">
              <KeyRound className="size-5" aria-hidden="true" />
            </span>
            Sign in to {brandingQuery.data?.app_name?.trim() || "AayDocCapio"}
          </CardTitle>
          <CardDescription>
            Enter the access token set in the desktop app to continue in this
            browser.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit} noValidate className="space-y-5">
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
                  autoFocus
                  value={token}
                  onChange={(event) => setToken(event.target.value)}
                  placeholder="Enter access token"
                  aria-invalid={errorMessage ? true : undefined}
                  className="pr-12"
                />
                <button
                  type="button"
                  aria-label={showToken ? "Hide token" : "Show token"}
                  onClick={() => setShowToken((value) => !value)}
                  className="absolute right-1 top-1/2 inline-flex size-8 -translate-y-1/2 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {showToken ? (
                    <EyeOff className="size-4" aria-hidden="true" />
                  ) : (
                    <Eye className="size-4" aria-hidden="true" />
                  )}
                </button>
              </div>
            </div>

            <Button type="submit" size="lg" className="w-full" disabled={loginMutation.isPending}>
              {loginMutation.isPending ? "Signing in…" : "Sign in"}
            </Button>
          </form>

          <p className="mt-5 flex items-start gap-2 text-xs leading-relaxed text-muted-foreground">
            <ShieldCheck className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />
            The token is checked by the server on this computer. After you sign
            in, this browser stays signed in until you sign out.
          </p>
        </CardContent>
      </Card>
    </AuthShell>
  );
}
