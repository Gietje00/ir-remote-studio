"""Run with Home Assistant Core and its MQTT dependencies installed."""
import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import voluptuous_serialize as vs
from homeassistant.helpers import config_validation as cv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"custom_components"))
from ir_remote_studio.config_flow import Flow


def render(result):
    fields = vs.convert(result["data_schema"], custom_serializer=cv.custom_serializer)
    json.dumps(fields)
    assert [field["name"] for field in fields] == ["name", "mqtt_topic", "sensor"]
    return result["data_schema"]


async def test():
    flow = Flow()
    flow.hass = SimpleNamespace(data={"ir_remote_studio": SimpleNamespace(topic="existing_IR")})
    flow.async_set_unique_id = AsyncMock()
    flow._abort_if_unique_id_configured = Mock()
    first = render(await flow.async_step_user())
    assert first({}) == {"name": "TCL Airco", "mqtt_topic": "existing_IR"}
    invalid = await flow.async_step_user(first({"name":"   ", "mqtt_topic":"tele/device/RESULT"}))
    assert invalid["errors"] == {"name":"invalid_name", "mqtt_topic":"invalid_topic"}
    render(invalid)
    flow.async_set_unique_id.assert_not_awaited()
    valid = await flow.async_step_user(first(
        {"name":" TCL ", "mqtt_topic":" room_1 ", "sensor":"sensor.temperature"}))
    assert valid["data"] == {"name":"TCL", "mqtt_topic":"room_1", "sensor":"sensor.temperature"}
    flow.async_set_unique_id.assert_awaited_once_with("room_1")
    flow._abort_if_unique_id_configured.assert_called_once()
    print("PASS HA config form rendering, default topic, validation, sensor and save")


asyncio.run(test())
