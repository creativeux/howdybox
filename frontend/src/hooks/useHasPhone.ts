import { useAuth } from "./useAuth";
import { useSelectedPhone } from "./useSelectedPhone";

/**
 * True once the household has a phone in service; false while it is still
 * setting one up. `undefined` while loading.
 */
export function useHasPhone(): boolean | undefined {
  const { user } = useAuth();
  const { dids, isLoading } = useSelectedPhone();
  if (!user?.has_provider_connection) return false;
  // The server says so directly. A number bought part-way through setup is
  // listed before its phone works, so the list alone would answer too early.
  if (user.setup_complete !== undefined) return user.setup_complete;
  if (isLoading) return undefined;
  return dids.length > 0;
}
