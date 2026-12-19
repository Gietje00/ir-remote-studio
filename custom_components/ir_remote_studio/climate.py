"""One TCL112AC entity per controller. No transmission on setup."""
import asyncio
from math import isfinite

from homeassistant.components import mqtt
from homeassistant.components.climate import ClimateEntity, ClimateEntityFeature as Feature, HVACMode
from homeassistant.const import UnitOfTemperature
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.restore_state import RestoreEntity

from .tcl import MODES, FANS, PRESETS, SWINGS, encode, decode


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([TCL(entry)])


class TCL(ClimateEntity, RestoreEntity):
    _attr_should_poll = False
    _attr_assumed_state = True
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_min_temp = 16
    _attr_max_temp = 31
    _attr_target_temperature_step = 1
    _attr_hvac_modes = [HVACMode(mode) for mode in MODES]
    _attr_fan_modes = FANS
    _attr_swing_modes = SWINGS
    _attr_preset_modes = list(PRESETS)
    _attr_supported_features = (Feature.TARGET_TEMPERATURE | Feature.FAN_MODE |
                                Feature.SWING_MODE | Feature.PRESET_MODE |
                                Feature.TURN_ON | Feature.TURN_OFF)

    def __init__(self, entry):
        self.topic = entry.data["mqtt_topic"]
        self.sensor = entry.options.get("sensor",entry.data.get("sensor"))
        self._attr_name = entry.title
        self._attr_unique_id = "tcl_" + entry.entry_id
        self._lock = asyncio.Lock()
        self._last = "heat"
        self._state = dict(mode="off", temp=22, fan="auto", swing="off", preset="none")
        self._source = "onbekend"
        self._sync()

    def _sync(self):
        s = self._state
        self._attr_hvac_mode = HVACMode(s["mode"])
        if s["mode"] != "off":
            self._last = s["mode"]
        self._attr_target_temperature = s["temp"]
        self._attr_fan_mode = s["fan"]
        self._attr_swing_mode = s["swing"]
        self._attr_preset_mode = s["preset"]
        self._attr_extra_state_attributes = {
            "ir_remote_studio": "TCL112AC", "last_mode": self._last, "ir_source": self._source
        }

    @callback
    def _room(self, event=None):
        state = self.hass.states.get(self.sensor)
        self._attr_current_temperature = None
        if state and state.attributes.get("unit_of_measurement") in ("°C","°F"):
            try:
                value = float(state.state)
                if state.attributes["unit_of_measurement"] == "°F":
                    value = (value-32)*5/9
                if isfinite(value):
                    self._attr_current_temperature = round(value,1)
            except ValueError:
                pass
        if event is not None:
            self.async_write_ha_state()

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        previous = await self.async_get_last_state()
        if previous and previous.state in MODES:
            a = previous.attributes
            saved = dict(mode=previous.state, temp=a.get("temperature",22),
                         fan=a.get("fan_mode","auto"), swing=a.get("swing_mode","off"),
                         preset=a.get("preset_mode","none"))
            try:
                encode(**saved)
            except (TypeError, ValueError):
                pass
            else:
                if a.get("last_mode") in MODES and a["last_mode"]!="off":
                    self._last = a["last_mode"]
                self._state = saved
                self._source = "hersteld"
                self._sync()
        if self.sensor:
            self._room()
            self.async_on_remove(async_track_state_change_event(self.hass,[self.sensor],self._room))
        for suffix, handler in (("RESULT",self._receive),("LWT",self._connection)):
            self.async_on_remove(await mqtt.async_subscribe(
                self.hass, f"tele/{self.topic}/{suffix}", handler))

    @callback
    def _connection(self, msg):
        self._attr_available = msg.payload.strip().lower()=="online"
        self.async_write_ha_state()

    @callback
    def _receive(self, msg):
        if msg.retain:
            return
        if data := decode(msg.payload):
            self._state.update(data)
            self._source = "afstandsbediening"
            self._sync()
            self.async_write_ha_state()

    async def _change(self, **changes):
        async with self._lock:
            next_state = {**self._state, **changes}
            try:
                payload = encode(**next_state)
            except (ValueError,TypeError) as err:
                raise HomeAssistantError("Controleer de modus en temperatuur (16–31 °C).") from err
            if next_state["mode"]!="off" or "mode" in changes:
                if not self.available or not mqtt.is_connected(self.hass):
                    raise HomeAssistantError("MQTT of IR-controller offline")
                await mqtt.async_publish(self.hass, f"cmnd/{self.topic}/IRHVAC", payload,
                                         qos=0, retain=False)
                self._source = "opdracht"
            else:
                self._source = "voorinstelling"
            self._state = next_state
            self._sync()
            self.async_write_ha_state()

    async def async_set_hvac_mode(self,hvac_mode):
        await self._change(mode=hvac_mode)

    async def async_turn_on(self):
        await self._change(mode=self._last)

    async def async_turn_off(self):
        await self._change(mode="off")

    async def async_set_temperature(self, **kwargs):
        changes = {"temp":kwargs["temperature"]}
        if kwargs.get("hvac_mode") is not None:
            changes["mode"] = kwargs["hvac_mode"]
        await self._change(**changes)

    async def async_set_fan_mode(self,fan_mode):
        await self._change(fan=fan_mode)

    async def async_set_swing_mode(self,swing_mode):
        await self._change(swing=swing_mode)

    async def async_set_preset_mode(self,preset_mode):
        await self._change(preset=preset_mode)
