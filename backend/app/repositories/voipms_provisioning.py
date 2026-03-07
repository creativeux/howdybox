"""Maps VoIP.ms API response shapes to domain types. No DB interaction."""

from app.models.diagnostics import (
    VoipMsRegistrationStatusResponse,
    VoipMsServerInfo,
    VoipMsServersInfoResponse,
)
from app.models.voipms_wizard import (
    VoipMsAvailableDID,
    VoipMsAvailableDIDsResponse,
    VoipMsProvincesResponse,
    VoipMsRateCentersResponse,
    VoipMsStatesResponse,
)
from app.utils.phone import format_phone_number


class VoipmsProvisioningRepository:
    def to_available_numbers(self, raw: VoipMsAvailableDIDsResponse) -> list[dict]:
        return [self._map_did(d) for d in raw.dids]

    def to_server_options(self, raw: VoipMsServersInfoResponse) -> list[dict]:
        return [self._map_server(s) for s in raw.servers]

    def to_locations(
        self, raw: VoipMsStatesResponse | VoipMsProvincesResponse
    ) -> list[dict]:
        items = raw.states if isinstance(raw, VoipMsStatesResponse) else raw.provinces
        return [{"value": item.value, "label": item.description} for item in items]

    def to_rate_centers(self, raw: VoipMsRateCentersResponse) -> list[dict]:
        return [{"value": rc.value, "label": rc.description} for rc in raw.ratecenters]

    def to_registration_status(self, raw: VoipMsRegistrationStatusResponse) -> dict:
        registered = raw.registered == "yes"
        result: dict = {"registered": registered}
        if registered and raw.registrations:
            reg = raw.registrations[0]
            result["server"] = reg.server_name
            result["register_ip"] = reg.register_ip
        return result

    def _map_did(self, d: VoipMsAvailableDID) -> dict:
        return {
            "did": d.did,
            "display_number": format_phone_number(d.did),
            "rate_center": d.ratecenter,
            "per_minute_monthly": d.perminute_monthly,
            "per_minute_rate": d.perminute_minute,
            "flat_monthly": d.flat_monthly,
            "flat_rate": d.flat_minute,
            "setup_fee": d.perminute_setup,
            "sms_capable": d.sms == "yes",
        }

    def _map_server(self, s: VoipMsServerInfo) -> dict:
        return {
            "hostname": s.server_hostname,
            "name": s.server_name,
            "country": s.server_country,
            "recommended": s.server_recommended == "yes",
        }
