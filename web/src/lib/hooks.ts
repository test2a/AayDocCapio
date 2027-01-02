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
  clientsHistory: (year: string) => ["clients-history", year] as const,
  clientHistory: (id: string) => ["client-history", id] as const,
  jobsOptions: ["jobs-options"] as const,
  jobs: ["jobs"] as const,
  job: (id: string) => ["job", id] as const,
  fileFolders: (clientId: string) => ["file-folders", clientId] as const,
  files: (clientId: string, folder: string) =>
    ["files", clientId, folder] as const,
  returnStatus: (year: string) => ["return-status", year] as const,
  incomeTaxChallans: (clientId: string, year: string) =>
    ["income-tax-challans", clientId, year] as const,
  tdsChallans: (clientId: string, year: string) =>
    ["tds-challans", clientId, year] as const,
  gstOverview: (clientId: string, fy: string) =>
    ["gst-overview", clientId, fy] as const,
  gstFetchOptions: (clientId: string, fy: string) =>
    ["gst-fetch-options", clientId, fy] as const,
  gstPreview: (clientId: string, reportCode: string, period: string, gstin: string, fy: string) =>
    ["gst-preview", clientId, reportCode, period, gstin, fy] as const,
  litigation: ["litigation"] as const,
  mailOptions: ["mail-options"] as const,
  activity: (limit: number) => ["activity", limit] as const,
  incomeTaxProceedings: ["income-tax-proceedings"] as const,
  gstProceedings: ["gst-proceedings"] as const,
  incomeTaxProceedingsSync: ["income-tax-proceedings-sync"] as const,
  gstProceedingsSync: ["gst-proceedings-sync"] as const,
  gstPreviewYear: (clientId: string, reportCode: string, fy: string, gstin: string) =>
    ["gst-preview-year", clientId, reportCode, fy, gstin] as const,
  computationOptions: ["computation-options"] as const,
  computation: (clientId: string, yearType: string, value: string) =>
    ["computation", clientId, yearType, value] as const,
  draftingOverview: ["drafting-overview"] as const,
  draftingDraft: (id: string) => ["drafting-draft", id] as const,
  draftingContext: (caseUid: string, matterId: string) =>
    ["drafting-context", caseUid, matterId] as const,
  settings: ["settings"] as const,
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

export function useClientsHistory(year = "", enabled = true) {
  return useQuery({
    queryKey: queryKeys.clientsHistory(year),
    queryFn: () => api.getClientsHistory(year),
    enabled,
    retry: false,
  });
}

