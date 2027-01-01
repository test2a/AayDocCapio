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
  clients: ["clients"] as const,
  clientsMeta: ["clients-meta"] as const,
  jobsOptions: ["jobs-options"] as const,
  jobs: ["jobs"] as const,
  job: (id: string) => ["job", id] as const,
  fileFolders: (clientId: string) => ["file-folders", clientId] as const,
  files: (clientId: string, folder: string) =>
    ["files", clientId, folder] as const,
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

export function useClients(enabled = true) {
  return useQuery({
    queryKey: queryKeys.clients,
    queryFn: () => api.getClients(),
    enabled,
    retry: false,
  });
}

export function useClientsMeta(enabled = true) {
  return useQuery({
    queryKey: queryKeys.clientsMeta,
    queryFn: () => api.getClientsMeta(),
    enabled,
    retry: false,
  });
}

export function useJobsOptions(enabled = true) {
  return useQuery({
    queryKey: queryKeys.jobsOptions,
    queryFn: () => api.getJobsOptions(),
    enabled,
    retry: false,
  });
}

export function useJobs(enabled = true) {
  return useQuery({
    queryKey: queryKeys.jobs,
    queryFn: () => api.getJobs(20),
    enabled,
    retry: false,
  });
}

export function useJob(id: string | null | undefined, enabled = true) {
  return useQuery({
    queryKey: queryKeys.job(id ?? ""),
    queryFn: () => api.getJob(id as string),
    enabled: Boolean(id) && enabled,
    retry: false,
  });
}

export function useFileFolders(clientId: string | null | undefined, enabled = true) {
  return useQuery({
    queryKey: queryKeys.fileFolders(clientId ?? ""),
    queryFn: () => api.getFileFolders(clientId as string),
    enabled: Boolean(clientId) && enabled,
    retry: false,
  });
}

export function useFiles(
  clientId: string | null | undefined,
  folder: string | null | undefined,
  enabled = true,
) {
  return useQuery({
    queryKey: queryKeys.files(clientId ?? "", folder ?? ""),
    queryFn: () => api.listFiles(clientId as string, folder as string),
    enabled: Boolean(clientId) && Boolean(folder) && enabled,
    retry: false,
  });
}
