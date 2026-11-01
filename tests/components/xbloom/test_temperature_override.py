"""A one-off start_brew temperature moves every pour by the same amount."""
from __future__ import annotations

from custom_components.xbloom import with_first_pour_temperature


def _recipe(*temps):
    return {"name": "5 Pour Recipe", "pours": [{"volume_ml": 50.0, "temperature_c": t} for t in temps]}


def test_first_pour_lands_on_the_temperature_and_the_rest_keep_their_offset():
    out = with_first_pour_temperature(_recipe(93.0, 93.0, 85.0), 90.0)
    assert [p["temperature_c"] for p in out["pours"]] == [90.0, 90.0, 82.0]


def test_the_stored_recipe_is_not_touched():
    recipe = _recipe(93.0, 85.0)
    with_first_pour_temperature(recipe, 90.0)
    assert [p["temperature_c"] for p in recipe["pours"]] == [93.0, 85.0]


def test_pours_are_clamped_to_the_brewer_range():
    out = with_first_pour_temperature(_recipe(93.0, 50.0), 96.0)
    assert [p["temperature_c"] for p in out["pours"]] == [96.0, 53.0]
    out = with_first_pour_temperature(_recipe(93.0, 45.0), 90.0)
    assert out["pours"][1]["temperature_c"] == 42.0
    out = with_first_pour_temperature(_recipe(93.0, 41.0), 90.0)
    assert out["pours"][1]["temperature_c"] == 40.0
