import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, apiFetch } from "../api/client";
import type {
  ControlsStatusResponse,
  EnableControlsRequest,
  VoicemailOption,
} from "../types/parental-controls";
import { browserTimezone } from "../utils/browserTimezone";
import { controlsKey } from "./queryKeys";
import { useSettledMutate } from "./useSettledMutate";

export function useParentalControls(did: string) {
  const query = useQuery({
    queryKey: controlsKey(did),
    queryFn: () =>
      apiFetch<ControlsStatusResponse>(`/api/v1/phones/${did}/controls`),
    enabled: !!did,
  });

  const isNotConfigured =
    query.isError &&
    query.error instanceof ApiError &&
    query.error.status === 404;

  return { ...query, isNotConfigured };
}

export function useEnableControls(did: string) {
  const queryClient = useQueryClient();
  const mutation = useMutation<
    ControlsStatusResponse,
    Error,
    EnableControlsRequest
  >({
    // A phone being set up starts in the browser's timezone; the server
    // uses it only if it is one it supports, and only the first time.
    mutationFn: (body) =>
      apiFetch<ControlsStatusResponse>(
        `/api/v1/phones/${did}/controls/enable`,
        {
          method: "POST",
          body: JSON.stringify({ timezone: browserTimezone(), ...body }),
        },
      ),
    // Also on failure: a failed first enable leaves controls recorded off
    // (with the voicemail box), so the page moves from "turn on" to "off".
    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: controlsKey(did) });
    },
  });

  const enable = useSettledMutate(mutation.mutateAsync);

  return {
    enable,
    isPending: mutation.isPending,
    isSuccess: mutation.isSuccess,
    error: mutation.error,
    data: mutation.data,
    reset: mutation.reset,
  };
}

export function useVoicemails() {
  return useQuery({
    queryKey: ["account", "voicemails"],
    queryFn: () => apiFetch<VoicemailOption[]>("/api/v1/account/voicemails"),
  });
}

export function useSetAfterHoursAction(did: string) {
  const queryClient = useQueryClient();
  const mutation = useMutation<
    ControlsStatusResponse,
    Error,
    "voicemail" | "busy"
  >({
    mutationFn: (action) =>
      apiFetch<ControlsStatusResponse>(
        `/api/v1/phones/${did}/controls/after-hours`,
        {
          method: "PUT",
          body: JSON.stringify({ after_hours_action: action }),
        },
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: controlsKey(did) });
    },
  });

  const setAfterHoursAction = useSettledMutate(mutation.mutateAsync);

  return {
    setAfterHoursAction,
    isPending: mutation.isPending,
    error: mutation.error,
  };
}

export function useSetAllowAllCallers(did: string) {
  const queryClient = useQueryClient();
  const mutation = useMutation<ControlsStatusResponse, Error, boolean>({
    mutationFn: (allowAll) =>
      apiFetch<ControlsStatusResponse>(
        `/api/v1/phones/${did}/controls/allow-all`,
        {
          method: "PUT",
          body: JSON.stringify({ allow_all_callers: allowAll }),
        },
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: controlsKey(did) });
    },
  });

  const setAllowAllCallers = useSettledMutate(mutation.mutateAsync);

  return {
    setAllowAllCallers,
    isPending: mutation.isPending,
    error: mutation.error,
  };
}

export function useSetTimezone(did: string) {
  const queryClient = useQueryClient();
  const mutation = useMutation<ControlsStatusResponse, Error, string>({
    mutationFn: (timezone) =>
      apiFetch<ControlsStatusResponse>(`/api/v1/phones/${did}/timezone`, {
        method: "PUT",
        body: JSON.stringify({ timezone }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: controlsKey(did) });
    },
  });

  return {
    setTimezone: mutation.mutate,
    isPending: mutation.isPending,
    error: mutation.error,
    reset: mutation.reset,
  };
}

export function useSetLockInternational(did: string) {
  const queryClient = useQueryClient();
  const mutation = useMutation<ControlsStatusResponse, Error, boolean>({
    mutationFn: (lockIntl) =>
      apiFetch<ControlsStatusResponse>(
        `/api/v1/phones/${did}/controls/lock-international`,
        {
          method: "PUT",
          body: JSON.stringify({ lock_international: lockIntl }),
        },
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: controlsKey(did) });
    },
  });

  const setLockInternational = useSettledMutate(mutation.mutateAsync);

  return {
    setLockInternational,
    isPending: mutation.isPending,
    error: mutation.error,
  };
}

export function useDisableControls(did: string) {
  const queryClient = useQueryClient();
  const mutation = useMutation<ControlsStatusResponse, Error, void>({
    mutationFn: () =>
      apiFetch<ControlsStatusResponse>(
        `/api/v1/phones/${did}/controls/disable`,
        {
          method: "POST",
        },
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: controlsKey(did) });
    },
  });

  const disable = useSettledMutate(mutation.mutateAsync);

  return {
    disable,
    isPending: mutation.isPending,
    isSuccess: mutation.isSuccess,
    error: mutation.error,
    data: mutation.data,
    reset: mutation.reset,
  };
}
