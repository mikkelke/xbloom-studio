"""Tea recipes: cup type 4, grinder off, water set per pour."""
import json
from unittest.mock import MagicMock

import pytest

from . import test_init as _ti  # noqa: F401
from .test_build_recipe_service import _handlers

from xbloom.ble import build_brew_frames  # noqa: E402

from custom_components.xbloom.tea import is_tea, validate_tea, wire_dose, wire_recipe  # noqa: E402


def _pour(volume, temp, pause):
    return {"volume_ml": volume, "temperature_c": temp, "pattern": 3, "flow_rate": 3.5,
            "pause_s": pause, "agitate_before": 2, "agitate_after": 2}


def _tea(**kw):
    recipe = {
        "name": "Black tea", "cup_type": 4, "dose_g": 5, "ratio": 34,
        "grinder_size_enabled": 2, "grind_size": 50, "grinder_size": 50, "rpm": 100,
        "pours": [_pour(85, 98, 90), _pour(85, 98, 90)], "pour_count": 2,
    }
    recipe.update(kw)
    return recipe


def test_a_tea_recipe_shaped_like_the_apps_is_valid():
    assert validate_tea(_tea()) == {}


@pytest.mark.parametrize("pours", [
    [_pour(90, 90, 120), _pour(80, 88, 60)],
    [_pour(90, 98, 120), _pour(70, 98, 110)],
    [_pour(90, 98, 120), _pour(90, 95, 120)],
])
def test_the_shipped_teas_are_valid(pours):
    assert validate_tea(_tea(pours=pours)) == {}


@pytest.mark.parametrize("change, field", [
    ({"name": " "}, "name"),
    ({"dose_g": 0}, "dose_g"),
    ({"grinder_size_enabled": 1}, "grinder_size_enabled"),
    ({"pour_count": 3}, "pour_count"),
    ({"pours": [_pour(0, 98, 90)], "pour_count": 1}, "pours.0.volume_ml"),
    ({"pours": [_pour(85, 99, 90)], "pour_count": 1}, "pours.0.temperature_c"),
    ({"pours": [_pour(85, 98, 121)], "pour_count": 1}, "pours.0.pause_s"),
    ({"pours": [{**_pour(85, 98, 90), "pattern": 99}], "pour_count": 1}, "pours.0.pattern"),
    ({"pours": [_pour(85.5, 98, 90)], "pour_count": 1}, "pours.0.volume_ml"),
    ({"pours": [_pour(True, 98, 90)], "pour_count": 1}, "pours.0.volume_ml"),
    ({"pours": [_pour("85", 98, 90)], "pour_count": 1}, "pours.0.volume_ml"),
    ({"pours": [_pour(85, 98, 1.5)], "pour_count": 1}, "pours.0.pause_s"),
    ({"pours": [{**_pour(85, 98, 90), "flow_rate": 0}], "pour_count": 1}, "pours.0.flow_rate"),
    ({"pours": ["x"], "pour_count": 1}, "pours.0"),
    ({"dose_g": True}, "dose_g"),
    ({"grinder_size_enabled": True}, "grinder_size_enabled"),
])
def test_a_bad_field_is_named(change, field):
    assert field in validate_tea(_tea(**change))


def test_a_brew_longer_than_the_machine_allows_is_refused():
    pours = [_pour(200, 98, 120) for _ in range(9)]
    assert validate_tea(_tea(pours=pours, pour_count=9)) == {"pours": "tea_brew_too_long"}


def test_a_tea_of_nearly_nine_minutes_is_valid():
    pours = [_pour(60, 98, 113) for _ in range(4)]
    assert validate_tea(_tea(pours=pours, pour_count=4)) == {}


def test_only_cup_type_4_is_tea():
    from types import MappingProxyType
    from custom_components.xbloom.coffee_lab.models import Brew

    assert is_tea(MappingProxyType(_tea()))
    assert is_tea(Brew(id="t", brewed_at="", recorded_at="", dose_g=5, dripper="Tea"))
    assert is_tea(_tea())
    assert not is_tea(_tea(cup_type=1))
    assert is_tea(_tea(cup_type="4"))
    assert is_tea(_tea(cup_type=4.0))
    assert not is_tea(_tea(cup_type="tea"))
    assert not is_tea(_tea(cup_type=True))
    assert not is_tea({})
    assert not is_tea(None)


