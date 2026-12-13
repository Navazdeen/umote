import json

from conftest import FIX
from custom_components.umote.home import build_home, build_tiles

REG = json.loads((FIX / "registry.json").read_text())
FANS = ("fan.tv_fan", "fan.fridge_fan", "fan.clock_fan")
CAB_LIGHTS = [f"light.tv_cabinet_tv_cabinet_light_{n}" for n in (1, 2, 3, 4)] + ["light.tv_cabinet_tv_cabinet_bottom_light"]


def states(**over):
    st = {e["entity_id"]: {"state": "off", "attributes": {}} for e in REG["entities"]}
    for f in FANS:
        st[f] = {"state": "off", "attributes": {"percentage": 0, "percentage_step": 16.666666666666668}}
    st.update(over)
    return st


def tiles(**over):
    return build_tiles(REG["entities"], REG["devices"], states(**over), "living_room")


def tile(ts, name):
    return next(t for t in ts if t["name"] == name)


def test_tiles_for_living_room():
    ts = tiles()
    assert {t["name"] for t in ts} == {"TV fan", "Fridge fan", "Clock fan", "Cabinet lights", "Cabinet power", "Matrix clock"}
    fan = tile(ts, "TV fan")
    assert fan["kind"] == "fan" and fan["icon"] == "fan" and fan["entities"] == ["fan.tv_fan"]
    assert fan["options"] == {"led": "light.tv_fan_led", "speed_count": 6, "timer": "select.tv_fan_set_timer"}
    clock = tile(ts, "Matrix clock")
    assert clock["kind"] == "display" and clock["icon"] == "clock"
    assert clock["entities"] == ["switch.living_room_weather_matrix_matrix_display_power"]
    assert clock["options"] == {"brightness": "number.living_room_matrix_clock_day_brightness"}
    assert tile(ts, "Cabinet power")["icon"] == "plug" and len(tile(ts, "Cabinet power")["entities"]) == 3
    assert tile(ts, "Cabinet lights")["entities"] == sorted(CAB_LIGHTS)


def test_fan_label_shows_speed_when_on():
    on = {"state": "on", "attributes": {"percentage": 50, "percentage_step": 16.666666666666668}}
    ts = tiles(**{"fan.tv_fan": on})
    assert tile(ts, "TV fan")["label"] == "Speed 3" and tile(ts, "TV fan")["state"] == "on"
    assert tile(ts, "Fridge fan")["label"] == "Off"


def test_order_does_not_change_when_a_tile_turns_on():
    names = [t["name"] for t in tiles()]
    assert names == sorted(names, key=str.lower)
    on = {"state": "on", "attributes": {"percentage": 50, "percentage_step": 16.666666666666668}}
    assert [t["name"] for t in tiles(**{"fan.tv_fan": on, CAB_LIGHTS[4]: {"state": "on", "attributes": {}}})] == names


def test_members_list_each_light_with_brightness():
    dim = {"supported_color_modes": ["brightness"]}
    st = states(**{CAB_LIGHTS[0]: {"state": "on", "attributes": {**dim, "brightness": 128,
                                                              "friendly_name": "tv_cabinet TV Cabinet Light 1"}},
                   CAB_LIGHTS[4]: {"state": "unavailable", "attributes": {}}})
    ts, members = build_home(REG["entities"], REG["devices"], st, "living_room")
    lights = tile(ts, "Cabinet lights")
    rows = dict(zip(lights["entities"], members[lights["id"]]))
    assert rows[CAB_LIGHTS[0]] == {"n": "Light 1", "s": "on", "b": 50}
    assert rows[CAB_LIGHTS[1]] == {"n": "Light 2", "s": "off"}            # not dimmable: no slider
    assert rows[CAB_LIGHTS[4]] == {"n": "Bottom light", "s": "offline"}
    power = tile(ts, "Cabinet power")
    assert [m["n"] for m in members[power["id"]]] == ["Relay 1", "Relay 2", "Relay 3"]
    assert tile(ts, "TV fan")["id"] not in members


MX = "living_room_matrix_clock_"


def _num(state, lo, hi, step=1):
    return {"state": state, "attributes": {"min": lo, "max": hi, "step": step}}


