import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ApiError, apiFetch } from "../api/client";
import type {
  ScheduleInput,
  ScheduleResponse,
} from "../types/parental-controls";
import { controlsKey } from "./queryKeys";
import { useSettledMutate } from "./useSettledMutate";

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

  const setSchedules = useSettledMutate(mutation.mutateAsync);

  return {
    setSchedules,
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

  const removeSchedules = useSettledMutate(mutation.mutateAsync);

  return {
    removeSchedules,
    isPending: mutation.isPending,
    error: mutation.error,
    reset: mutation.reset,
  };
}

/**
 * Whether saving the hours failed because the server will not take hours
 * that end this late for the phone's timezone. The server has no code for
 * it, so this goes by the status and the one sentence it sends.
 */
export function endsTooLate(error: unknown): boolean {
  return (
    error instanceof ApiError &&
    error.status === 400 &&
    /earlier end time/i.test(error.message)
  );
}
