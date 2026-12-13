import json

import pytest
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from conftest import FIX, fx
from custom_components.umote import coordinator as coord_mod
from custom_components.umote.const import CMD_HDMI, CMD_PACKAGES, CMD_TV_INPUT, DOMAIN, TV_ADB, TV_CAST, TV_REMOTE

RESPONSES = {CMD_TV_INPUT: "tv_input.txt", CMD_HDMI: "hdmi_control.txt", CMD_PACKAGES: "packages.txt"}


@pytest.fixture(autouse=True)
def auto_enable(enable_custom_integrations):
    yield


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(coord_mod, "HOME_SETTLE_S", 0)


class MockAdb:
    def __init__(self, hass: HomeAssistant):
        self.hass, self.up, self.commands = hass, True, []
        hass.states.async_set(TV_REMOTE, "on", {"current_activity": "com.netflix.ninja"})
        hass.states.async_set(TV_ADB, "playing", {})
        hass.services.async_register("androidtv", "adb_command", self._cmd)

    async def _cmd(self, call: ServiceCall):
        if not self.up:
            return
        self.commands.append(call.data["command"])
        if call.data["command"] not in RESPONSES:
            self.hass.states.async_set(TV_ADB, "playing", {"adb_response": ""})
            return
        self.hass.states.async_set(TV_ADB, "playing", {"adb_response": fx(RESPONSES[call.data["command"]])})

    def go_unavailable(self):
        self.up = False
        self.hass.states.async_set(TV_ADB, "unavailable", {})
        self.hass.states.async_set(TV_REMOTE, "off", {})


@pytest.fixture
def mock_adb(hass):
    return MockAdb(hass)


async def setup(hass):
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def refresh(hass):
    await hass.config_entries.async_loaded_entries(DOMAIN)[0].runtime_data.async_refresh()
    await hass.async_block_till_done()


async def test_config_flow_creates_single_entry(hass):
    res = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert res["type"] == "form"
    res = await hass.config_entries.flow.async_configure(res["flow_id"], {})
    assert res["type"] == "create_entry"


async def test_sources_sensor_publishes_json(hass, mock_adb):
    await setup(hass)
    st = hass.states.get("sensor.umote_sources")
    assert json.loads(st.attributes["sources"])[0]["id"] == "hdmi1"
    assert json.loads(st.attributes["sources"])[0]["name"] == "PlayStation 5"
    assert st.attributes["tv_on"] is True and st.attributes["current"] == "com.netflix.ninja"
    assert len("".join(str(st.attributes[k]) for k in ("sources", "quick", "more", "current"))) <= 3072
    assert int(st.state) == len(json.loads(st.attributes["sources"]))


async def test_coordinator_keeps_last_sources_when_adb_unavailable(hass, mock_adb, caplog):
    await setup(hass)
    mock_adb.go_unavailable()
    await refresh(hass)
    st = hass.states.get("sensor.umote_sources")
    assert st.state != "unavailable"
    assert json.loads(st.attributes["sources"]) and st.attributes["tv_on"] is False
    assert "ERROR" not in caplog.text


async def test_launch_goes_over_adb(hass, mock_adb):
    """Android TV Remote's "open app" does nothing on this TV, and HOME + play_media is slow."""
    await setup(hass)
    order = []
    hass.services.async_register("remote", "send_command", lambda c: order.append(("remote", c.data["command"])))
    hass.services.async_register("media_player", "play_media",
                                 lambda c: order.append((c.data["media_content_type"], c.data["media_content_id"])))
    url = "content://android.media.tv/passthrough/com.mediatek.tvinput%2F.hdmi.HDMIInputService%2FHW4"
    for sid, command in (("com.netflix.ninja", "monkey -p com.netflix.ninja -c android.intent.category.LEANBACK_LAUNCHER 1"),
                         ("tuner", "monkey -p com.mediatek.wwtv.tvcenter -c android.intent.category.LEANBACK_LAUNCHER 1"),
                         ("hdmi1", "am start -a android.intent.action.VIEW -d " + url)):
        await hass.services.async_call(DOMAIN, "launch", {"source_id": sid}, blocking=True)
        assert mock_adb.commands[-1] == command
    assert order == []
    mock_adb.up = False                               # ADB down, TV still on: the old path
    hass.states.async_set(TV_ADB, "unavailable", {})
    await hass.services.async_call(DOMAIN, "launch", {"source_id": "hdmi1"}, blocking=True)
    await hass.services.async_call(DOMAIN, "launch", {"source_id": "com.netflix.ninja"}, blocking=True)
    assert order == [("remote", "HOME"), ("url", url), ("remote", "HOME"), ("app", "com.netflix.ninja")]


async def test_launch_unknown_source_raises(hass, mock_adb):
    await setup(hass)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "launch", {"source_id": "com.gathin.tvhome"}, blocking=True)


async def test_usage_counted_and_persisted(hass, mock_adb, hass_storage):
    await setup(hass)
    async_mock_service(hass, "remote", "send_command")
    async_mock_service(hass, "media_player", "play_media")
    await hass.services.async_call(DOMAIN, "launch", {"source_id": "hdmi2"}, blocking=True)
    await hass.services.async_call(DOMAIN, "name_source", {"port": 2, "name": "Fire TV"}, blocking=True)
    st = hass.states.get("sensor.umote_sources")
    coord = hass.config_entries.async_loaded_entries(DOMAIN)[0].runtime_data
    assert next(s for s in json.loads(st.attributes["sources"]) if s["id"] == "hdmi2")["name"] == "Fire TV"
    assert next(s for s in coord.all_sources if s["id"] == "hdmi2")["uses"] == 1
    assert hass_storage["umote.names"]["data"] == {"2": "Fire TV"}
    await coord._usage_store.async_save(coord.usage)
    assert hass_storage["umote.usage"]["data"]["hdmi2"][0] == 1


