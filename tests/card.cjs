const assert = require("node:assert/strict");
global.window = global;
global.HTMLElement = class { attachShadow(){this.shadowRoot={addEventListener(){}}} };
let Card;
global.customElements={get(){},define(_,C){Card=C}};
require("../custom_components/ir_remote_studio/card.js");
(async()=>{
const c=new Card(), calls=[];
c.setConfig({title:"IR"});
c.hass={user:{is_admin:true},config:{},states:{"climate.tcl_airco":{entity_id:"climate.tcl_airco",state:"heat",attributes:{friendly_name:"Airco",temperature:22,ir_remote_studio:"TCL112AC"}}},
callWS:async()=>({remotes:[{id:"beamer",name:"Beamer",buttons:[]}]}),callService:async(...a)=>calls.push(a)};
await c._refresh();
const select=value=>c._change({target:{value,dataset:{action:"choose-remote"}}});
select("climate.tcl_airco");
assert.ok(c.shadowRoot.innerHTML.includes("22°"));
for(const [service,value] of [["step","1"],["power",""],["fan_mode","medium"]])
 await c._acAction({dataset:{service,value}});
assert.equal(calls[0][2].temperature,23);
assert.equal(calls[1][1],"turn_off");
assert.equal(calls[2][2].fan_mode,"medium");
select("beamer");
assert.ok(c.shadowRoot.innerHTML.includes("BEAMER"));
console.log("PASS card switch, temperature, off, fan");
})();
