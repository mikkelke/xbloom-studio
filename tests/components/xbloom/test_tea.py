"""Tea recipes: cup type 4, grinder off, water set per pour."""
import json
from unittest.mock import MagicMock

import pytest

from . import test_init as _ti  # noqa: F401
from .test_build_recipe_service import _handlers

from xbloom.ble import build_brew_frames  # noqa: E402

from custom_components.xbloom.tea import is_tea, validate_tea, wire_recipe  # noqa: E402


def _pour(volume, temp, pause):
    return {"volume_ml": volume, "temperature_c": temp, "pattern": 3, "flow_rate": 3.5,
            "pause_s": pause, "agitation_before": False, "agitation_after": False}


def _tea(**kw):
    recipe = {
        "name": "Black tea", "cup_type": 4, "dose_g": 5, "ratio": 34,
        "grinder_size_enabled": 2, "grind_size": 50, "rpm": 100,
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
])
def test_a_bad_field_is_named(change, field):
    assert field in validate_tea(_tea(**change))


def test_only_cup_type_4_is_tea():
    assert is_tea(_tea())
    assert not is_tea(_tea(cup_type=1))
    assert not is_tea({})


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


def test_a_tea_that_fits_is_sent_as_is():
    recipe = _tea(dose_g=7)
    assert wire_recipe(recipe) is recipe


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
