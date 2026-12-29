from datetime import UTC, datetime, time
from importlib import import_module

import pytest
import pytest_asyncio
from homeassistant.exceptions import IntegrationError

api_module = import_module("custom_components.365gps.api")
Saving = api_module.Saving
_365GPSAPI = api_module._365GPSAPI
decode_content = api_module.decode_content


class TestDecodeContent:
    def test_valid_json_dict(self):
        content = b'{"result": "ok"}'
        assert decode_content(content) == {"result": "ok"}

    def test_valid_json_list(self):
        content = b'[{"name": "device1"}]'
        assert decode_content(content) == [{"name": "device1"}]

    def test_utf8_bom(self):
        content = b'\xef\xbb\xbf{"result": "ok"}'
        assert decode_content(content) == {"result": "ok"}

    def test_invalid_json_raises_integration_error(self):
        with pytest.raises(IntegrationError):
            decode_content(b"not json")


class TestSaving:
    def test_str(self):
        saving = Saving("00000000000000000000000000")
        assert str(saving) == "00000000000000000000000000"

    def test_remote_true(self):
        saving = Saving("00000000000000000000000000")
        assert saving.remote is True

    def test_remote_false(self):
        saving = Saving("00010000000000000000000000")
        assert saving.remote is False

    def test_remote_setter(self):
        saving = Saving("00010000000000000000000000")
        saving.remote = False
        assert saving.remote is False
        assert str(saving)[3] == "1"

    def test_power_saving_true(self):
        saving = Saving("00000000000000010000010000")
        assert saving.power_saving is True

    def test_power_saving_false(self):
        saving = Saving("00000000000000000000000000")
        assert saving.power_saving is False

    def test_power_saving_setter(self):
        saving = Saving("00000000000000000000000000")
        saving.power_saving = True
        assert saving.power_saving is True
        assert str(saving)[15] == "1"
        assert str(saving)[21] == "1"

    def test_power_saving_on_time(self):
        # Index 16:20 should be "2200"
        saving = Saving("00000000000000002200000000")
        assert saving.power_saving_on_time == time(22, 0)

    def test_power_saving_on_time_setter(self):
        saving = Saving("00000000000000000000000000")
        saving.power_saving_on_time = time(23, 30)
        assert saving.power_saving_on_time == time(23, 30)
        assert str(saving)[16:20] == "2330"

    def test_power_saving_off_time(self):
        # Index 22:26 should be "0600"
        saving = Saving("00000000000000000000000600")
        assert saving.power_saving_off_time == time(6, 0)

    def test_power_saving_off_time_setter(self):
        saving = Saving("00000000000000000000000745")
        saving.power_saving_off_time = time(7, 45)
        assert saving.power_saving_off_time == time(7, 45)
        assert str(saving)[22:26] == "0745"


def assert_command_success(response):
    assert isinstance(response, dict)
    assert response.get("result") == "Y"


@pytest.mark.asyncio
@pytest.mark.flaky(reruns=5, reruns_exceptions=(TimeoutError,))
class TestAPI:
    @pytest.fixture
    def api(self, credentials, session):
        return _365GPSAPI(credentials["username"], credentials["password"], session)

    @pytest_asyncio.fixture
    async def device(self, api):
        devices = await api.get_ilist()
        assert isinstance(devices, list)
        if not devices:
            pytest.skip("No devices found")
        return devices[0]

    async def test_get_ilist(self, device):
        assert "imei" in device
        assert "name" in device

    async def test_get_ilist_returns_valid_device_structure(self, device):
        expected_keys = [
            "login",
            "imei",
            "name",
            "gps",
            "log",
            "speed",
            "bat",
            "marker",
            "device",
            "ver",
            "sec",
            "level",
            "expdate",
            "onoff",
            "iccid",
            "startdate",
            "mot",
            "carno",
            "loc",
        ]
        for key in expected_keys:
            assert key in device, f"Missing key: {key}"

    async def test_get_sav(self, api, device):
        sav_result = await api.get_sav(device["imei"])
        assert isinstance(sav_result, list)

    async def test_set_utime(self, api, device):
        imei = device["imei"]
        original = int(device["sec"])
        interval = 60 if original != 60 else 120

        async def read_interval():
            devices = await api.get_ilist()
            return next(int(d["sec"]) for d in devices if d["imei"] == imei)

        try:
            utime_result = await api.set_utime(imei, interval)
            assert isinstance(utime_result, dict)
            assert "result" in utime_result
            assert await read_interval() == interval
        finally:
            await api.set_utime(imei, original)
            assert await read_interval() == original

    @pytest.mark.flaky(reruns=0)
    @pytest.mark.parametrize("method, mask", [("set_led", 1), ("set_speaker", 2)])
    async def test_switch(self, api, device, method, mask):
        imei = device["imei"]
        original = bool(int(device["onoff"], 16) & mask)
        command = getattr(api, method)

        async def read_switch():
            devices = await api.get_ilist()
            current = next(d for d in devices if d["imei"] == imei)
            return bool(int(current["onoff"], 16) & mask)

        try:
            response = await command(imei, not original)
            assert await read_switch() != original
            assert_command_success(response)
        finally:
            restored = await command(imei, original)
            assert await read_switch() == original
            assert_command_success(restored)

    @pytest.mark.flaky(reruns=0)
    async def test_set_sav(self, api, device):
        imei = device["imei"]

        async def read_saving():
            settings = await api.get_sav(imei)
            return settings[0]["saving"]

        original = await read_saving()
        changed = Saving(original)
        changed.remote = not changed.remote
        try:
            _, response = await api.set_sav(imei, str(changed))
            assert await read_saving() == str(changed)
            assert_command_success(response)
        finally:
            _, restored = await api.set_sav(imei, original)
            assert await read_saving() == original
            assert_command_success(restored)

    @pytest.mark.skip
    async def test_get_notifications(self, api):
        result = await api.get_notifications()
        assert isinstance(result, list)

    @pytest.mark.skip
    async def test_get_notifications_with_since(self, api):
        since = datetime(2024, 1, 1, 0, 0, 0, tzinfo=UTC)
        result = await api.get_notifications(since=since)
        assert isinstance(result, list)

    @pytest.mark.skip
    async def test_clear_notifications(self, api):
        result = await api.clear_notifications()
        assert isinstance(result, dict)
        assert "result" in result
