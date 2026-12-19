from playwright.sync_api import sync_playwright
from pathlib import Path
with sync_playwright() as pw:
    browser=pw.chromium.launch(args=["--no-sandbox"])
    page=browser.new_page(viewport={"width":360,"height":780})
    errors=[]
    page.on("pageerror",lambda e: errors.append(str(e)))
    page.set_content('<ir-remote-studio-card></ir-remote-studio-card>')
    page.add_script_tag(path=str(Path(__file__).resolve().parents[1]/"custom_components/ir_remote_studio/card.js"))
    page.evaluate("""() => {
    window.calls=[];
    let c=document.querySelector("ir-remote-studio-card");
    c.setConfig({title:"IR"});
    c.hass={user:{is_admin:true},config:{},states:{"climate.tcl_airco":{entity_id:"climate.tcl_airco",state:"heat",attributes:{friendly_name:"Airco",temperature:22,ir_remote_studio:"TCL112AC"}}},
    callWS:async()=>({remotes:[{id:"beamer",name:"Beamer",buttons:[]}]}),callService:async(...a)=>calls.push(a)};
    }""")
    page.set_default_timeout(2500)
    page.locator("select").select_option("climate.tcl_airco")
    page.get_by_text("+ 1 °C",exact=True).click()
    assert page.evaluate("calls[0][2].temperature")==23
    page.get_by_text("Uitzetten").click()
    assert page.evaluate("calls[1][1]")=="turn_off"
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    page.locator("select").select_option("beamer")
    page.get_by_text("Configure",exact=False).first.click()
    assert page.get_by_text("Apparaat toevoegen",exact=False).count()==1
    assert not errors, errors
    browser.close()
    print("PASS mobile UI")
