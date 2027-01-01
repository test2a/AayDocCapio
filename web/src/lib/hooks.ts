import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";

export const queryKeys = {
  health: ["health"] as const,
  session: ["auth-session"] as const,
  me: ["me"] as const,
  nav: ["nav"] as const,
  registry: ["registry"] as const,
  overview: ["overview"] as const,
  preferences: ["preferences"] as const,
  branding: ["branding"] as const,
};

export function useHealth() {
  return useQuery({
    queryKey: queryKeys.health,
    queryFn: () => api.getHealth(),
    retry: false,
  });
}

export function useSession() {
  return useQuery({
    queryKey: queryKeys.session,
    queryFn: () => api.getSession(),
    retry: false,
  });
}

export function useMe(enabled = true) {
  return useQuery({
    queryKey: queryKeys.me,
    queryFn: () => api.getMe(),
    enabled,
    retry: false,
  });
}

export function useNav(enabled = true) {
  return useQuery({
    queryKey: queryKeys.nav,
    queryFn: () => api.getNav(),
    enabled,
    retry: false,
  });
}

export function useRegistry(enabled = true) {
  return useQuery({
    queryKey: queryKeys.registry,
    queryFn: () => api.getRegistry(),
    enabled,
    retry: false,
  });
}

export function useOverview(enabled = true) {
  return useQuery({
    queryKey: queryKeys.overview,
    queryFn: () => api.getOverview(),
    enabled,
    retry: false,
  });
}

export function usePreferences(enabled = true) {
  return useQuery({
    queryKey: queryKeys.preferences,
    queryFn: () => api.getPreferences(),
    enabled,
    retry: false,
  });
}

export function useBranding(enabled = true) {
  return useQuery({
    queryKey: queryKeys.branding,
    queryFn: () => api.getBranding(),
    enabled,
    retry: false,
  });
}