def test_the_sent_dose_rises_until_the_frame_carries_all_the_water():
    assert wire_recipe(_tea())["dose_g"] == 7


def test_the_stored_recipe_keeps_its_dose():
    recipe = _tea()
    wire_recipe(recipe)
    assert recipe["dose_g"] == 5


def test_every_pour_keeps_its_volume_on_the_wire():
    scaled = build_brew_frames(_tea())
    kept = build_brew_frames(wire_recipe(_tea()))
    assert bytes([85, 98]) not in b"".join(scaled[1:4])
    assert bytes([85, 98]) in b"".join(kept[1:4])


def test_a_tea_is_sent_with_the_grinder_zeroed():
    sent = wire_recipe(_tea(pours=[_pour(40, 98, 90), _pour(40, 98, 90)]))
    assert (sent["dose_g"], sent["grinder_size"], sent["rpm"]) == (5, 0, 0)
    assert sent["grinder_size_enabled"] == 2


@pytest.mark.parametrize("volumes", [[85, 85], [171], [90, 80], [240] * 9, [1, 255]])
def test_the_wire_dose_carries_every_volume_exactly(volumes):
    from xbloom.ble import _gate_consistent_volumes
    dose = wire_dose(volumes, 5)
    assert dose is not None
    assert _gate_consistent_volumes([float(v) for v in volumes], dose)[0] == volumes


def test_a_tea_stored_with_the_grinder_on_is_refused():
    with pytest.raises(ValueError, match="grinder"):
        wire_recipe(_tea(grinder_size_enabled=1))


@pytest.mark.parametrize("bad", [
    {"pour_count": 3},
    {"pours": [_pour(85.9, 98, 90), _pour(85, 98, 90)]},
    {"pours": [_pour(200, 98, 120) for _ in range(9)], "pour_count": 9},
    {"cup_type": "4", "pours": [_pour(85, 98, 121)], "pour_count": 1},
])
def test_a_tea_the_rules_refuse_is_never_sent(bad):
    with pytest.raises(ValueError):
        wire_recipe(_tea(**bad))


def test_a_tea_whose_pours_cannot_be_sent_is_refused():
    with pytest.raises(ValueError):
        wire_recipe(_tea(dose_g=None))


def test_a_tea_with_an_endless_number_is_invalid():
    assert validate_tea(_tea(dose_g=float("inf")))
    assert validate_tea(_tea(dose_g=float("nan")))


def test_the_wire_dose_starts_where_the_ratio_fits():
    assert wire_dose([255, 255], 5) >= 20


def test_coffee_is_sent_as_is():
    coffee = {"cup_type": 1, "dose_g": 15, "grinder_size_enabled": 1,
              "pours": [{"volume_ml": 240}]}
    assert wire_recipe(coffee) is coffee


def _add(**data):
    call = MagicMock()
    call.data = data
    return call


async def test_add_recipe_saves_a_tea(mock_config_entry):
    handlers, coordinator = await _handlers(mock_config_entry)
    result = await handlers["add_recipe"](_add(recipe_json=json.dumps(_tea())))
    assert result == {"ok": True, "name": "Black tea"}
    saved = coordinator.async_add_recipe.await_args[0][0]
    assert saved["dose_g"] == 5 and saved["pours"][0]["pause_s"] == 90
    assert saved["id"].startswith("local-")


async def test_add_recipe_keeps_the_id_a_tea_brings(mock_config_entry):
    handlers, coordinator = await _handlers(mock_config_entry)
    await handlers["add_recipe"](_add(recipe_json=json.dumps(_tea(id="tea-1"))))
    assert coordinator.async_add_recipe.await_args[0][0]["id"] == "tea-1"


