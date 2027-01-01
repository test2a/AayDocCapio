import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

/**
 * Keeps a workspace's active tab in the URL (`?tab=downloads`) so Dashboard
 * shortcuts and deep links can open the right section. Switching tabs clears
 * any one-off `docType` preset.
 */
export function useWorkspaceTab<T extends string>(
  validTabs: readonly T[],
  fallback: T,
) {
  const [searchParams, setSearchParams] = useSearchParams();
  const requested = searchParams.get("tab");
  const requestedTab =
    requested && (validTabs as readonly string[]).includes(requested)
      ? (requested as T)
      : fallback;
  const [activeTab, setActiveTab] = useState<T>(requestedTab);

  useEffect(() => {
    setActiveTab(requestedTab);
  }, [requestedTab]);

  const selectTab = useCallback(
    (tab: T) => {
      setActiveTab(tab);
      setSearchParams(
        (current) => {
          const next = new URLSearchParams(current);
          next.set("tab", tab);
          next.delete("docType");
          return next;
        },
        { replace: true },
      );
    },
    [setSearchParams],
  );

  return {
    activeTab,
    selectTab,
    docType: searchParams.get("docType") ?? "",
  };
}
