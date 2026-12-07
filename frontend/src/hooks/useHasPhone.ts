import { useAuth } from "./useAuth";
import { useSelectedPhone } from "./useSelectedPhone";

/** True once the household has a phone to show. `undefined` while loading. */
export function useHasPhone(): boolean | undefined {
  const { user } = useAuth();
  const { dids, isLoading } = useSelectedPhone();
  if (!user?.has_provider_connection) return false;
  if (isLoading) return undefined;
  return dids.length > 0;
}