async def test_add_recipe_rejects_a_bad_tea(mock_config_entry):
    handlers, coordinator = await _handlers(mock_config_entry)
    bad = _tea(pours=[_pour(85, 98, 200)], pour_count=1)
    result = await handlers["add_recipe"](_add(recipe_json=json.dumps(bad)))
    assert result["ok"] is False and "pours.0.pause_s" in result["errors"]
    coordinator.async_add_recipe.assert_not_called()


async def test_update_recipe_saves_a_tea(mock_config_entry):
    handlers, coordinator = await _handlers(mock_config_entry)
    result = await handlers["update_recipe"](_add(recipe_json=json.dumps(_tea(id="local-1"))))
    assert result["ok"] is True
    coordinator.async_replace_recipe.assert_awaited_once()


@pytest.mark.parametrize("service", ["add_recipe", "update_recipe"])
async def test_only_a_tea_name_is_trimmed(mock_config_entry, service):
    handlers, coordinator = await _handlers(mock_config_entry)
    saved = (coordinator.async_add_recipe if service == "add_recipe"
             else coordinator.async_replace_recipe)
    await handlers[service](_add(recipe_json=json.dumps(_tea(id="local-1", name=" Black tea "))))
    assert saved.await_args[0][-1]["name"] == "Black tea"
    coffee = _tea(id="local-2", name=" Latte ", cup_type=1, dose_g=15, ratio="1:16",
                  grinder_size_enabled=1, pours=[_pour(120, 93, 30), _pour(120, 93, 0)])
    await handlers[service](_add(recipe_json=json.dumps(coffee)))
    assert saved.await_args[0][-1]["name"] == " Latte "


def test_a_tea_brew_is_logged_but_takes_no_coffee():
    from custom_components.xbloom.coffee_lab.inventory import Skip, decide_consumption
    from .test_coffee_lab_inventory import bag

    decision = decide_consumption(bean=bag(), grams=5, cup_type=4)
    assert decision == Skip("tea", record_brew=True)


async def test_build_recipe_refuses_a_tea(mock_config_entry):
    handlers, coordinator = await _handlers(mock_config_entry)
    result = await handlers["build_recipe"](_add(
        name="Tea", dose=5.0, ratio="1:34", cup_type=4, save=False, apply_brew_defaults=True,
        pours_json=json.dumps(_tea()["pours"])))
    assert result["ok"] is False and "add_recipe" in result["error"]
    coordinator.async_add_recipe.assert_not_called()


async def test_a_tea_cannot_be_saved_rescaled(mock_config_entry):
    handlers, coordinator = await _handlers(mock_config_entry)
    coordinator.data = [_tea()]
    result = await handlers["save_scaled_recipe"](_add(
        new_name="Strong tea", recipe_name="Black tea", dose=7, ratio=20, grind_size=40))
    assert result == {"ok": False, "error": "Tea recipes cannot be rescaled"}
    coordinator.async_add_recipe.assert_not_called()


async def test_edit_recipe_offers_no_tea():
    from .test_options_flow import _make_flow

    flow, _ = _make_flow(recipes=[_tea(id="local-1")])
    result = await flow.async_step_edit_recipe()
    assert result["type"] == "abort" and result["reason"] == "no_recipes"


async def _run_tea(data, tea):
    from unittest.mock import AsyncMock, patch

    from . import test_brew_completion_contract as bc

    sent = []

    class _RecordingBle(bc._FakeBle):
        async def brew(self, recipe):
            sent.append(recipe)

    hass = bc._make_hass()
    plain_get = hass.states.get

    def _get(entity_id):
        if entity_id == "switch.xbloom_studio_use_grinder":
            return MagicMock(state="off")
        return plain_get(entity_id)

    hass.states.get = _get
    entry = bc._Entry()
    coord = MagicMock()
    coord.data = [tea]
    coord.async_config_entry_first_refresh = AsyncMock()
    with patch("custom_components.xbloom.XBloomCoordinator", return_value=coord), \
         patch("custom_components.xbloom.XBloomClient", AsyncMock()):
        await bc.async_setup_entry(hass, entry)
    handlers = {c.args[1]: c.args[2] for c in hass.services.async_register.call_args_list}

    with patch("custom_components.xbloom._resolve_ble_device",
               AsyncMock(return_value=MagicMock(address="AA:BB:CC:DD:EE:FF"))), \
         patch("xbloom.ble.XBloomBleClient", _RecordingBle):
        await handlers["start_brew"](MagicMock(data=data))
        for task in entry.tasks:
            await task
    return hass, entry, sent


