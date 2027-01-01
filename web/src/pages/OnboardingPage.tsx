import { useState, type FormEvent } from "react";
import { useMutation } from "@tanstack/react-query";
import { UserRound } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { BrandLogo } from "@/components/layout/BrandLogo";
import { ThemeToggle } from "@/components/layout/ThemeToggle";
import { ApiError, api } from "@/lib/api";
import { useBranding } from "@/lib/hooks";

interface OnboardingPageProps {
  onCreated: () => void;
}

export function OnboardingPage({ onCreated }: OnboardingPageProps) {
  const [name, setName] = useState("");
  const [validationError, setValidationError] = useState<string | null>(null);
  const brandingQuery = useBranding();

  const profileMutation = useMutation({
    mutationFn: (value: string) => api.createProfile(value),
    onSuccess: onCreated,
  });

  const errorMessage = validationError ??
    (profileMutation.error
      ? profileMutation.error instanceof ApiError
        ? profileMutation.error.message
        : "Your display name could not be saved. Please try again."
      : null);

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setValidationError(null);
    if (name.trim().length === 0) {
      setValidationError("Enter a display name to continue.");
      return;
    }
    profileMutation.mutate(name.trim());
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
              <UserRound className="size-5 text-primary" aria-hidden="true" />
              Welcome
            </CardTitle>
            <CardDescription>
              What should we call you in this browser? Your display name is
              saved with your preferences on this server.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSubmit} noValidate className="space-y-4">
              {errorMessage ? (
                <Alert variant="destructive">
                  <AlertTitle>Could not continue</AlertTitle>
                  <AlertDescription>{errorMessage}</AlertDescription>
                </Alert>
              ) : null}

              <div className="space-y-2">
                <Label htmlFor="display-name">Display name</Label>
                <Input
                  id="display-name"
                  name="displayName"
                  type="text"
                  autoComplete="name"
                  autoFocus
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  placeholder="e.g. Alex Morgan"
                  aria-invalid={errorMessage ? true : undefined}
                />
              </div>

              <Button type="submit" className="w-full" disabled={profileMutation.isPending}>
                {profileMutation.isPending ? "Saving…" : "Continue"}
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
