"""Tea recipes: hot water through the tea insert, no grinding.

A tea recipe is cup type 4 with the grinder off. Its water is set per pour,
so the coffee rules (ratio 1:5-1:25, total = dose x ratio, a grind size)
do not apply to it.
"""

from __future__ import annotations

import math
from collections.abc import Mapping

from xbloom import spec
from xbloom.ble import _gate_consistent_volumes

TEA_CUP = 4
GRINDER_OFF = 2
MAX_PAUSE_S = 120
# The recipe frame carries dose x ratio as one byte of ratio x 10; past
# 25.5 the library scales the pours down to fit it.
MAX_WIRE_RATIO = 25.5
MAX_WIRE_DOSE = 255
# The brew watchdog gives up 600 s after the start; heating comes first.
MAX_BREW_S = 540


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def is_tea(recipe) -> bool:
    if not isinstance(recipe, Mapping):
        # Coffee Lab stores the dripper label instead of the cup number.
        return getattr(recipe, "dripper", None) == spec.CUP_API_TO_LABEL[TEA_CUP]
    try:
        return int(recipe.get("cup_type")) == TEA_CUP
    except (TypeError, ValueError, OverflowError):
        return False


def wire_dose(volumes: list[int], dose: float) -> int | None:
    """The smallest dose >= the recipe's that carries these volumes unchanged."""
    total = sum(volumes)
    start = max(1, math.ceil(dose), math.ceil(total / MAX_WIRE_RATIO))
    for d in range(start, MAX_WIRE_DOSE + 1):
        if _gate_consistent_volumes([float(v) for v in volumes], d)[0] == volumes:
            return d
    return None


def validate_tea(recipe: dict) -> dict[str, str]:
    """Return {field_path: error_key} for a tea recipe; empty means valid."""
    errors: dict[str, str] = {}
    name = recipe.get("name")
    if not isinstance(name, str) or not name.strip():
        errors["name"] = "name_required"
    dose = recipe.get("dose_g")
    if not _number(dose) or dose <= 0 or not spec.CUP_DOSE[TEA_CUP].contains(dose):
        errors["dose_g"] = "dose_out_of_range_for_cup"
    if recipe.get("grinder_size_enabled") != GRINDER_OFF:
        errors["grinder_size_enabled"] = "tea_grinder_must_be_off"
    pours = recipe.get("pours")
    count = recipe.get("pour_count", len(pours) if isinstance(pours, list) else None)
    if (
        not isinstance(pours, list)
        or not spec.field("pour_count").contains(len(pours))
        or not _int(count)
        or count != len(pours)
    ):
        errors["pour_count"] = "pour_count_mismatch"
        return errors
    for i, p in enumerate(pours):
        if not isinstance(p, dict):
            errors[f"pours.{i}"] = "pour_invalid"
            continue
        volume = p.get("volume_ml")
        if (
            not _number(volume)
            or volume <= 0
            or volume != int(volume)
            or not spec.field("pour_volume_ml").contains(volume)
        ):
            errors[f"pours.{i}.volume_ml"] = "volume_out_of_range"
        temperature = p.get("temperature_c")
        if not _number(temperature) or not spec.field("pour_temperature_c").contains(temperature):
            errors[f"pours.{i}.temperature_c"] = "temp_out_of_range"
        flow = p.get("flow_rate")
        if not _number(flow) or flow <= 0 or not spec.field("pour_flow_rate").contains(flow):
            errors[f"pours.{i}.flow_rate"] = "flow_out_of_range"
        pause = p.get("pause_s")
        if not _int(pause) or not 0 <= pause <= MAX_PAUSE_S:
            errors[f"pours.{i}.pause_s"] = "pause_out_of_range"
        pattern = p.get("pattern")
        if not _int(pattern) or pattern not in spec.VALID_PATTERN_APIS:
            errors[f"pours.{i}.pattern"] = "pattern_invalid"
    if errors:
        return errors
    volumes = [int(p["volume_ml"]) for p in pours]
    if wire_dose(volumes, dose) is None:
        errors["pours"] = "tea_water_not_encodable"
    seconds = sum(p["pause_s"] + p["volume_ml"] / p["flow_rate"] for p in pours)
    if seconds > MAX_BREW_S:
        errors["pours"] = "tea_brew_too_long"
    return errors


def wire_recipe(recipe: dict) -> dict:
    """The recipe as sent to the machine.

    A tea's water is often more than 25.5 x its leaves, which the recipe frame
    cannot carry; the dose sent is raised until the frame carries every pour
    at its exact volume. A tea's grinder is off, so the dose grinds nothing.
    """
    if not is_tea(recipe):
        return recipe
    if errors := validate_tea(recipe):
        problems = ", ".join(f"{field} {key}" for field, key in errors.items())
        raise ValueError(f"tea {recipe.get('name')!r} cannot be sent: {problems}")
    return {
        **recipe, "grinder_size": 0, "rpm": 0,
        "dose_g": wire_dose([int(p["volume_ml"]) for p in recipe["pours"]], recipe["dose_g"]),
    }