async def _start_tea(data):
    tea = _tea(name="Test Recipe One")
    _, _, sent = await _run_tea(data, tea)
    assert len(sent) == 1
    return tea, sent[0]


async def test_start_brew_refuses_an_invalid_tea_before_any_link():
    from . import test_brew_completion_contract as bc

    hass, entry, sent = await _run_tea({}, _tea(name="Test Recipe One", grinder_size_enabled=1))
    failed = bc._fired(hass, "xbloom_brew_failed")
    assert [f["reason"] for f in failed] == ["invalid_recipe"]
    assert failed[0]["is_tea"] is True
    assert failed[0]["recipe_name"] == "Test Recipe One"
    assert sent == [] and entry.tasks == []


async def test_start_brew_sends_the_tea_as_stored_with_the_grinder_zeroed():
    tea, wire = await _start_tea({"dose": 20, "ratio": 15})
    assert (wire["dose_g"], wire["grinder_size"], wire["rpm"]) == (wire_dose([85, 85], 5), 0, 0) == (7, 0, 0)
    assert wire["grinder_size_enabled"] == 2
    assert wire["pours"] == tea["pours"]


async def test_a_one_off_temperature_moves_the_tea_pours():
    _, wire = await _start_tea({"temperature": 90})
    assert [p["temperature_c"] for p in wire["pours"]] == [90, 90]


async def test_write_slot_stores_the_tea_with_the_grinder_zeroed():
    from unittest.mock import patch

    import xbloom.ble as xble

    from . import test_brew_completion_contract as bc
    from . import test_held_session as hs

    written = []
    real = xble.packet_slot_write

    def _record(slot, recipe, **kw):
        written.append(recipe)
        return real(slot, recipe, **kw)

    session = hs._Session()
    with patch.object(bc, "_RECIPE", _tea(name="Test Recipe One")):
        _, _, handlers = await hs._handlers_with(session)
    with hs._machine_in_range(), patch("xbloom.ble.packet_slot_write", _record):
        await handlers["write_slot"](MagicMock(data={"slot": "A", "recipe_name": "Test Recipe One"}))
    assert session.sent == ["write_slot"]
    assert len(written) == 1
    assert (written[0]["dose_g"], written[0]["grinder_size"], written[0]["rpm"]) == (7, 0, 0)


async def test_a_tea_the_rules_refuse_is_never_prepared_and_says_why():
    from unittest.mock import patch

    from homeassistant.exceptions import HomeAssistantError

    from . import test_brew_completion_contract as bc
    from . import test_held_session as hs

    session = hs._PreparingSession()
    with patch.object(bc, "_RECIPE", _tea(name="Test Recipe One", pour_count=3)):
        _, entry, _ = await hs._handlers_with(session, hass=hs._make_hass())
    with hs._machine_in_range(), pytest.raises(HomeAssistantError) as err:
        await entry.runtime_data.preparer._prepare({})
    assert err.value.translation_key == "recipe_not_prepared"
    assert err.value.not_prepared == {"reason": "invalid_recipe", "recipe_name": "Test Recipe One"}
    assert "prepare" not in session.sent


async def test_a_tea_the_rules_refuse_is_never_written_to_a_slot():
    from unittest.mock import patch

    from homeassistant.exceptions import HomeAssistantError

    from . import test_brew_completion_contract as bc
    from . import test_held_session as hs

    session = hs._Session()
    with patch.object(bc, "_RECIPE", _tea(name="Test Recipe One", pour_count=3)):
        _, _, handlers = await hs._handlers_with(session)
    with hs._machine_in_range(), pytest.raises(HomeAssistantError) as err:
        await handlers["write_slot"](MagicMock(data={"slot": "A", "recipe_name": "Test Recipe One"}))
    assert err.value.translation_key == "recipe_not_prepared"
    assert session.sent == []
