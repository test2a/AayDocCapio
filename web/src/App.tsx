import { useEffect, useRef } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { BrandLogo } from "@/components/layout/BrandLogo";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { setUnauthorizedHandler } from "@/lib/api";
import { queryKeys, useMe, usePreferences, useSession } from "@/lib/hooks";
import { useTheme } from "@/lib/theme";
import { LoginPage } from "@/pages/LoginPage";
import { OnboardingPage } from "@/pages/OnboardingPage";
import type { SessionResponse } from "@/types";

function LoadingScreen() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4">
      <div className="w-full max-w-md space-y-6" aria-label="Loading">
        <div className="flex justify-center">
          <BrandLogo logoClassName="h-12" />
        </div>
        <div className="space-y-3">
          <Skeleton className="h-6 w-2/3" />
          <Skeleton className="h-4 w-full" />
          <Skeleton className="h-10 w-full" />
        </div>
        <p className="text-center text-sm text-muted-foreground">
          Loading AayDocCapio…
        </p>
      </div>
    </div>
  );
}

function LoadErrorScreen({ onRetry }: { onRetry: () => void }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4">
      <div className="w-full max-w-md space-y-4">
        <div className="flex justify-center">
          <BrandLogo logoClassName="h-12" />
        </div>
        <Alert variant="destructive">
          <AlertTriangle aria-hidden="true" />
          <AlertTitle>Could not reach the server</AlertTitle>
          <AlertDescription>
            Check that AayDocCapio is running on this computer, then try
            again. If the server was just started, give it a few seconds.
          </AlertDescription>
        </Alert>
        <Button type="button" className="w-full" onClick={onRetry}>
          Try again
        </Button>
      </div>
    </div>
  );
}

/** Fetches server preferences once and applies the saved theme. */
function useServerThemeSync(enabled: boolean) {
  const { theme, setThemeLocal } = useTheme();
  const preferencesQuery = usePreferences(enabled);
  const applied = useRef(false);

  useEffect(() => {
    const serverTheme = preferencesQuery.data?.theme;
    if (!enabled || applied.current || !serverTheme) return;
    applied.current = true;
    if (serverTheme !== theme) {
      setThemeLocal(serverTheme);
    }
    // Only sync once per mount; later changes come from the controls.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled, preferencesQuery.data]);
}

function AuthenticatedApp({ session }: { session: SessionResponse }) {
  const queryClient = useQueryClient();
  const isTokenMode = session.auth_mode === "token" || session.auth_required;
  const meQuery = useMe(true);
  useServerThemeSync(Boolean(meQuery.data?.profile));

  if (meQuery.isPending) {
    return <LoadingScreen />;
  }

  if (meQuery.isError) {
    if (isTokenMode) {
      return (
        <LoginPage
          onSuccess={() => {
            void queryClient.invalidateQueries({ queryKey: queryKeys.session });
          }}
        />
      );
    }
    return <LoadErrorScreen onRetry={() => void meQuery.refetch()} />;
  }

  const profile = meQuery.data.profile;

  if (!profile) {
    return (
      <OnboardingPage
        onCreated={async () => {
          await Promise.all([
            queryClient.invalidateQueries({ queryKey: queryKeys.session }),
            queryClient.invalidateQueries({ queryKey: queryKeys.me }),
            queryClient.invalidateQueries({ queryKey: queryKeys.preferences }),
          ]);
        }}
      />
    );
  }

  return (
    <AppShell
      profile={profile}
      authMode={meQuery.data.auth_mode || session.auth_mode}
      isTokenMode={isTokenMode || meQuery.data.auth_mode === "token"}
    />
  );
}

export function App() {
  const queryClient = useQueryClient();
  const sessionQuery = useSession();

  // Any 401 from an authenticated endpoint sends the user back to the
  // sign-in screen (token mode). The session query then re-renders the
  // login page because it reports the user as signed out.
  useEffect(() => {
    setUnauthorizedHandler(() => {
      queryClient.removeQueries({
        predicate: (query) => query.queryKey[0] !== queryKeys.session[0],
      });
      void queryClient.invalidateQueries({ queryKey: queryKeys.session });
    });
    return () => setUnauthorizedHandler(null);
  }, [queryClient]);

  if (sessionQuery.isPending) {
    return <LoadingScreen />;
  }

  if (sessionQuery.isError) {
    return <LoadErrorScreen onRetry={() => void sessionQuery.refetch()} />;
  }

  const session = sessionQuery.data;
  const needsLogin =
    (session.auth_mode === "token" || session.auth_required) && !session.authenticated;

  if (needsLogin) {
    return (
      <LoginPage
        onSuccess={() => {
          void queryClient.invalidateQueries({ queryKey: queryKeys.session });
        }}
      />
    );
  }

  return <AuthenticatedApp session={session} />;
}
