import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type {
  AddContactRequest,
  ContactListResponse,
  ContactResponse,
  TimezoneOption,
} from "../types/parental-controls";
import { contactsKey, controlsKey } from "./queryKeys";
import { useSettledMutate } from "./useSettledMutate";

export function useAllowedContacts(did: string) {
  return useQuery({
    queryKey: contactsKey(did),
    queryFn: () =>
      apiFetch<ContactListResponse>(`/api/v1/phones/${did}/contacts`),
    enabled: !!did,
  });
}

export function useAddContact(did: string) {
  const queryClient = useQueryClient();
  const mutation = useMutation<ContactResponse, Error, AddContactRequest>({
    mutationFn: (body) =>
      apiFetch<ContactResponse>(`/api/v1/phones/${did}/contacts`, {
        method: "POST",
        body: JSON.stringify(body),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: contactsKey(did) });
      queryClient.invalidateQueries({ queryKey: controlsKey(did) });
    },
  });

  return {
    addContact: mutation.mutate,
    isPending: mutation.isPending,
    isSuccess: mutation.isSuccess,
    error: mutation.error,
    data: mutation.data,
    reset: mutation.reset,
  };
}

export function useSetContactEmergency(did: string) {
  const queryClient = useQueryClient();
  const mutation = useMutation<
    ContactResponse,
    Error,
    { contactId: string; emergency: boolean }
  >({
    mutationFn: ({ contactId, emergency }) =>
      apiFetch<ContactResponse>(
        `/api/v1/phones/${did}/contacts/${contactId}/emergency`,
        {
          method: "PUT",
          body: JSON.stringify({ emergency }),
        },
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: contactsKey(did) });
      queryClient.invalidateQueries({ queryKey: controlsKey(did) });
    },
  });

  const setEmergency = useSettledMutate(mutation.mutateAsync);

  return {
    setEmergency,
    isPending: mutation.isPending,
    error: mutation.error,
    reset: mutation.reset,
  };
}

export function useSupportedTimezones(did: string) {
  return useQuery({
    queryKey: ["timezones", did],
    queryFn: () =>
      apiFetch<TimezoneOption[]>(`/api/v1/phones/${did}/timezones`),
    enabled: !!did,
    staleTime: Infinity,
  });
}

export function useRemoveContact(did: string) {
  const queryClient = useQueryClient();
  const mutation = useMutation<void, Error, string>({
    mutationFn: async (contactId) => {
      await apiFetch<void>(`/api/v1/phones/${did}/contacts/${contactId}`, {
        method: "DELETE",
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: contactsKey(did) });
      queryClient.invalidateQueries({ queryKey: controlsKey(did) });
    },
  });

  return {
    removeContact: mutation.mutate,
    isPending: mutation.isPending,
    error: mutation.error,
    reset: mutation.reset,
  };
}
