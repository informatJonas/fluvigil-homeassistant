"""The water-level sensor for one gauge."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import UnitOfLength
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import FluvigilConfigEntry
from .const import CONF_STATION_ID, DOMAIN
from .coordinator import FluvigilCoordinator

WATER_LEVEL = SensorEntityDescription(
    key="water_level",
    translation_key="water_level",
    device_class=SensorDeviceClass.DISTANCE,
    native_unit_of_measurement=UnitOfLength.CENTIMETERS,
    state_class=SensorStateClass.MEASUREMENT,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FluvigilConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    for subentry_id, coordinator in entry.runtime_data.items():
        async_add_entities(
            [FluvigilWaterLevelSensor(coordinator, entry.subentries[subentry_id])],
            config_subentry_id=subentry_id,
        )


class FluvigilWaterLevelSensor(CoordinatorEntity[FluvigilCoordinator], SensorEntity):
    """Water level in centimetres above the gauge datum."""

    _attr_has_entity_name = True
    entity_description = WATER_LEVEL

    def __init__(self, coordinator: FluvigilCoordinator, subentry: ConfigSubentry) -> None:
        super().__init__(coordinator)
        station_id = subentry.data[CONF_STATION_ID]
        self._attr_unique_id = f"{station_id}_water_level"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, station_id)},
            name=subentry.title,
            manufacturer="Fluvigil",
            model="Pegel",
            configuration_url=f"https://fluvigil.de/stations/{station_id}",
        )
        self._take_attribution()

    @callback
    def _handle_coordinator_update(self) -> None:
        self._take_attribution()
        super()._handle_coordinator_update()

    def _take_attribution(self) -> None:
        # Follows the value: a notice that no longer comes with it is removed.
        state = self.coordinator.data
        self._attr_attribution = state.attribution if state else None

    @property
    def native_value(self) -> int | None:
        return self.coordinator.data.value_centimeters if self.coordinator.data else None

    @property
    def available(self) -> bool:
        # A gauge that reports no value is as unavailable as one we could not reach — showing
        # the last known reading as if it were current is the failure this guards against.
        return super().available and self.coordinator.data is not None and (
            self.coordinator.data.value_centimeters is not None
        )

    @property
    def extra_state_attributes(self) -> dict[str, str | bool | None]:
        state = self.coordinator.data

        if state is None:
            return {}

        return {
            # When the gauge was read, as opposed to when we fetched it — the two differ by
            # up to the poll interval and only the former says how fresh the number is.
            "measured_at": state.measured_at.isoformat() if state.measured_at else None,
            "water": state.water,
            "severity": state.severity,
            "headline": state.headline,
            "is_flood": state.is_flood,
        }
