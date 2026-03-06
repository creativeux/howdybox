from app.clients.voipms import VoipMsClient
from app.models.remediation import RemediationResult

# Fields from getSubAccounts that are read-only or not accepted by
# setSubAccount. Everything else is passed through unchanged.
_EXCLUDED_FIELDS: frozenset[str] = frozenset(
    {
        "account",
        "username",
    }
)


class RemediationRepository:
    async def get_sub_account_config(
        self, client: VoipMsClient, sub_account: str
    ) -> dict[str, str]:
        """Fetch the current sub-account config from VoIP.ms."""
        response = await client.get_sub_accounts(account=sub_account)
        if not response.accounts:
            msg = f"Sub-account '{sub_account}' not found"
            raise ValueError(msg)
        return response.accounts[0].model_dump()

    async def set_sub_account_max_expiry(
        self,
        client: VoipMsClient,
        config: dict[str, str],
        new_expiry: str,
    ) -> RemediationResult:
        """Update max_expiry on the sub-account via setSubAccount."""
        previous = config.get("max_expiry", "unknown")

        # Pass through all config fields except read-only ones,
        # overriding only max_expiry.
        params: dict[str, str] = {
            k: str(v) for k, v in config.items() if k not in _EXCLUDED_FIELDS
        }
        params["max_expiry"] = new_expiry

        await client.set_sub_account(**params)

        # Read-back verification: confirm the change took effect
        verify = await client.get_sub_accounts(account=config.get("account", ""))
        if not verify.accounts:
            return RemediationResult(
                action="fix_registration_interval",
                success=False,
                previous_value=str(previous),
                new_value=new_expiry,
                detail=(
                    "Verification failed: could not retrieve sub-account after update"
                ),
            )

        actual = verify.accounts[0].max_expiry
        if actual != new_expiry:
            return RemediationResult(
                action="fix_registration_interval",
                success=False,
                previous_value=str(previous),
                new_value=new_expiry,
                detail=(
                    f"Verification failed: max_expiry is still {actual} after update"
                ),
            )

        return RemediationResult(
            action="fix_registration_interval",
            success=True,
            previous_value=str(previous),
            new_value=new_expiry,
            detail=(f"Registration interval updated from {previous}s to {new_expiry}s"),
        )
