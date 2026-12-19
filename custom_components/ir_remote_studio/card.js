/** IR Remote Studio — Home Assistant custom card, v2.0.0.
 * Requires custom_components/ir_remote_studio. No external JS dependencies.
 */
const IR_GROUPS = ["top", "function", "up", "middle", "down", "bottom", "volume", "extra"];
const IR_ESCAPE = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"}[c]));
const IR_ICON = (value) => /^mdi:[a-z0-9-]+$/.test(value || "") ? value : "mdi:radiobox-marked";

class IRRemoteStudioCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode: "open"});
    this._hass = null;
    this._loaded = false;
    this._config = {title: "IR Afstandsbedieningen"};
    this._data = null;
    this._remoteId = "beamer";
    this._configure = false;
    this._selectedButton = null;
    this._message = "";
    this._busy = false;
    this._ticker = null;
    this.shadowRoot.addEventListener("click", (e) => this._click(e));
    this.shadowRoot.addEventListener("change", (e) => this._change(e));
  }

  setConfig(config) {
    this._config = {title: config.title || "IR Afstandsbedieningen", remote: config.remote || null};
    if (config.remote) this._remoteId = config.remote;
    this._render();
  }

  set hass(hass) {
    const old=this._hass;
    this._hass = hass;
    const sig=this._acs.map(s=>s.entity_id).join();
    if (this._loaded && (sig!==this._sig || old?.states?.[this._remoteId]!==hass.states[this._remoteId])) this._render();
    this._sig=sig;
    if (!this._loaded && this.isConnected) this._refresh();
  }

  getCardSize() { return 10; }
  static getStubConfig() { return {title: "IR Afstandsbedieningen"}; }

  connectedCallback() {
    if (this._hass && !this._loaded) this._refresh();
    if (!this._ticker) this._ticker = window.setInterval(() => {
      if (this._hass && this._data?.armed) this._refresh(true);
    }, 1100);
    this._render();
  }

  disconnectedCallback() {
    if (this._ticker) window.clearInterval(this._ticker);
    this._ticker = null;
  }

  async _refresh(silent = false) {
    if (!this._hass || this._fetching) return;
    this._fetching = true;
    try {
      const before = this._data?.armed;
      this._data = await this._hass.callWS({type:"ir_remote_studio/state"});
      this._loaded = true;
      const valid = this._remoteId.startsWith("climate.") || this._data.remotes.some((r) => r.id === this._remoteId);
      if (!valid) this._remoteId = this._data.remotes[0]?.id || "";
      if (before && !this._data.armed) {
        const learned = this._data.last_learn;
        if (learned && learned.remote_id === before.remote_id && learned.button_id === before.button_id) {
          const remote = this._data.remotes.find((r) => r.id === learned.remote_id);
          const button = remote?.buttons.find((b) => b.id === learned.button_id);
          this._message = `✓ ${button?.name || "Knop"} ingeleerd (${learned.code.Protocol} ${learned.code.Data})`;
        } else {
          this._message = "Inleermodus verlopen of geannuleerd.";
        }
      }
      if (this._data.last_issue && this._data.armed) this._message = this._data.last_issue;
      this._render();
    } catch (error) {
      this._loaded = false;
      if (!silent) this._message = "Geen verbinding met IR Remote Studio. Is de integratie geïnstalleerd en Home Assistant herstart?";
      this._render();
    } finally {
      this._fetching = false;
    }
  }

  async _ws(action, payload = {}) {
    if (this._busy) return;
    this._busy = true;
    try {
      await this._hass.callWS({type:`ir_remote_studio/${action}`, ...payload});
      await this._refresh();
      return true;
    } catch(error) {
      this._message = `Fout: ${error?.message || error?.code || String(error)}`;
      this._render();
      return false;
    } finally { this._busy = false; }
  }

  get _remote() { return this._data?.remotes?.find((r) => r.id === this._remoteId); }
  get _button() { return this._remote?.buttons?.find((b) => b.id === this._selectedButton); }
  get _admin() { return Boolean(this._hass?.user?.is_admin); }

  get _acs() {
    return Object.values(this._hass?.states || {}).filter(s => s.attributes.ir_remote_studio === "TCL112AC" && s.entity_id.startsWith("climate."));
  }

  _climate(s) {
    const a=s.attributes, esc=IR_ESCAPE;
    const label={heat:"Verwarmen",cool:"Koelen",dry:"Drogen",fan_only:"Ventileren",auto:"Auto",off:"Uit",low:"Laag",medium:"Midden",high:"Hoog",vertical:"Verticaal",horizontal:"Horizontaal",both:"Beide",quiet:"Stil",turbo:"Turbo",eco:"Eco",none:"Normaal"};
    const key=(action,value,title,active=false)=>`<button class="plain ${active?"active":""}" data-action="ac" data-service="${action}" data-value="${value}">${esc(title)}</button>`;
    const group=(title,field,items,current)=>`<div class="caption">${title}</div><div class="row">${items.map(v=>key(field,v,label[v],current===v)).join("")}</div>`;
    return `<div class="tcl">
      <div class="lcd"><strong>${esc(label[s.state]||s.state)}</strong><div class="degrees">${esc(a.temperature??"–")}°</div>
      Kamer ${esc(a.current_temperature??"–")} °C · ${esc(a.ir_source||"onbekend")}</div>
      ${s.state==="unavailable"?"Controller niet beschikbaar":`
      <div class="row">${key("power","",s.state==="off"?"Aanzetten":"Uitzetten",s.state!=="off")}${key("step","-1","− 1 °C")}${key("step","1","+ 1 °C")}</div>
      ${group("Modus","hvac_mode",["heat","cool","auto","dry","fan_only"],s.state)}
      ${group("Ventilator","fan_mode",["auto","low","medium","high"],a.fan_mode)}
      ${group("Luchtstroom","swing_mode",["off","vertical","horizontal","both"],a.swing_mode)}
      ${group("Extra","preset_mode",["none","turbo","eco","quiet"],a.preset_mode)}`}
      <div class="caption">TCL · Laatste instelling, zonder bevestiging van de airco</div></div>`;
  }

  async _acAction(target) {
    const s=this._hass.states[this._remoteId];
    if (!s || this._busy || s.state==="unavailable") return;
    let {service,value}=target.dataset;
    const data={entity_id:s.entity_id};
    if (service==="power") service=s.state==="off"?"turn_on":"turn_off";
    else if(service==="step"){
      const unit=s.attributes.temperature_unit||this._hass.config?.unit_system?.temperature;
      const f=unit==="°F";
      const t=f?(s.attributes.temperature-32)/1.8:s.attributes.temperature;
      const next=Math.max(16,Math.min(31,Math.round(t)+Number(value)));
      data.temperature=f?next*1.8+32:next;
      service="set_temperature";
    } else {
      data[service]=value;
      service="set_"+service;
    }
    this._busy=true;
    try {
      await this._hass.callService("climate",service,data);
      this._message="";
    } catch(e){this._message=e.message||"Opdracht mislukt";}
    finally{this._busy=false; this._render();}
  }

  async _click(event) {
    const target = event.target.closest("[data-action]");
    if (!target) return;
    const action = target.dataset.action;
    if(action==="ac") return this._acAction(target);
    const id = target.dataset.id;
    const remote_id = this._remoteId;
    const button_id = id || this._selectedButton;
    if (action === "configure") {
      if (!this._admin) { this._message = "Alleen beheerders kunnen IR-knoppen inleren."; this._render(); return; }
      this._configure = !this._configure;
      if (!this._configure && this._data?.armed) await this._ws("cancel");
      this._selectedButton = null;
      this._message = this._configure ? "Tik op een knop om het inleren te starten." : "";
      this._render();
    } else if (action === "button") {
      if (!this._configure) {
        if (this._remote?.buttons.find((b) => b.id === id)?.code) {
          const done = await this._ws("send", {remote_id, button_id:id});
          if (done) { this._message = `Signaal verstuurd: ${this._remote?.buttons.find((b)=>b.id===id)?.name}`; this._render(); }
        } else { this._message = "Deze knop is nog niet ingeleerd. Kies Configure om hem te koppelen."; this._render(); }
        return;
      }
      this._selectedButton = id;
      this._message = "Richt je fysieke afstandsbediening op de Athom en druk de overeenkomstige knop in.";
      await this._ws("arm", {remote_id, button_id:id});
    } else if (action === "cancel") {
      await this._ws("cancel");
      this._message = "Inleren geannuleerd.";
      this._render();
    } else if (action === "reload") {
      this._loaded = false;
      await this._refresh();
    } else if (action === "rename") {
      const name = window.prompt("Nieuwe naam van deze knop:", this._button?.name || "");
      if (name?.trim()) await this._ws("edit_button", {remote_id, button_id, name:name.trim().slice(0,50)});
    } else if (action === "repeat") {
      const raw = window.prompt("Aantal IR-herhalingen (0 = één keer, 45 = lange druk voor jouw beamer):", String(this._button?.repeat ?? 0));
      if (raw !== null) {
        const value = Number(raw);
        if (Number.isInteger(value) && value >= 0 && value <= 100) await this._ws("edit_button", {remote_id,button_id,repeat:value});
        else {this._message="Gebruik een geheel getal tussen 0 en 100."; this._render();}
      }
    } else if (action === "clear") {
      if (window.confirm(`IR-code wissen voor '${this._button?.name}'?`)) await this._ws("edit_button", {remote_id,button_id,clear:true});
    } else if (action === "delete-button") {
      if (window.confirm(`Knop '${this._button?.name}' verwijderen?`)) {
        const ok = await this._ws("delete_button", {remote_id,button_id});
        if (ok) this._selectedButton = null;
        this._render();
      }
    } else if (action === "test") {
      if (this._button?.code) await this._ws("send", {remote_id,button_id});
    } else if (action === "add-remote") {
      const name = window.prompt("Naam voor de nieuwe afstandsbediening:", "Nieuwe afstandsbediening");
      if (name?.trim()) {
        const created = await this._wsCreateRemote(name.trim().slice(0,50));
        if (created) this._remoteId = created;
        this._selectedButton = null;
        this._render();
      }
    } else if (action === "delete-remote") {
      if (window.confirm(`Afstandsbediening '${this._remote?.name}' verwijderen, inclusief alle IR-codes?`)) {
        if (await this._ws("delete_remote",{remote_id})) {
          this._remoteId = "beamer";
          this._selectedButton = null;
          this._render();
        }
      }
    } else if (action === "add-button") {
      const name = window.prompt("Naam voor de nieuwe knop:", "Extra knop");
      if (name?.trim()) await this._ws("add_button", {remote_id,name:name.trim().slice(0,50)});
    }
  }

  async _wsCreateRemote(name) {
    try {
      const result = await this._hass.callWS({type:"ir_remote_studio/add_remote",name});
      await this._refresh();
      return result.remote_id;
    } catch(error) {
      this._message = `Fout: ${error?.message || String(error)}`;
      this._render();
      return null;
    }
  }

  _change(event) {
    if (event.target.dataset.action === "choose-remote") {
      this._remoteId = event.target.value;
      this._selectedButton = null;
      this._message = "";
      if (this._data?.armed && this._admin) this._ws("cancel");
      this._render();
    }
  }

  _buttonHtml(button) {
    const isActive = this._data?.armed?.remote_id === this._remoteId && this._data?.armed?.button_id === button.id;
    const isSelected = this._configure && this._selectedButton === button.id;
    const ready = Boolean(button.code);
    const css = ["key", button.id === "power_on" ? "on": "", button.id === "power_off" ? "off": "", isActive ? "learning":"", isSelected?"selected":"", !ready?"empty":""].filter(Boolean).join(" ");
    return `<button type="button" class="${css}" data-action="button" data-id="${IR_ESCAPE(button.id)}" aria-label="${IR_ESCAPE(button.name)}" title="${IR_ESCAPE(button.name)}${ready?"":" — nog niet ingeleerd"}">
      <ha-icon icon="${IR_ICON(button.icon)}"></ha-icon>
      <span class="key-label">${IR_ESCAPE(button.name)}</span>
      ${this._configure?`<span class="dot ${ready?"done":""}"></span>`:""}
    </button>`;
  }

  _render() {
    if (!this.shadowRoot) return;
    const ac=this._acs.find(s=>s.entity_id===this._remoteId);
    const remote = this._remote;
    const armed = this._data?.armed;
    const groups = remote ? IR_GROUPS.map((group) => {
      const buttons = remote.buttons.filter((b) => b.group === group);
      return buttons.length ? `<div class="group ${group}">${buttons.map((b) => this._buttonHtml(b)).join("")}</div>` : "";
    }).join("") : "";
    const selected = this._button;
    const total = remote?.buttons.length || 0;
    const learned = remote?.buttons.filter((b)=>b.code).length || 0;
    this.shadowRoot.innerHTML = `
      <style>
        .tcl{max-width:340px;margin:auto;background:#f3f4f4;color:#213039;padding:16px;border-radius:26px;box-sizing:border-box}
        .lcd{background:#d7e4dc;padding:18px;border:4px solid white;box-shadow:inset 0 2px 6px #0002;border-radius:18px;text-align:center;font-size:13px}
        .degrees{font-size:52px;font-weight:500;letter-spacing:-2px}
        .row{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
        .tcl .plain{background:white;color:#243340;flex:auto;min-height:44px;padding:8px;box-shadow:0 2px 3px #0002}
        .tcl .active{background:#146b62;color:white}
        .caption{font-size:12px;margin:16px 0 0;color:#526068}
        :host{display:block;color:var(--primary-text-color, #20262c)}
        ha-card{background:var(--ha-card-background,var(--card-background-color,#fff));border-radius:18px;overflow:hidden}
        .frame{padding:18px}.header{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:14px}
        h2{font-size:19px;line-height:1.2;margin:0 0 4px;font-weight:700}.sub{font-size:12px;color:var(--secondary-text-color,#7b8490)}
        button{cursor:pointer;font-family:inherit} .primary,.plain{border:0;border-radius:10px;padding:9px 12px;font-size:12px;font-weight:700}
        .primary{background:var(--primary-color,#1689c8);color:white}.plain{background:var(--secondary-background-color,#edf1f4);color:var(--primary-text-color,#222)}
        select{max-width:100%;width:100%;padding:10px 12px;border-radius:10px;border:1px solid var(--divider-color,#ddd);background:var(--card-background-color,#fff);color:var(--primary-text-color,#222);font-size:14px;margin-bottom:12px}
        .remote{width:min(100%,360px);margin:0 auto;background:#262c32;border:1px solid #39434e;border-radius:27px;padding:20px 18px 24px;box-sizing:border-box;box-shadow:0 12px 26px rgba(0,0,0,.15)}
        .remote-head{color:#dce3ea;display:flex;justify-content:center;gap:7px;align-items:center;font-size:11px;letter-spacing:.09em;margin-bottom:14px}
        .group{display:grid;gap:10px;margin-bottom:13px;grid-template-columns:repeat(3,minmax(0,1fr))}
        .group.up,.group.down{display:flex;justify-content:center}
        .group.up .key,.group.down .key{width:31%}
        .group.volume{grid-template-columns:repeat(2,minmax(0,1fr));margin-top:8px}
        .group.extra{grid-template-columns:repeat(3,minmax(0,1fr));padding-top:12px;border-top:1px solid #3d464f}
        .key{position:relative;border:1px solid #5d6671;background:#3e4751;color:white;min-height:57px;border-radius:15px;display:flex;flex-direction:column;justify-content:center;align-items:center;gap:3px;transition:background .12s,transform .12s;padding:7px 2px}
        .key:active{transform:scale(.95)}.key ha-icon{--mdc-icon-size:23px}.key-label{font-size:10px;font-weight:600;line-height:1.1;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
        .key.on{background:#27855d;border-color:#379a71}.key.off{background:#a73743;border-color:#bc4850}
        .key.empty{opacity:.57}.key.learning{background:#165e9b;opacity:1;box-shadow:0 0 0 3px #66b8ff}.key.selected{outline:2px solid #8dcbff;outline-offset:2px;opacity:1}
        .dot{position:absolute;top:6px;right:7px;width:7px;height:7px;border-radius:50%;background:#db8550}.dot.done{background:#52df91}
        .group.middle .key:nth-child(2){background:#596775;border-radius:50%}
        .info{padding:11px 13px;border:1px solid var(--divider-color,#ddd);background:var(--secondary-background-color,#f6f7f8);margin:12px 0;border-radius:11px;font-size:12px;line-height:1.45;overflow-wrap:anywhere}
        .status{display:flex;justify-content:space-between;gap:12px;color:var(--secondary-text-color,#69717a);font-size:12px;margin:12px 0 0}
        .panel{border:1px solid var(--divider-color,#ddd);padding:13px;border-radius:13px;margin-top:14px}
        .panel-title{font-weight:700;margin-bottom:8px}.actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}.actions button{flex:1 0 100px}
        .hint{font-size:12px;color:var(--secondary-text-color,#69717a);margin-top:6px;line-height:1.5}
        .error{color:var(--error-color,#b71c1c)}
        @media(max-width:380px){.frame{padding:12px}.remote{padding:16px 12px}.group{gap:8px}.key-label{font-size:9px}}
      </style>
      <ha-card><div class="frame">
        <div class="header">
          <div><h2>${IR_ESCAPE(this._config.title)}</h2><div class="sub">Tasmota IR · ${IR_ESCAPE(this._data?.topic || "MQTT")}</div></div>
          ${this._admin ? `<button type="button" class="${this._configure?"primary":"plain"}" data-action="configure">${this._configure?"✓ Gereed":"⚙ Configure"}</button>` : ""}
        </div>
        ${this._data ? `
          <select aria-label="Afstandsbediening kiezen" data-action="choose-remote">${this._data.remotes.map((r) => `<option value="${IR_ESCAPE(r.id)}" ${r.id===this._remoteId?"selected":""}>${IR_ESCAPE(r.name)}</option>`).join("")}${this._acs.map(s=>`<option value="${IR_ESCAPE(s.entity_id)}" ${s===ac?"selected":""}>${IR_ESCAPE(s.attributes.friendly_name||s.entity_id)}</option>`).join("")}</select>
          ${this._configure && this._admin?`<div class="info"><a href="https://my.home-assistant.io/redirect/config_flow_start/?domain=ir_remote_studio" target="_blank" rel="noopener">+ Apparaat toevoegen → Airco → TCL</a></div>`:""}
          ${ac?this._climate(ac):""}
          ${ac?"":remote ? `<div class="remote"><div class="remote-head"><ha-icon icon="mdi:remote-tv"></ha-icon><span>${IR_ESCAPE(remote.name).toUpperCase()}</span></div>${groups}</div>` : "<p>Geen afstandsbediening gevonden.</p>"}
          <div class="status" style="${ac?"display:none":""}"><span>${learned}/${total} knoppen ingeleerd</span><span>${this._data.online===true?"● Controller online":this._data.online===false?"○ Controller offline":"Controllerstatus onbekend"}</span></div>
          ${this._message ? `<div class="info" role="status">${IR_ESCAPE(this._message)}</div>` : ""}
          ${this._configure && !ac ? `
            <div class="info"><strong>Configure-modus</strong><div class="hint">Tik op een virtuele knop en druk binnen 35 seconden op dezelfde knop van de fysieke afstandsbediening. De code wordt automatisch opgeslagen. Groene stip = ingeleerd.</div></div>
            ${armed ? `<div class="info"><strong>📡 Wachten op IR-signaal</strong><div class="hint">Nog ${armed.remaining}s · richt de afstandsbediening op de Athom-controller</div><div class="actions"><button class="plain" data-action="cancel">Annuleren</button></div></div>` : ""}
            ${selected ? `<div class="panel"><div class="panel-title">${IR_ESCAPE(selected.name)} ${selected.code?"✓":"· nog niet ingeleerd"}</div><div class="hint">${selected.code?`${IR_ESCAPE(selected.code.Protocol)} · ${IR_ESCAPE(selected.code.Data)}`:"Druk op deze virtuele knop om het inleren opnieuw te starten."}<br>Herhalingen: ${selected.repeat} ${selected.repeat===45?"(beamer: lang indrukken)":""}</div>
              <div class="actions">
                <button class="plain" data-action="rename">Naam wijzigen</button>
                <button class="plain" data-action="repeat">Herhalingen</button>
                ${selected.code?`<button class="plain" data-action="test">Testen</button><button class="plain" data-action="clear">Code wissen</button>`:""}
                <button class="plain" data-action="delete-button">Knop verwijderen</button>
              </div></div>` : ""}
            <div class="panel"><div class="panel-title">Beheer afstandsbedieningen</div><div class="actions"><button class="primary" data-action="add-remote">+ Nieuwe afstandsbediening</button><button class="plain" data-action="add-button">+ Extra knop</button>${this._remoteId!=="beamer"?`<button class="plain" data-action="delete-remote">Afstandsbediening verwijderen</button>`:""}</div></div>
          ` : ""}
        ` : `<div class="info">${IR_ESCAPE(this._message || "Verbinding maken met de Home Assistant-integratie…")}</div><button class="plain" data-action="reload">Opnieuw proberen</button>`}
      </div></ha-card>`;
  }
}

if (!customElements.get("ir-remote-studio-card")) customElements.define("ir-remote-studio-card", IRRemoteStudioCard);
window.customCards = window.customCards || [];
if (!window.customCards.some((card) => card.type === "ir-remote-studio-card")) {
  window.customCards.push({type:"ir-remote-studio-card",name:"IR Remote Studio",description:"Universele Tasmota-IR afstandsbediening met inleerfunctie"});
}
