"""Tests for the event entities of Casambi switch buttons."""

from CasambiBt import ButtonEventType, SwitchEvent
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.casambi_bt.const import DOMAIN
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import (
    EventStateChangedData,
    async_track_state_change_event,
)

from .conftest import TEST_UUID, MockCasambi, drain, make_unit

UNIT = make_unit(7, [], name="Hallway switch")
UNIQUE_ID = f"{TEST_UUID}-unit-{UNIT.uuid}-button_2"


@pytest.fixture
async def entry(
    hass: HomeAssistant,
    mock_casambi: MockCasambi,
    mock_bluetooth: None,
    enable_bluetooth: None,
    config_entry: MockConfigEntry,
) -> MockConfigEntry:
    """Set up the integration with a switch unit in the network."""
    mock_casambi.units = [UNIT]
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await drain(hass)
    assert config_entry.state is ConfigEntryState.LOADED
    return config_entry


def _press(hass: HomeAssistant, entry: MockConfigEntry, *events, unit_id=7) -> None:
    api = entry.runtime_data
    for event in events:
        api._switch_event_handler(  # noqa: SLF001
            SwitchEvent(
                button_event_index=1,
                button=2,
                unit_id=unit_id,
                target_type=0x06,
                event=event,
                flags=0,
                extra_data=b"",
            )
        )


def _entity_id(hass: HomeAssistant) -> str | None:
    return er.async_get(hass).async_get_entity_id(Platform.EVENT, DOMAIN, UNIQUE_ID)


async def test_entity_created_on_first_event(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """A button entity is created by its first event and triggers that event."""
    assert _entity_id(hass) is None

    _press(hass, entry, ButtonEventType.PRESS)
    await hass.async_block_till_done()

    # The name is translated ("Button {button}") and prefixed with the device.
    assert _entity_id(hass) == "event.hallway_switch_button_2"
    state = hass.states.get(_entity_id(hass))
    assert state.attributes["device_class"] == "button"
    assert state.attributes["event_types"] == [
        "press_start",
        "press_end",
        "long_press_start",
        "long_press_end",
    ]
    assert state.attributes["event_type"] == "press_start"


async def test_event_types_are_mapped(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """Every press is triggered and repeated hold events start a long press once."""
    _press(hass, entry, ButtonEventType.PRESS)
    await hass.async_block_till_done()
    entity_id = _entity_id(hass)
    seen: list[str] = []

    @callback
    def record(event: Event[EventStateChangedData]) -> None:
        seen.append(event.data["new_state"].attributes["event_type"])

    unsub = async_track_state_change_event(hass, entity_id, record)

    _press(
        hass,
        entry,
        ButtonEventType.RELEASE,
        ButtonEventType.PRESS,
        ButtonEventType.RELEASE,
        ButtonEventType.PRESS,
        ButtonEventType.HOLD,
        ButtonEventType.HOLD,
        ButtonEventType.RELEASE_AFTER_HOLD,
        ButtonEventType.UNKNOWN,
        ButtonEventType.HOLD,
        ButtonEventType.RELEASE,
        ButtonEventType.HOLD,
    )
    await hass.async_block_till_done()

    assert seen == [
        "press_end",
        "press_start",
        "press_end",
        "press_start",
        "long_press_start",
        "long_press_end",
        "long_press_start",
        "press_end",
        "long_press_start",
    ]
    unsub()


async def test_unknown_unit_creates_no_entity(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """Events from units that are not in the network create no entity."""
    _press(hass, entry, ButtonEventType.PRESS, unit_id=99)
    await hass.async_block_till_done()

    assert hass.states.async_entity_ids(Platform.EVENT) == []


async def test_entity_restored_after_reload(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """Known button entities are created again when the entry is set up."""
    _press(hass, entry, ButtonEventType.PRESS)
    await hass.async_block_till_done()
    entity_id = _entity_id(hass)

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(entity_id)
    assert state.state != "unavailable"
    assert state.attributes["event_type"] == "press_start"

    _press(hass, entry, ButtonEventType.RELEASE)
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).attributes["event_type"] == "press_end"
