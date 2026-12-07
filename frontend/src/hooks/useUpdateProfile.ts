import { useMutation } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { UserResponse } from "../api/generated/models";
import { useAuth } from "./useAuth";

/** Change the signed-in person's name. */
export function useUpdateProfile() {
  const { refreshUser } = useAuth();
  const mutation = useMutation<UserResponse, Error, string>({
    mutationFn: (name) =>
      apiFetch<UserResponse>("/auth/me", {
        method: "PATCH",
        body: JSON.stringify({ name }),
      }),
    onSuccess: () => refreshUser(),
  });
  return {
    updateName: mutation.mutate,
    isPending: mutation.isPending,
    isError: mutation.isError,
    reset: mutation.reset,
  };
}
