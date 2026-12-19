"""Offline regression harness, no broker or real HA imports."""
import asyncio, json, sys, types, copy
from pathlib import Path
from unittest.mock import MagicMock, AsyncMock
from types import SimpleNamespace as NS
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"custom_components"))
vol=sys.modules["voluptuous"]=MagicMock()
vol.Required=vol.Optional=lambda x,**kw:x
for name in "homeassistant components core helpers helpers.typing helpers.storage components.websocket_api components.mqtt components.climate const exceptions helpers.event helpers.restore_state".split():
    key=name if name=="homeassistant" else "homeassistant."+name
    m=sys.modules[key]=types.ModuleType(key)
    if "." in key:
        parent,attr=key.rsplit(".",1)
        setattr(sys.modules[parent],attr,m)
import homeassistant as ha
ha.core.callback=lambda f:f
ha.core.HomeAssistant=object
ha.helpers.typing.ConfigType=dict
ha.helpers.storage.Store=MagicMock()
ws=ha.components.websocket_api
ws.websocket_command=lambda s:lambda f:f
ws.require_admin=ws.async_response=ha.core.callback
mqtt=ha.components.mqtt
mqtt.async_wait_for_mqtt_client=AsyncMock(return_value=True)
mqtt.async_publish=AsyncMock()
mqtt.async_subscribe=AsyncMock()
mqtt.is_connected=lambda h:True
c=ha.components.climate
c.HVACMode=str
c.ClimateEntityFeature=MagicMock()
c.ClimateEntity=type("Entity",(),{"available":True,"async_write_ha_state":lambda self:None})
ha.const.UnitOfTemperature=NS(CELSIUS="°C")
ha.exceptions.HomeAssistantError=ValueError
ha.helpers.event.async_track_state_change_event=MagicMock()
ha.helpers.restore_state.RestoreEntity=object
import ir_remote_studio as ir
from ir_remote_studio.climate import TCL
from ir_remote_studio.tcl import decode

async def check():
    h=NS(async_create_task=asyncio.create_task)
    studio=ir.RemoteStudio(h,"example")
    original=ir._default_data()
    original["remotes"][0]["buttons"][2]["code"]=dict(Protocol="NEC",Data="0x1",Bits=32)
    studio.store.async_load=AsyncMock(return_value=copy.deepcopy(original))
    studio.store.async_save=AsyncMock()
    await studio.start()
    assert studio.data==original and not mqtt.async_publish.called
    for button,reps in (("power_on",0),("power_off",45)):
        await studio.send("beamer",button)
        call=mqtt.async_publish.call_args
        assert call.args[1]=="cmnd/example/IRSend" and '"Repeat":'+str(reps) in call.args[2]
        assert "0xFF28D7" in call.args[2] and not call.kwargs["retain"]
    studio.arm("beamer","mute")
    def message(obj):
        return NS(payload=json.dumps(dict(IrReceived=obj)),retain=False)
    for frame in ["402001A30000000029","402008A30000000030","604008A30000000070","404008A30000000050"]:
        msg=message(dict(Protocol="TCL112AC",Bits=112,Data="0x23CB260200"+frame,IRHVAC={}))
        assert decode(msg.payload) is None
        studio.on_ir(msg)
    studio.on_ir(message(dict(Protocol="UNKNOWN",Bits=78,Hash="0x1234")))
    assert studio.armed and original==studio.data
    studio.on_ir(message(dict(Protocol="NEC",Bits=32,Data="0x33")))
    await asyncio.sleep(0)
    assert studio._button("beamer","mute")["code"]["Data"]=="0x33"
    ac=TCL(NS(options={},data={"mqtt_topic":"bedroom"},entry_id="test",title="TCL"))
    ac.hass=h
    mqtt.async_publish.reset_mock()
    await ac.async_set_temperature(temperature=22)
    assert not mqtt.async_publish.called
    await ac.async_turn_on()
    await ac.async_set_temperature(temperature=24)
    await ac.async_turn_off()
    calls=mqtt.async_publish.call_args_list
    assert all(x.args[1]=="cmnd/bedroom/IRHVAC" and not x.kwargs["retain"] for x in calls)
    data=[json.loads(x.args[2]) for x in calls]
    assert [x.get("Temp") for x in data]==[22,24,None]
    assert data[0]["Mode"]=="Heat" and data[2]["Power"]=="Off"
    state=dict(Vendor="TCL112AC",Model="TAC09CHSD",Command="Control",Power="On",Mode="Cool",Temp=24,Celsius="On",SwingV="Off",SwingH="Off",FanSpeed="Auto")
    ac._receive(message(dict(Protocol="TCL112AC",Bits=112,Data="0x23CB260100240307400000000083",IRHVAC=state)))
    assert ac._attr_hvac_mode=="cool"
    ac._receive(msg)
    assert ac._attr_hvac_mode=="cool"
    print("PASS storage, NEC, learning, TCL, unknown, MQTT routing, sync")
asyncio.run(check())
