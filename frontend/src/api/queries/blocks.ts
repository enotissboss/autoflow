import { useQuery } from "@tanstack/react-query";
import { api, unwrap } from "../client";

export function useBlocks() {
  return useQuery({
    queryKey: ["blocks"],
    queryFn: () => unwrap(api.GET("/api/v1/blocks")),
    staleTime: 5 * 60_000,
  });
}
