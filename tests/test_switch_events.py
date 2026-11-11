"""Tests for forwarding Casambi switch events to the Home Assistant event bus."""

from CasambiBt import ButtonEventType, SwitchEvent
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
)

from custom_components.casambi_bt import CasambiApi
from custom_components.casambi_bt.const import DOMAIN, EVENT_SWITCH
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .conftest import MockCasambi, drain, make_unit

pytestmark = pytest.mark.usefixtures("mock_bluetooth", "enable_bluetooth")


def _switch_event(
    unit_id: int = 7,
    button: int = 2,
    event: ButtonEventType = ButtonEventType.PRESS,
) -> SwitchEvent:
    return SwitchEvent(
        button_event_index=button - 1,
        button=button,
        unit_id=unit_id,
        target_type=0x06,
        event=event,
        flags=0,
        extra_data=b"\x01",
    )


async def _setup(hass: HomeAssistant, config_entry: MockConfigEntry) -> CasambiApi:
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await drain(hass)
    assert config_entry.state is ConfigEntryState.LOADED
    return config_entry.runtime_data


async def test_switch_handler_lifecycle(
    hass: HomeAssistant, mock_casambi: MockCasambi, config_entry: MockConfigEntry
) -> None:
    """The switch handler is registered on connect and removed on disconnect."""
    api = await _setup(hass, config_entry)

    mock_casambi.registerSwitchEventHandler.assert_called_once_with(
        api._switch_event_handler  # noqa: SLF001
    )
    mock_casambi.unregisterSwitchEventHandler.assert_not_called()

    await hass.config_entries.async_unload(config_entry.entry_id)

    mock_casambi.unregisterSwitchEventHandler.assert_called_once_with(
        api._switch_event_handler  # noqa: SLF001
    )


async def test_switch_event_fired_for_known_unit(
    hass: HomeAssistant, mock_casambi: MockCasambi, config_entry: MockConfigEntry
) -> None:
    """A switch event is fired with JSON-serializable unit and device data."""
    unit = make_unit(7, [], name="Hallway switch")
    mock_casambi.units = [unit]
    api = await _setup(hass, config_entry)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=config_entry.entry_id, identifiers={(DOMAIN, unit.uuid)}
    )
    events = async_capture_events(hass, EVENT_SWITCH)

    api._switch_event_handler(  # noqa: SLF001
        _switch_event(event=ButtonEventType.RELEASE_AFTER_HOLD)
    )
    await hass.async_block_till_done()

    assert len(events) == 1
    assert events[0].data == {
        "entry_id": config_entry.entry_id,
        "device_id": device.id,
        "unit_id": 7,
        "unit_uuid": unit.uuid,
        "unit_name": "Hallway switch",
        "button": 2,
        "event": "release_after_hold",
    }


async def test_switch_event_fired_for_unknown_unit(
    hass: HomeAssistant, mock_casambi: MockCasambi, config_entry: MockConfigEntry
) -> None:
    """Events from units missing in the network config are still forwarded."""
    api = await _setup(hass, config_entry)
    events = async_capture_events(hass, EVENT_SWITCH)

    api._switch_event_handler(_switch_event(unit_id=99))  # noqa: SLF001
    await hass.async_block_till_done()

    assert len(events) == 1
    assert events[0].data == {
        "entry_id": config_entry.entry_id,
        "device_id": None,
        "unit_id": 99,
        "unit_uuid": None,
        "unit_name": None,
        "button": 2,
        "event": "press",
    }


async def test_quick_repeated_presses_are_not_dropped(
    hass: HomeAssistant, mock_casambi: MockCasambi, config_entry: MockConfigEntry
) -> None:
    """Consecutive presses are all forwarded so automations can detect double clicks."""
    api = await _setup(hass, config_entry)
    events = async_capture_events(hass, EVENT_SWITCH)

    for event_type in (
        ButtonEventType.PRESS,
        ButtonEventType.RELEASE,
        ButtonEventType.PRESS,
        ButtonEventType.RELEASE,
    ):
        api._switch_event_handler(_switch_event(event=event_type))  # noqa: SLF001
    await hass.async_block_till_done()

    assert [e.data["event"] for e in events] == [
        "press",
        "release",
        "press",
        "release",
    ]
