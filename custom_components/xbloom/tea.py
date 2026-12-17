"""Tea recipes: hot water through the tea insert, no grinding.

A tea recipe is cup type 4 with the grinder off. Its water is set per pour,
so the coffee rules (ratio 1:5-1:25, total = dose x ratio, a grind size)
do not apply to it.
"""

from __future__ import annotations

import math

from xbloom import spec

TEA_CUP = 4
GRINDER_OFF = 2
MAX_PAUSE_S = 120
# The recipe frame carries dose x ratio as one byte of ratio x 10; past
# 25.5 the library scales the pours down to fit it.
MAX_WIRE_RATIO = 25.5


def is_tea(recipe: dict) -> bool:
    try:
        return int(recipe.get("cup_type")) == TEA_CUP
    except (TypeError, ValueError):
        return False


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_tea(recipe: dict) -> dict[str, str]:
    """Return {field_path: error_key} for a tea recipe; empty means valid."""
    errors: dict[str, str] = {}
    name = recipe.get("name")
    if not isinstance(name, str) or not name.strip():
        errors["name"] = "name_required"
    if not spec.CUP_DOSE[TEA_CUP].contains(recipe.get("dose_g")):
        errors["dose_g"] = "dose_out_of_range_for_cup"
    if recipe.get("grinder_size_enabled") != GRINDER_OFF:
        errors["grinder_size_enabled"] = "tea_grinder_must_be_off"
    pours = recipe.get("pours")
    if (
        not isinstance(pours, list)
        or not spec.field("pour_count").contains(len(pours))
        or recipe.get("pour_count", len(pours)) != len(pours)
    ):
        errors["pour_count"] = "pour_count_mismatch"
        return errors
    for i, p in enumerate(pours):
        if not isinstance(p, dict):
            errors[f"pours.{i}"] = "pour_invalid"
            continue
        volume = p.get("volume_ml")
        if not _number(volume) or volume <= 0 or not spec.field("pour_volume_ml").contains(volume):
            errors[f"pours.{i}.volume_ml"] = "volume_out_of_range"
        if not spec.field("pour_temperature_c").contains(p.get("temperature_c")):
            errors[f"pours.{i}.temperature_c"] = "temp_out_of_range"
        if not spec.field("pour_flow_rate").contains(p.get("flow_rate")):
            errors[f"pours.{i}.flow_rate"] = "flow_out_of_range"
        pause = p.get("pause_s")
        if not isinstance(pause, int) or isinstance(pause, bool) or not 0 <= pause <= MAX_PAUSE_S:
            errors[f"pours.{i}.pause_s"] = "pause_out_of_range"
        if p.get("pattern") not in spec.VALID_PATTERN_APIS:
            errors[f"pours.{i}.pattern"] = "pattern_invalid"
    return errors


def wire_recipe(recipe: dict) -> dict:
    """The recipe as sent to the machine.

    A tea's water is often more than 25.5 x its leaves, which the recipe frame
    cannot carry; the dose sent is raised until it can, so every pour keeps
    its volume. With the grinder off the dose grinds nothing.
    """
    if not is_tea(recipe) or recipe.get("grinder_size_enabled") != GRINDER_OFF:
        return recipe
    dose = recipe.get("dose_g")
    if not _number(dose) or dose <= 0:
        return recipe
    total = sum(
        float(p.get("volume_ml") or 0) for p in recipe.get("pours") or [] if isinstance(p, dict)
    )
    if total / round(dose) <= MAX_WIRE_RATIO:
        return recipe
    return {**recipe, "dose_g": math.ceil(total / MAX_WIRE_RATIO)}
