import { useMutation, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type {
  ScheduleInput,
  ScheduleResponse,
} from "../types/parental-controls";

const controlsKey = (did: string) => ["parentalControls", did];

export function useSetSchedules(did: string) {
  const queryClient = useQueryClient();
  const mutation = useMutation<ScheduleResponse[], Error, ScheduleInput[]>({
    mutationFn: (schedules) =>
      apiFetch<ScheduleResponse[]>(`/api/v1/phones/${did}/schedule`, {
        method: "PUT",
        body: JSON.stringify({ schedules }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: controlsKey(did) });
    },
  });

  return {
    setSchedules: mutation.mutate,
    isPending: mutation.isPending,
    isSuccess: mutation.isSuccess,
    error: mutation.error,
    data: mutation.data,
    reset: mutation.reset,
  };
}

export function useRemoveSchedules(did: string) {
  const queryClient = useQueryClient();
  const mutation = useMutation<void, Error, void>({
    mutationFn: async () => {
      await apiFetch<void>(`/api/v1/phones/${did}/schedule`, {
        method: "DELETE",
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: controlsKey(did) });
    },
  });

  return {
    removeSchedules: mutation.mutate,
    isPending: mutation.isPending,
    error: mutation.error,
    reset: mutation.reset,
  };
}
