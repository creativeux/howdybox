"""VoIP.ms remediation repository — provider-scoped translator + commands.

Owns the VoIP.ms client for sub-account registration settings: reads the current
``max_expiry`` and drives it to a target via an idempotent set-then-verify
command. Implements ``RemediationRepository``.
"""

from typing import NoReturn

from app.models.remediation import MaxExpiryOutcome
from app.repositories.protocols import (
    ProviderLookupError,
    RemediationRepository,
)
from app.repositories.voipms.errors import (
    classify_scoped_error,
    describe_provider_error,
)
from app.repositories.voipms.scope import VoipMsAccess, refresh_billing_date
from app.repositories.voipms.write_reliability import retry_once_if_indeterminate

# Fields from getSubAccounts that are read-only or not accepted by
# setSubAccount. Everything else is passed through unchanged.
_EXCLUDED_FIELDS: frozenset[str] = frozenset(
    {
        "account",
        "username",
    }
)


class VoipMsRemediationRepository(RemediationRepository):
    """Implements ``RemediationRepository`` against VoIP.ms."""

    def __init__(self, access: VoipMsAccess, *, owns_client: bool = True) -> None:
        # Keyed by an owned sub-account only (WS1 own-check): no scope needed.
        self._client = access.client
        # False when a BoundProvider owns the client (it closes it once).
        self._owns_client = owns_client

    async def close(self) -> None:
        if self._owns_client:
            await self._client.close()

    async def get_max_expiry(self, sub_account: str) -> str:
        config = await self._get_config(sub_account)
        return str(config.get("max_expiry", ""))

    async def ensure_max_expiry(
        self, sub_account: str, target: str
    ) -> MaxExpiryOutcome:
        config = await self._get_config(sub_account)
        previous = str(config.get("max_expiry", "unknown"))

        # Idempotent: already at target ⇒ no write (preserves call count).
        if previous == target:
            return MaxExpiryOutcome(
                previous=previous, changed=False, verified=True, actual=previous
            )

        # Pass through all config fields except read-only ones, overriding
        # only max_expiry.
        params: dict[str, str] = {
            k: str(v) for k, v in config.items() if k not in _EXCLUDED_FIELDS
        }
        params["max_expiry"] = target
        params = refresh_billing_date(params)

        try:
            await retry_once_if_indeterminate(
                "setSubAccount", lambda: self._client.set_sub_account(**params)
            )
            verify = await self._client.get_sub_accounts(
                account=config.get("account", "")
            )
        except Exception as exc:
            self._raise_domain(exc)

        # None distinguishes "read-back returned no account" from a value
        # mismatch — the two produce different failure messages downstream.
        actual = verify.accounts[0].max_expiry if verify.accounts else None
        return MaxExpiryOutcome(
            previous=previous,
            changed=True,
            verified=actual == target,
            actual=actual,
        )

    async def _get_config(self, sub_account: str) -> dict[str, str]:
        try:
            response = await self._client.get_sub_accounts(account=sub_account)
        except Exception as exc:
            self._raise_domain(exc)
        # Only the exact line asked for: a lookup key the provider reads
        # differently (e.g. as a reseller client) must never yield another
        # household's sub-account.
        if not response.accounts or response.accounts[0].account != sub_account:
            raise ValueError(f"Sub-account '{sub_account}' not found")
        return response.accounts[0].model_dump()

    @staticmethod
    def _raise_domain(exc: BaseException) -> NoReturn:
        kind = classify_scoped_error(exc)
        if kind is not None:
            raise ProviderLookupError(kind, describe_provider_error(exc)) from exc
        raise exc
