"""TCL112AC transport, independent of HA."""
import json
import re

MODES = {"off":"Off","heat":"Heat","cool":"Cool","auto":"Auto","dry":"Dry","fan_only":"Fan"}
FANS = ["auto","low","medium","high"]
SWINGS = ["off","vertical","horizontal","both"]
PRESETS = {"none":None, "eco":"Econo","turbo":"Turbo","quiet":"Quiet"}


def encode(mode, temp, fan, swing, preset):
    if (mode not in MODES or fan not in FANS or swing not in SWINGS or
            preset not in PRESETS or not 16 <= temp <= 31 or temp != int(temp)):
        raise ValueError("Ongeldige TCL-instelling")
    data = dict(Vendor="TCL112AC", Model="TAC09CHSD", Power="Off" if mode=="off" else "On")
    if mode != "off":
        data.update(Mode=MODES[mode], Temp=int(temp), FanSpeed=fan.title(), Celsius="On")
        for field, enabled in {
            "SwingV": swing in ("vertical","both"), "SwingH": swing in ("horizontal","both"),
            **{name: preset==key for key,name in PRESETS.items() if name}
        }.items():
            data[field] = "On" if enabled else "Off"
    return json.dumps(data)


def decode(payload):
    try:
        ir = json.loads(payload)["IrReceived"]
        if (ir["Protocol"] != "TCL112AC" or ir["Bits"] != 112 or ir.get("Repeat",0)
                or not re.fullmatch("0x23cb2601[0-9a-f]{20}", ir["Data"], re.I)):
            return None
        raw = bytes.fromhex(ir["Data"][2:])
        if sum(raw[:-1]) % 256 != raw[-1]:
            return None
        ac = ir["IRHVAC"]
        if ac["Vendor"]!="TCL112AC" or ac["Model"]!="TAC09CHSD" or ac["Command"]!="Control":
            return None
        if ac["Power"]=="Off":
            return {"mode":"off"}
        if ac["Power"]!="On" or ac["Celsius"]!="On":
            return None
        mode = {v.lower():k for k,v in MODES.items()}[ac["Mode"].lower()]
        if mode=="off":
            return None
        fan = {"min":"low","med":"medium","max":"high"}.get(ac["FanSpeed"].lower(), ac["FanSpeed"].lower())
        swing = SWINGS[int(ac["SwingV"]!="Off")+2*int(ac["SwingH"]!="Off")]
        preset = next((k for k,v in PRESETS.items() if v and ac.get(v)=="On"),"none")
        encode(mode, ac["Temp"], fan, swing, preset)
        return dict(mode=mode,temp=ac["Temp"],fan=fan,swing=swing,preset=preset)
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
