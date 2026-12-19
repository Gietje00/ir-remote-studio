"""IR Remote Studio: teach and send Tasmota IR codes using Home Assistant MQTT.

This is a YAML-initiated integration with an authenticated WebSocket API.
Codes are stored in Home Assistant's .storage area, not in the public www folder.
"""

from __future__ import annotations

import copy
import json
import logging
import re
import secrets
import time
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.components.mqtt import async_wait_for_mqtt_client
from homeassistant.components.mqtt import async_publish, async_subscribe
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType

DOMAIN = "ir_remote_studio"
_LOGGER = logging.getLogger(__name__)
TOPIC_DEFAULT = "tasmota_IR"
ARM_SECONDS = 35
MAX_REPEAT = 100

CONFIG_SCHEMA = vol.Schema(
    {vol.Optional(DOMAIN): vol.Schema({vol.Optional("mqtt_topic", default=TOPIC_DEFAULT): str})},
    extra=vol.ALLOW_EXTRA,
)

# On/off is a confirmed real-world capture from the user's projector. The other
# button codes must be learned on the hardware; we intentionally do not guess.
_LAYOUT: list[tuple[str, str, str, str]] = [
    ("power_on", "Aan", "mdi:power", "top"),
    ("power_off", "Uit", "mdi:power-off", "top"),
    ("mute", "Dempen", "mdi:volume-off", "top"),
    ("source", "Bron", "mdi:video-input-hdmi", "function"),
    ("screen", "Scherm", "mdi:projector-screen", "function"),
    ("mouse", "Muis", "mdi:mouse", "function"),
    ("up", "Omhoog", "mdi:chevron-up", "up"),
    ("left", "Links", "mdi:chevron-left", "middle"),
    ("ok", "OK", "mdi:check", "middle"),
    ("right", "Rechts", "mdi:chevron-right", "middle"),
    ("down", "Omlaag", "mdi:chevron-down", "down"),
    ("back", "Terug", "mdi:arrow-u-left-top", "bottom"),
    ("menu", "Menu", "mdi:menu", "bottom"),
    ("home", "Home", "mdi:home-outline", "bottom"),
    ("volume_down", "Volume -", "mdi:minus", "volume"),
    ("volume_up", "Volume +", "mdi:plus", "volume"),
]


def _new_buttons(projector: bool = False) -> list[dict[str, Any]]:
    buttons: list[dict[str, Any]] = []
    for button_id, name, icon, group in _LAYOUT:
        btn: dict[str, Any] = {
            "id": button_id,
            "name": name,
            "icon": icon,
            "group": group,
            "repeat": 0,
            "code": None,
        }
        if projector and button_id in ("power_on", "power_off"):
            btn["code"] = {"Protocol": "NEC", "Bits": 32, "Data": "0xFF28D7"}
            btn["repeat"] = 45 if button_id == "power_off" else 0
        buttons.append(btn)
    return buttons


def _default_data() -> dict[str, Any]:
    return {"remotes": [{"id": "beamer", "name": "Beamer", "buttons": _new_buttons(True)}]}


def _safe_code(ir: Any) -> dict[str, Any] | None:
    """Allow only supported short decoded frames; no raw/unknown transmission."""
    if not isinstance(ir, dict):
        return None
    proto = str(ir.get("Protocol", "")).strip().upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9_]{1,35}", proto) or proto == "UNKNOWN":
        return None
    bits = ir.get("Bits")
    if isinstance(bits, bool) or not isinstance(bits, int) or not 1 <= bits <= 64:
        return None
    value = ir.get("Data")
    if isinstance(value, int) and not isinstance(value, bool):
        value = hex(value)
    if not isinstance(value, str) or not re.fullmatch(r"0[xX][0-9a-fA-F]{1,16}", value):
        return None
    if int(value, 16) == 0:
        return None
    return {"Protocol": proto, "Bits": bits, "Data": "0x" + value[2:].upper()}


