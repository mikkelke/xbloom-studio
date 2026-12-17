"""Which bundled blueprints are installed, updated or left alone.

Each version of the integration carries its blueprints and installs them. A
blueprint someone edited by hand must never be overwritten; one this
integration wrote and nobody touched follows the integration's updates.
"""

import pytest

from custom_components.xbloom.blueprint_install import bundled_names, decide, issue_id

OLD, NEW, EDITED = "old", "new", "edited"


@pytest.mark.parametrize(
    "installed, written, bundled, action",
    [
        (None, None, NEW, "install"),       # first start
        (None, OLD, NEW, "install"),        # deleted since: put back
        (NEW, OLD, NEW, "current"),         # already the bundled one
        (NEW, None, NEW, "current"),        # the same one, put there by hand
        (OLD, OLD, NEW, "update"),          # ours and untouched
        (EDITED, NEW, NEW, "edited"),       # edited, nothing newer: no notice
        (EDITED, OLD, NEW, "outdated"),     # edited, and a newer one came
        (EDITED, None, NEW, "outdated"),    # a copy we never wrote
        ("unreadable", OLD, NEW, "outdated"),
    ],
)
def test_what_is_done_with_each_blueprint(installed, written, bundled, action):
    assert decide(installed, written, bundled) == action


def test_an_edited_blueprint_is_never_overwritten():
    for written in (None, OLD, NEW):
        assert decide(EDITED, written, NEW) not in ("install", "update")


def test_the_three_announcement_blueprints_are_bundled():
    assert bundled_names() == [
        "brew_announce.yaml", "live_control_announce.yaml", "machine_fault_announce.yaml",
    ]


def test_each_blueprint_has_its_own_notice():
    assert issue_id("xbloom/brew_announce.yaml") != issue_id("xbloom/live_control_announce.yaml")


@pytest.mark.parametrize("event, expected", [
    ("started", "Starting your {}"),
    ("failed", "Could not brew your {}: the tank needs water"),
    ("done_simple", "Your {} is ready"),
    ("done_recipe", "Your {} is ready"),
])
@pytest.mark.parametrize("drink", ["coffee", "tea"])
def test_brew_announcement(event, expected, drink):
    from pathlib import Path

    import yaml
    from jinja2.nativetypes import NativeEnvironment

    blueprint = Path(__file__).parents[3] / "custom_components/xbloom/blueprints/brew_announce.yaml"
    variables = yaml.load(blueprint.read_text(), Loader=yaml.BaseLoader)["variables"]
    data = {"reason": "no_water", "event_type": "brew_done"}
    if drink == "tea":
        data["is_tea"] = True
    trigger = {"id": event}
    if event.startswith("done"):
        trigger["to_state"] = {"attributes": data}
    else:
        trigger["event"] = {"data": data}
    context = dict(trigger=trigger, lang="en", announce_recipe=event == "done_recipe")
    env = NativeEnvironment()
    for key in ("recipe_name", "failure", "tea", "drink", "drink_ar", "message", "home_message"):
        context[key] = env.from_string(variables[key]).render(context)
    assert context["message"] == context["home_message"] == expected.format(drink)
