"""One independently addressable TCL per MQTT topic."""
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector
from . import DOMAIN, TOPIC_DEFAULT


def sensor_field(value):
    return vol.Optional("sensor", description={"suggested_value": value} if value else {})


def sensor_selector():
    return selector.EntitySelector(selector.EntitySelectorConfig(
        domain="sensor", device_class="temperature"))


class Flow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if user_input is not None:
            await self.async_set_unique_id(user_input["mqtt_topic"])
            self._abort_if_unique_id_configured()
            return self.async_create_entry(title=user_input["name"], data=user_input)
        topic = getattr(self.hass.data.get(DOMAIN), "topic", TOPIC_DEFAULT)
        return self.async_show_form(step_id="user", data_schema=vol.Schema({
            vol.Required("name", default="TCL Airco"): vol.All(str, str.strip, vol.Length(min=1, max=50)),
            vol.Required("mqtt_topic", default=topic): vol.All(str, vol.Match(r"^[A-Za-z0-9_-]{1,100}\Z")),
            sensor_field(None): sensor_selector(),
        }))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return Options()


class Options(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data={"sensor": user_input.get("sensor","")})
        sensor = self.config_entry.options.get("sensor", self.config_entry.data.get("sensor"))
        return self.async_show_form(step_id="init", data_schema=vol.Schema({
            sensor_field(sensor): sensor_selector(),
        }))