class RemoteStudio:
    def __init__(self, hass: HomeAssistant, topic: str) -> None:
        self.hass = hass
        self.topic = topic
        self.store: Store[dict[str, Any]] = Store(hass, 1, DOMAIN + ".data")
        self.data = _default_data()
        self.armed: dict[str, Any] | None = None
        self.last_learn: dict[str, Any] | None = None
        self.last_issue: str | None = None
        self.online: bool | None = None
        self._unsub: list[Any] = []

    async def start(self) -> None:
        stored = await self.store.async_load()
        if isinstance(stored, dict) and isinstance(stored.get("remotes"), list):
            self.data = stored
        if await async_wait_for_mqtt_client(self.hass) is False:
            raise RuntimeError("MQTT broker is niet beschikbaar")
        self._unsub.append(await async_subscribe(self.hass, f"tele/{self.topic}/RESULT", self.on_ir))
        self._unsub.append(await async_subscribe(self.hass, f"tele/{self.topic}/LWT", self.on_lwt))

    @callback
    def on_lwt(self, message: Any) -> None:
        self.online = str(message.payload).strip().lower() == "online"

    def _button(self, remote_id: str, button_id: str) -> dict[str, Any] | None:
        for remote in self.data["remotes"]:
            if remote["id"] == remote_id:
                return next((btn for btn in remote["buttons"] if btn["id"] == button_id), None)
        return None

    @callback
    def on_ir(self, message: Any) -> None:
        armed = self._active_arm()
        if getattr(message, "retain", False) or armed is None:
            return
        try:
            result = json.loads(message.payload)
        except (ValueError, TypeError):
            return
        ir = result.get("IrReceived") if isinstance(result, dict) else None
        if not isinstance(ir, dict) or "IRHVAC" in ir or ir.get("Repeat", 0) not in (0, None):
            return
        code = _safe_code(ir)
        if code is None:
            self.last_issue = "Dit signaal kan niet automatisch worden ingeleerd (onbekend protocol of meer dan 64 bits)."
            return
        button = self._button(armed["remote_id"], armed["button_id"])
        if button is None:
            self.armed = None
            return
        button["code"] = code
        self.last_learn = {"remote_id": armed["remote_id"], "button_id": armed["button_id"], "code": code, "time": time.time()}
        self.last_issue = None
        self.armed = None
        self.hass.async_create_task(self.save())

    @callback
    def _active_arm(self) -> dict[str, Any] | None:
        if self.armed is not None and time.monotonic() >= self.armed["deadline"]:
            self.armed = None
        return self.armed

    def state(self) -> dict[str, Any]:
        armed = self._active_arm()
        return {
            "remotes": copy.deepcopy(self.data["remotes"]),
            "topic": self.topic,
            "online": self.online,
            "armed": ({"remote_id": armed["remote_id"], "button_id": armed["button_id"], "remaining": max(0, round(armed["deadline"] - time.monotonic()))} if armed else None),
            "last_learn": self.last_learn,
            "last_issue": self.last_issue,
        }

    async def save(self) -> None:
        await self.store.async_save(copy.deepcopy(self.data))

    def arm(self, remote_id: str, button_id: str) -> None:
        if self._button(remote_id, button_id) is None:
            raise ValueError("Knop niet gevonden")
        self.last_learn = None
        self.last_issue = None
        self.armed = {"remote_id": remote_id, "button_id": button_id, "deadline": time.monotonic() + ARM_SECONDS}

    async def send(self, remote_id: str, button_id: str) -> None:
        button = self._button(remote_id, button_id)
        if button is None or not button.get("code"):
            raise ValueError("Deze knop is nog niet ingeleerd")
        code = _safe_code(button["code"])
        if code is None:
            raise ValueError("Ongeldige opgeslagen IR-code")
        repeats = button.get("repeat", 0)
        if not isinstance(repeats, int) or not 0 <= repeats <= MAX_REPEAT:
            raise ValueError("Ongeldig aantal herhalingen")
        # Tasmota supports hexadecimal values without JSON quoting; keeping the
        # exact same format as the successfully tested Tasmota console command.
        payload = f'{{"Protocol":"{code["Protocol"]}","Bits":{code["Bits"]},"Data":{code["Data"]},"Repeat":{repeats}}}'
        await async_publish(self.hass, f"cmnd/{self.topic}/IRSend", payload, qos=0, retain=False)

    async def edit_button(self, remote_id: str, button_id: str, name: str | None = None, repeat: int | None = None, clear: bool = False) -> None:
        btn = self._button(remote_id, button_id)
        if btn is None:
            raise ValueError("Knop niet gevonden")
        if name is not None:
            btn["name"] = name.strip()[:50]
        if repeat is not None:
            btn["repeat"] = repeat
        if clear:
            btn["code"] = None
        await self.save()

    async def add_remote(self, name: str) -> str:
        remote_id = secrets.token_hex(6)
        self.data["remotes"].append({"id": remote_id, "name": name.strip()[:50], "buttons": _new_buttons()})
        await self.save()
        return remote_id

    async def delete_remote(self, remote_id: str) -> None:
        if remote_id == "beamer":
            raise ValueError("De standaardbeamer kan niet worden verwijderd")
        self.data["remotes"] = [r for r in self.data["remotes"] if r["id"] != remote_id]
        self.armed = None
        await self.save()

    async def add_button(self, remote_id: str, name: str) -> None:
        remote = next((r for r in self.data["remotes"] if r["id"] == remote_id), None)
        if remote is None:
            raise ValueError("Afstandsbediening niet gevonden")
        remote["buttons"].append({"id": secrets.token_hex(6), "name": name.strip()[:50], "icon": "mdi:circle-small", "group": "extra", "repeat": 0, "code": None})
        await self.save()

    async def delete_button(self, remote_id: str, button_id: str) -> None:
        remote = next((r for r in self.data["remotes"] if r["id"] == remote_id), None)
        if remote is None:
            raise ValueError("Afstandsbediening niet gevonden")
        if button_id in {"power_on", "power_off"} and remote_id == "beamer":
            raise ValueError("De standaard aan/uitknoppen kun je niet verwijderen; wissen kan wel")
        remote["buttons"] = [b for b in remote["buttons"] if b["id"] != button_id]
        self.armed = None
        await self.save()


