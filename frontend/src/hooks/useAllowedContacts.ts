import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type {
  AddContactRequest,
  ContactListResponse,
  ContactResponse,
} from "../types/parental-controls";

const contactsKey = (did: string) => ["allowedContacts", did];
const controlsKey = (did: string) => ["parentalControls", did];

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
