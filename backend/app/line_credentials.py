"""Who holds a phone line's credentials: the household, or the deployment.

A self-hosted household types its line's username, password and server into
its own adapter, so core shows them. A deployment that sets adapters up itself
calls :func:`withhold_line_credentials` from its extension's ``register(app)``.
From then on no core endpoint sends those values to a browser: the endpoints
that exist only to show them refuse, and the others leave them out.

This guards what leaves over HTTP. Services still return the values, because
the extension that sets the adapter up needs them
(``PhoneSettingsService.adapter_settings``). An extension must not send them
to a browser from its own endpoints.

Off by default, switched on at start-up only, and never off again.
"""

from app.models.diagnostics import DiagnosticsResponse
from app.models.wizard import (
    RegistrationStatusResponse,
    SubAccountResponse,
    WizardCompleteResponse,
)
from app.providers.base import CapabilityUnavailableError

_withheld = False


def withhold_line_credentials() -> None:
    """The deployment manages line credentials; never show them. Idempotent."""
    global _withheld
    _withheld = True


def line_credentials_withheld() -> bool:
    return _withheld


def reset_line_credentials() -> None:
    """Back to the default (tests)."""
    global _withheld
    _withheld = False


def refuse_if_withheld() -> None:
    """Guard an endpoint whose whole answer is line credentials (→ 409)."""
    if _withheld:
        raise CapabilityUnavailableError("line_credentials")


def visible_sub_account(result: SubAccountResponse) -> SubAccountResponse:
    if not _withheld:
        return result
    return SubAccountResponse(
        sub_account_name=None, sip_username=None, sip_password=None, pop_server=None
    )


def visible_registration(
    result: RegistrationStatusResponse,
) -> RegistrationStatusResponse:
    return result.model_copy(update={"server": None}) if _withheld else result


def visible_completion(result: WizardCompleteResponse) -> WizardCompleteResponse:
    return result.model_copy(update={"pop_server": None}) if _withheld else result


def visible_diagnostics(result: DiagnosticsResponse) -> DiagnosticsResponse:
    """The check without the line's name or server. What the health checks
    read (registered or not, how calls are routed) is kept."""
    if not _withheld:
        return result
    return result.model_copy(
        update={
            "sip_registrations": [
                r.model_copy(update={"server_name": None})
                for r in result.sip_registrations
            ],
            # Every field of it describes the provider's line.
            "sub_account": None,
            "did_routing": result.did_routing
            and result.did_routing.model_copy(
                # The target can name the line ("account:<line>").
                update={
                    "routing_target": "",
                    "pop_server": None,
                    "failover_busy": "",
                    "failover_unreachable": "",
                    "failover_noanswer": "",
                }
            ),
        }
    )