def _studio(hass: HomeAssistant) -> RemoteStudio:
    return hass.data[DOMAIN]


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/state"})
@callback
def ws_state(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    connection.send_result(msg["id"], _studio(hass).state())


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/send", vol.Required("remote_id"): str, vol.Required("button_id"): str})
@websocket_api.async_response
async def ws_send(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    try:
        await _studio(hass).send(msg["remote_id"], msg["button_id"])
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_button", str(err))
        return
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/arm", vol.Required("remote_id"): str, vol.Required("button_id"): str})
@websocket_api.require_admin
@callback
def ws_arm(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    try:
        _studio(hass).arm(msg["remote_id"], msg["button_id"])
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_button", str(err))
        return
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/cancel"})
@websocket_api.require_admin
@callback
def ws_cancel(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    _studio(hass).armed = None
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/edit_button", vol.Required("remote_id"): str, vol.Required("button_id"): str, vol.Optional("name"): vol.All(str, vol.Length(min=1, max=50)), vol.Optional("repeat"): vol.All(vol.Coerce(int), vol.Range(min=0, max=MAX_REPEAT)), vol.Optional("clear", default=False): bool})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_edit_button(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    try:
        await _studio(hass).edit_button(msg["remote_id"], msg["button_id"], msg.get("name"), msg.get("repeat"), msg.get("clear", False))
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_button", str(err))
        return
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/add_remote", vol.Required("name"): vol.All(str, vol.Length(min=1, max=50))})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_add_remote(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    remote_id = await _studio(hass).add_remote(msg["name"])
    connection.send_result(msg["id"], {"remote_id": remote_id})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/delete_remote", vol.Required("remote_id"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_delete_remote(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    try:
        await _studio(hass).delete_remote(msg["remote_id"])
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_remote", str(err))
        return
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/add_button", vol.Required("remote_id"): str, vol.Required("name"): vol.All(str, vol.Length(min=1, max=50))})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_add_button(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    try:
        await _studio(hass).add_button(msg["remote_id"], msg["name"])
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_remote", str(err))
        return
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/delete_button", vol.Required("remote_id"): str, vol.Required("button_id"): str})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_delete_button(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    try:
        await _studio(hass).delete_button(msg["remote_id"], msg["button_id"])
    except ValueError as err:
        connection.send_error(msg["id"], "invalid_button", str(err))
        return
    connection.send_result(msg["id"])


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Load from configuration.yaml. Does not interfere with Tasmota integration."""
    options = config.get(DOMAIN)
    if options is None:
        entries = hass.config_entries.async_entries(DOMAIN)
        options = entries[0].data if entries else {}
    topic = options.get("mqtt_topic", TOPIC_DEFAULT).strip().strip("/")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", topic):
        _LOGGER.error("Ongeldig MQTT-topic voor IR Remote Studio: %s", topic)
        return False
    from pathlib import Path
    from homeassistant.components import frontend
    from homeassistant.components.http import StaticPathConfig
    url = "/ir_remote_studio/card.js"
    await hass.http.async_register_static_paths([
        StaticPathConfig(url, str(Path(__file__).with_name("card.js")), False)
    ])
    frontend.add_extra_js_url(hass, url + "?v=2.0.1")
    studio = RemoteStudio(hass, topic)
    await studio.start()
    hass.data[DOMAIN] = studio
    async def press(call):
        from homeassistant.exceptions import HomeAssistantError
        try:
            await studio.send(call.data["remote_id"], call.data["button_id"])
        except ValueError as exc:
            raise HomeAssistantError(str(exc)) from exc

    hass.services.async_register(DOMAIN, "press", press, schema=vol.Schema({
        vol.Required("remote_id"): str, vol.Required("button_id"): str
    }))
    for func in (
        ws_state, ws_send, ws_arm, ws_cancel, ws_edit_button,
        ws_add_remote, ws_delete_remote, ws_add_button, ws_delete_button,
    ):
        websocket_api.async_register_command(hass, func)
    return True


async def async_setup_entry(hass, entry):
    await hass.config_entries.async_forward_entry_setups(entry, ["climate"])
    entry.async_on_unload(entry.add_update_listener(_reload))
    return True


async def _reload(hass, entry):
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, ["climate"])