export function useClientHistory(id: string | null | undefined, enabled = true) {
  return useQuery({
    queryKey: queryKeys.clientHistory(id ?? ""),
    queryFn: () => api.getClientHistory(id as string),
    enabled: Boolean(id) && enabled,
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

export function useReturnStatus(year = "") {
  return useQuery({
    queryKey: queryKeys.returnStatus(year || "all"),
    queryFn: () => api.getReturnStatus(year || undefined),
    retry: false,
  });
}

export function useIncomeTaxChallans(clientId = "", year = "") {
  return useQuery({
    queryKey: queryKeys.incomeTaxChallans(clientId, year),
    queryFn: () =>
      api.getIncomeTaxChallans({
        clientId: clientId || undefined,
        year: year || undefined,
      }),
    retry: false,
  });
}

export function useTdsChallans(clientId = "", year = "") {
  return useQuery({
    queryKey: queryKeys.tdsChallans(clientId, year),
    queryFn: () =>
      api.getTdsChallans({
        clientId: clientId || undefined,
        year: year || undefined,
      }),
    retry: false,
  });
}

export function useGstOverview(clientId: string | null | undefined, fy = "") {
  return useQuery({
    queryKey: queryKeys.gstOverview(clientId ?? "", fy),
    queryFn: () => api.getGstOverview(clientId as string, fy || undefined),
    enabled: Boolean(clientId),
    retry: false,
  });
}

export function useGstFetchOptions(
  clientId: string | null | undefined,
  fy = "",
) {
  return useQuery({
    queryKey: queryKeys.gstFetchOptions(clientId ?? "", fy),
    queryFn: () => api.getGstFetchOptions(clientId as string, fy || undefined),
    enabled: Boolean(clientId) && Boolean(fy),
    retry: false,
  });
}

export function useGstPreview(
  enabled: boolean,
  params: {
    clientId: string;
    reportCode: string;
    period: string;
    gstin: string;
    fy?: string;
  },
) {
  return useQuery({
    queryKey: queryKeys.gstPreview(
      params.clientId,
      params.reportCode,
      params.period,
      params.gstin,
      params.fy ?? "",
    ),
    queryFn: () => api.getGstPreview(params),
    enabled,
    retry: false,
  });
}

export function useLitigation() {
  return useQuery({
    queryKey: queryKeys.litigation,
    queryFn: () => api.getLitigation(),
    retry: false,
  });
}

export function useMailOptions() {
  return useQuery({
    queryKey: queryKeys.mailOptions,
    queryFn: () => api.getMailOptions(),
    retry: false,
  });
}

export function useActivity(limit = 200) {
  return useQuery({
    queryKey: queryKeys.activity(limit),
    queryFn: () => api.getActivity(limit),
    retry: false,
  });
}

export function useIncomeTaxProceedings() {
  return useQuery({
    queryKey: queryKeys.incomeTaxProceedings,
    queryFn: () => api.getIncomeTaxProceedings(),
    retry: false,
  });
}

export function useGstProceedings() {
  return useQuery({
    queryKey: queryKeys.gstProceedings,
    queryFn: () => api.getGstProceedings(),
    retry: false,
  });
}

export function useIncomeTaxProceedingsSync() {
  return useQuery({
    queryKey: queryKeys.incomeTaxProceedingsSync,
    queryFn: () => api.getIncomeTaxProceedingsSync(),
    retry: false,
  });
}

export function useGstProceedingsSync() {
  return useQuery({
    queryKey: queryKeys.gstProceedingsSync,
    queryFn: () => api.getGstProceedingsSync(),
    retry: false,
  });
}

export function useGstPreviewYear(
  enabled: boolean,
  params: {
    clientId: string;
    reportCode: string;
    fy: string;
    gstin?: string;
  },
) {
  return useQuery({
    queryKey: queryKeys.gstPreviewYear(
      params.clientId,
      params.reportCode,
      params.fy,
      params.gstin ?? "",
    ),
    queryFn: () => api.getGstPreviewYear(params),
    enabled,
    retry: false,
  });
}

export function useComputationOptions() {
  return useQuery({
    queryKey: queryKeys.computationOptions,
    queryFn: () => api.getComputationOptions(),
    retry: false,
  });
}

export function useComputation(
  enabled: boolean,
  params: { clientId: string; yearType: string; value: string },
) {
  return useQuery({
    queryKey: queryKeys.computation(
      params.clientId,
      params.yearType,
      params.value,
    ),
    queryFn: () => api.getComputation(params),
    enabled:
      enabled && Boolean(params.clientId) && Boolean(params.yearType) && Boolean(params.value),
    retry: false,
  });
}

export function useDraftingOverview() {
  return useQuery({
    queryKey: queryKeys.draftingOverview,
    queryFn: () => api.getDraftingOverview(),
    retry: false,
  });
}

export function useDraftingDraft(id: string | null | undefined, enabled = true) {
  return useQuery({
    queryKey: queryKeys.draftingDraft(id ?? ""),
    queryFn: () => api.getDraftingDraft(id as string),
    enabled: Boolean(id) && enabled,
    retry: false,
  });
}

export function useDraftingContext(caseUid: string, matterId: string) {
  return useQuery({
    queryKey: queryKeys.draftingContext(caseUid, matterId),
    queryFn: () => api.getDraftingContext({ caseUid, matterId }),
    enabled: Boolean(caseUid) || Boolean(matterId),
    retry: false,
  });
}

export function useSettings(enabled = true) {
  return useQuery({
    queryKey: queryKeys.settings,
    queryFn: () => api.getSettings(),
    enabled,
    retry: false,
  });
}