async def test_home_sensor_lists_living_room_tiles(hass, mock_adb):
    reg = json.loads((FIX / "registry.json").read_text())
    ar.async_get(hass).async_create("Living Room")
    src = MockConfigEntry(domain="test")
    src.add_to_hass(hass)
    devs, ents = dr.async_get(hass), er.async_get(hass)
    dev_ids = {}
    for d in reg["devices"].values():
        dev = devs.async_get_or_create(config_entry_id=src.entry_id, identifiers={("test", d["id"])},
                                       name=d["name"])
        devs.async_update_device(dev.id, name_by_user=d["name_by_user"], area_id=d["area_id"])
        dev_ids[d["id"]] = dev.id
    for e in reg["entities"]:
        dom, obj = e["entity_id"].split(".", 1)
        ents.async_get_or_create(dom, "test", e["entity_id"], suggested_object_id=obj,
                                 device_id=dev_ids.get(e["device_id"]), entity_category=e["entity_category"] and EntityCategory(e["entity_category"]),
                                 config_entry=src)
        hass.states.async_set(e["entity_id"], "off", {"percentage_step": 16.67} if dom == "fan" else {})
    await setup(hass)
    st = hass.states.get("sensor.umote_home")
    assert {t["name"] for t in json.loads(st.attributes["tiles"])} == {
        "TV fan", "Fridge fan", "Clock fan", "Cabinet lights", "Cabinet power", "Matrix clock"}
    hass.states.async_set("fan.tv_fan", "on", {"percentage": 50, "percentage_step": 16.67})
    await hass.async_block_till_done()
    attrs = hass.states.get("sensor.umote_home").attributes
    assert next(t for t in json.loads(attrs["tiles"]) if t["name"] == "TV fan")["label"] == "Speed 3"
    lights = next(t for t in json.loads(attrs["tiles"]) if t["name"] == "Cabinet lights")
    assert [m["n"] for m in json.loads(attrs["members"])[lights["id"]]][0] == "Bottom light"
    # a matrix setting (a config switch, not a tile entity) still refreshes the menu when it changes
    page = "switch.living_room_matrix_clock_page_weather"
    hass.states.async_set(page, "on", {})
    await hass.async_block_till_done()
    attrs = hass.states.get("sensor.umote_home").attributes
    clock = next(t for t in json.loads(attrs["tiles"]) if t["name"] == "Matrix clock")
    assert next(m for m in json.loads(attrs["members"])[clock["id"]] if m["e"] == page)["s"] == "on"


async def test_artwork_entity_unavailable_without_art(hass, mock_adb):
    hass.states.async_set(TV_CAST, "off", {})
    await setup(hass)
    assert hass.states.get("image.umote_artwork").state == "unavailable"


async def test_sources_survive_restart_with_tv_off(hass, mock_adb, hass_storage):
    entry = await setup(hass)
    coord = entry.runtime_data
    await coord._tv_store.async_save(coord.tv_snapshot())
    saved = hass_storage["umote.tv"]["data"]
    assert await hass.config_entries.async_unload(entry.entry_id)
    mock_adb.go_unavailable()
    hass_storage["umote.tv"] = {"version": 1, "key": "umote.tv", "data": saved}
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    st = hass.states.get("sensor.umote_sources")
    assert st.attributes["tv_on"] is False
    assert json.loads(st.attributes["sources"])[0]["name"] == "PlayStation 5"


async def test_every_app_published_within_3kb(hass, mock_adb):
    from custom_components.umote.tvparse import parse_apps
    from custom_components.umote.const import SYSTEM_PACKAGES
    await setup(hass)
    st = hass.states.get("sensor.umote_sources")
    apps = [s for s in json.loads(st.attributes["sources"]) if s["kind"] == "app"]
    assert len(apps) == len(parse_apps(fx("packages.txt"), SYSTEM_PACKAGES))
    assert set(apps[0]) == {"id", "kind", "name", "port", "color", "icon"}
    assert len("".join(str(st.attributes[k]) for k in ("sources", "quick", "more", "current"))) <= 3072


async def test_refreshes_when_adb_comes_back(hass, mock_adb):
    mock_adb.go_unavailable()
    await setup(hass)
    assert hass.states.get("sensor.umote_sources").attributes["tv_on"] is False
    mock_adb.up = True
    hass.states.async_set(TV_REMOTE, "on", {"current_activity": "com.netflix.ninja"})
    await hass.async_block_till_done()
    assert hass.states.get("sensor.umote_sources").attributes["tv_on"] is False   # ADB still down
    hass.states.async_set(TV_ADB, "idle", {})
    await hass.async_block_till_done()
    st = hass.states.get("sensor.umote_sources")
    assert st.attributes["tv_on"] is True and json.loads(st.attributes["sources"])[0]["id"] == "hdmi1"


async def test_attributes_reach_esphome_as_json(hass, mock_adb):
    """HA forwards attributes to ESPHome as str(value): lists must already be JSON text."""
    await setup(hass)
    st = hass.states.get("sensor.umote_sources")
    for key in ("sources", "quick", "more"):
        json.loads(str(st.attributes[key]))
    assert json.loads(str(st.attributes["sources"]))[0]["id"] == "hdmi1"
    assert str(st.attributes["current"]) == "com.netflix.ninja"
    home = hass.states.get("sensor.umote_home")
    assert isinstance(json.loads(str(home.attributes["tiles"])), list)
