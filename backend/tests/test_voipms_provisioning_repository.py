from app.models.diagnostics import (
    VoipMsRegistrationEntry,
    VoipMsRegistrationStatusResponse,
    VoipMsServerInfo,
    VoipMsServersInfoResponse,
)
from app.models.voipms_wizard import (
    VoipMsAvailableDID,
    VoipMsAvailableDIDsResponse,
    VoipMsProvince,
    VoipMsProvincesResponse,
    VoipMsRateCenter,
    VoipMsRateCentersResponse,
    VoipMsState,
    VoipMsStatesResponse,
)
from app.models.wizard import (
    AvailableNumber,
    LocationOption,
    RateCenterOption,
    RegistrationStatusResponse,
    ServerOption,
)
from app.repositories.voipms_provisioning import (
    VoipmsProvisioningRepository,
)


def repo():
    return VoipmsProvisioningRepository()


class TestToAvailableNumbers:
    def test_maps_did_fields(self):
        raw = VoipMsAvailableDIDsResponse(
            status="success",
            dids=[
                VoipMsAvailableDID(
                    did="3035551234",
                    ratecenter="DENVER",
                    state="CO",
                    perminute_monthly="0.85",
                    perminute_minute="0.009",
                    perminute_setup="0.00",
                    flat_monthly="4.25",
                    flat_minute="0.00",
                    flat_setup="0.00",
                    sms="yes",
                )
            ],
        )
        result = repo().to_available_numbers(raw)
        assert len(result) == 1
        num = result[0]
        assert isinstance(num, AvailableNumber)
        assert num.did == "3035551234"
        assert num.display_number == "+1 (303) 555-1234"
        assert num.per_minute_monthly == "0.85"
        assert num.sms_capable is True

    def test_empty_response(self):
        raw = VoipMsAvailableDIDsResponse(status="success", dids=[])
        assert repo().to_available_numbers(raw) == []

    def test_money_values_remain_strings(self):
        raw = VoipMsAvailableDIDsResponse(
            status="success",
            dids=[
                VoipMsAvailableDID(
                    did="5551234567",
                    ratecenter="TEST",
                    perminute_monthly="0.85",
                    perminute_minute="0.009",
                    perminute_setup="0.00",
                    flat_monthly="4.25",
                    flat_minute="0.00",
                    flat_setup="0.00",
                    sms="no",
                )
            ],
        )
        num = repo().to_available_numbers(raw)[0]
        assert isinstance(num.per_minute_monthly, str)
        assert isinstance(num.flat_monthly, str)


class TestToServerOptions:
    def test_maps_server_fields(self):
        raw = VoipMsServersInfoResponse(
            status="success",
            servers=[
                VoipMsServerInfo(
                    server_name="Denver, CO",
                    server_shortname="denver",
                    server_hostname="denver.voip.ms",
                    server_ip="1.2.3.4",
                    server_country="US",
                    server_pop="denver",
                    server_recommended="yes",
                )
            ],
        )
        result = repo().to_server_options(raw)
        assert isinstance(result[0], ServerOption)
        assert result[0].hostname == "denver.voip.ms"
        assert result[0].recommended is True


class TestToLocations:
    def test_maps_states(self):
        raw = VoipMsStatesResponse(
            status="success",
            states=[VoipMsState(state="CO", description="COLORADO")],
        )
        result = repo().to_locations(raw)
        assert result == [LocationOption(value="CO", label="Colorado")]

    def test_maps_provinces(self):
        raw = VoipMsProvincesResponse(
            status="success",
            provinces=[VoipMsProvince(province="ON", description="ONTARIO")],
        )
        result = repo().to_locations(raw)
        assert result == [LocationOption(value="ON", label="Ontario")]


class TestToRateCenters:
    def test_maps_rate_centers(self):
        raw = VoipMsRateCentersResponse(
            status="success",
            ratecenters=[VoipMsRateCenter(ratecenter="DENVER", available="yes")],
        )
        result = repo().to_rate_centers(raw)
        assert result == [RateCenterOption(value="DENVER", label="Denver")]


class TestToRegistrationStatus:
    def test_registered(self):
        raw = VoipMsRegistrationStatusResponse(
            status="success",
            registered="yes",
            registrations=[
                VoipMsRegistrationEntry(
                    server_name="Denver",
                    server_ip="1.2.3.4",
                    register_ip="5.6.7.8",
                    register_port="5060",
                    register_next="30",
                )
            ],
        )
        result = repo().to_registration_status(raw)
        assert isinstance(result, RegistrationStatusResponse)
        assert result.registered is True
        assert result.server == "Denver"
        assert result.register_ip == "5.6.7.8"

    def test_not_registered(self):
        raw = VoipMsRegistrationStatusResponse(
            status="success",
            registered="no",
            registrations=[],
        )
        result = repo().to_registration_status(raw)
        assert result.registered is False
        assert result.server is None
