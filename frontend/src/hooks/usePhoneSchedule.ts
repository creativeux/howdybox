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
 * Whether saving the hours failed because the server will not take them for
 * the phone's timezone: they end too late west of US Eastern, or start too
 * early east of it. The server has no code for it and sends one sentence for
 * both, so this goes by the status and that sentence; which side is at fault
 * is worked out from the hours (`ringHoursFault` in utils/schedule.ts).
 */
export function hoursTurnedDown(error: unknown): boolean {
  return (
    error instanceof ApiError &&
    error.status === 400 &&
    // The sentence belongs to `ScheduleWrapsMidnightError` in
    // backend/app/services/parental_controls.py (sent as the 400's detail by
    // backend/app/routers/parental_controls.py). If it is reworded there,
    // this must follow; WhenItRings.test.tsx quotes it in full.
    /earlier end time/i.test(error.message)
  );
}