def test_display_power_is_the_power_switch_not_the_first_switch():
    # "night_clock" sorts before "...matrix_display_power"; the tile must still drive the power.
    st = states(**{f"switch.{MX}night_clock": {"state": "on", "attributes": {}},
                   "switch.living_room_weather_matrix_matrix_display_power": {"state": "off", "attributes": {}}})
    clock = tile(build_tiles(REG["entities"], REG["devices"], st, "living_room"), "Matrix clock")
    assert clock["entities"] == ["switch.living_room_weather_matrix_matrix_display_power"]
    assert clock["state"] == "off"


def test_display_members_are_every_setting_brightness_first():
    st = states(**{f"number.{MX}day_brightness": _num("3.0", 0, 15),
                   f"number.{MX}evening_brightness": _num("1.0", 0, 15),
                   f"number.{MX}night_start_hour": _num("23.0", 0, 23),
                   f"number.{MX}night_end_hour": _num("5.0", 0, 23),
                   f"number.{MX}seconds_per_page": _num("15.0", 5, 60, 5),
                   f"switch.{MX}night_clock": {"state": "on", "attributes": {}},
                   f"switch.{MX}page_weather": {"state": "unavailable", "attributes": {}}})
    ts, members = build_home(REG["entities"], REG["devices"], st, "living_room")
    rows = members[tile(ts, "Matrix clock")["id"]]
    assert [(m["n"], m["e"]) for m in rows] == [
        ("Day brightness", f"number.{MX}day_brightness"),
        ("Evening brightness", f"number.{MX}evening_brightness"),
        ("Night clock", f"switch.{MX}night_clock"),
        ("Night end hour", f"number.{MX}night_end_hour"),
        ("Night start hour", f"number.{MX}night_start_hour"),
        ("Seconds per page", f"number.{MX}seconds_per_page"),
        ("Page date", f"switch.{MX}page_date"),
        ("Page print", f"switch.{MX}page_print"),
        ("Page time", f"switch.{MX}page_time"),
        ("Page timer", f"switch.{MX}page_timer"),
        ("Page weather", f"switch.{MX}page_weather"),
        ("Page weather extras", f"switch.{MX}page_weather_extras"),
    ]
    by = {m["e"]: m for m in rows}
    assert by[f"number.{MX}day_brightness"] == {"e": f"number.{MX}day_brightness", "n": "Day brightness",
                                                "s": "on", "b": 20, "lo": 0, "hi": 15, "v": 3, "st": 1}
    assert by[f"number.{MX}seconds_per_page"]["st"] == 5 and by[f"number.{MX}seconds_per_page"]["v"] == 15
    assert by[f"switch.{MX}night_clock"] == {"e": f"switch.{MX}night_clock", "n": "Night clock", "s": "on"}
    assert by[f"switch.{MX}page_weather"]["s"] == "offline"
    # diagnostics (restart, pixel test, uptime) and the power switch itself are not menu rows
    assert not any(k.endswith(("restart", "pixel_test", "uptime", "display_power")) for k in by)


def test_a_new_matrix_setting_shows_up_without_code_changes():
    extra = {"area_id": None, "device_id": "671628fe479aadc604ea5f1c08b38742", "disabled_by": None,
             "entity_category": "config", "entity_id": f"switch.{MX}page_moon", "hidden_by": None,
             "name": "Page Moon"}
    st = states(**{f"switch.{MX}page_moon": {"state": "on", "attributes": {}}})
    ts, members = build_home(REG["entities"] + [extra], REG["devices"], st, "living_room")
    rows = members[tile(ts, "Matrix clock")["id"]]
    assert {"e": f"switch.{MX}page_moon", "n": "Page moon", "s": "on"} in rows


def test_config_switches_stay_out_of_other_tiles():
    ids = {e for t in tiles() for e in t["entities"]}
    assert not any("page_" in i or "pixel_test" in i for i in ids)


def test_unavailable_is_offline_not_off():
    t = tile(tiles(**{"fan.clock_fan": {"state": "unavailable", "attributes": {}}}), "Clock fan")
    assert t["state"] == "offline" and t["label"] == "Offline"


def test_group_state_on_if_any_member_on():
    t = tile(tiles(**{CAB_LIGHTS[0]: {"state": "on", "attributes": {}}}), "Cabinet lights")
    assert t["state"] == "on" and t["label"] == "1 on"


def test_other_areas_ignored():
    ids = {e for t in tiles() for e in t["entities"]}
    assert "light.desktop_automation_onboard_led" not in ids
    assert not any(i.startswith(("media_player.", "remote.", "sensor.", "update.", "select.")) for i in ids)
