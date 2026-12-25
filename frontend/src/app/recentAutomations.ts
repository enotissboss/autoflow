import { useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, unwrap } from "../api/client";
import type { RecentAutomation } from "../api/types";
import { writeStorage } from "../lib/storage";
import { useSpace } from "./space";

/**
 * «Недавние» — подсписок «Автоматизации» в меню слева (ТЗ «удобство», п. 9).
 * Хранятся на сервере: только существующие, доступные и текущего пространства — удалённые и чужие
 * сюда не попадают, список одинаков на всех устройствах.
 */
export type { RecentAutomation };

// Старый список жил в браузере и не знал об удалениях и группах — убираем его.
writeStorage("af.recentAutomations", null);

export const RECENT_KEY = ["recent-automations"] as const;

export function useRecentAutomations(): RecentAutomation[] {
  const space = useSpace();
  const query = useQuery({
    queryKey: [...RECENT_KEY, space],
    queryFn: () =>
      unwrap(api.GET("/api/v1/automations/recent", { params: { query: space ? { group_id: space } : {} } })),
    staleTime: 30_000,
  });
  return query.data ?? [];
}

/** Открыли редактор: запомнить на сервере и обновить «Недавние». */
export function useRememberOpened(id: string | undefined, enabled: boolean) {
  const qc = useQueryClient();
  useEffect(() => {
    if (!id || !enabled) return;
    api
      .POST("/api/v1/automations/{automation_id}/opened", { params: { path: { automation_id: id } } })
      .then(() => qc.invalidateQueries({ queryKey: RECENT_KEY }))
      .catch(() => undefined); // «Недавние» — удобство: ошибка не мешает редактору
  }, [id, enabled, qc]);
}
