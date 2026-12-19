# IR Remote Studio 2.0.0

Home Assistant met Tasmota MQTT en TCL112AC. De bestaande knoppenkaart blijft bruikbaar. De airco verschijnt ook als climate-entiteit.

[Open in HACS](https://my.home-assistant.io/redirect/hacs_repository/?owner=Gietje00&repository=ir-remote-studio&category=integration)

## Bijwerken vanaf v1

1. Maak een Home Assistant-back-up. Bewaar de map van v1, de oude kaart en de huidige YAML. Laat de bestaande regel voor ir_remote_studio met mqtt_topic staan. De v1-opslag in .storage/ir_remote_studio.data blijft in gebruik. Bewerk die nooit handmatig.
2. Kopieer uit het uitgepakte pakket alleen de map custom_components/ir_remote_studio naar /config/custom_components/ir_remote_studio. Controleer of manifest.json rechtstreeks in die map staat. Dit kan ook via HACS, menu Aangepaste repositories, https://github.com/Gietje00/ir-remote-studio, type Integratie.
3. Controleer je configuratie en herstart Home Assistant. Verwijder bij Dashboards → Bronnen alleen de oude verwijzing /local/ir-remote-studio-card.js?v=1 (ook bij andere versienummers). Bewaar het bestand voor herstel. Bij YAML-bronnen haal je die verwijzing uit je dashboardconfiguratie. V2 laadt de kaart automatisch. Herlaad de frontend volledig.
4. Controleer een bekende beamerknop. Gebruik Configure → Apparaat toevoegen → Airco → TCL of Instellingen → Apparaten en diensten → Integratie toevoegen → IR Remote Studio. De eerste route opent My Home Assistant. Kies de juiste instantie. Vul de naam TCL Airco en het bestaande Tasmota-topic in, zonder tele/ en /RESULT. Kies eventueel een temperatuursensor. Later wijzigen via de integratieopties.
5. Selecteer de airco in het keuzemenu. Een nieuwe kaart gebruikt type custom:ir-remote-studio-card. In de kaartconfiguratie kan remote de werkelijke entiteits-ID bevatten, bijvoorbeeld climate.tcl_airco. De standaard thermostaatkaart werkt ook.

## Werking en grenzen

Eén TCL-airco per uniek MQTT-topic. Houd controllers in aparte IR-zones. Gewone ingeleerde knoppen gebruiken de standaardcontroller uit de YAML, of bij een nieuwe installatie zonder YAML de eerste configuratie. De actie ir_remote_studio.press met remote_id beamer en button_id power_off gebruikt het opgeslagen aantal herhalingen.

De getoonde stand is de laatste opdracht, geen bevestiging van het apparaat. Bij eerste gebruik is de uitgangsstand uit en is verwarmen op 22 °C vooringesteld. Een modus kiezen start de airco. Temperatuur, swing, fan en preset wijzigen bij uitgeschakelde airco bereidt alleen de volgende opdracht voor. De sensor toont de kamertemperatuur en regelt de airco niet. Gebruik °C voor deze kaart. Extra standen hangen af van model en firmware.

Alleen herkenbare reguliere TCL112AC-berichten met geldige controlesom werken de stand bij. Speciale type 2-berichten, UNKNOWN en retained berichten worden genegeerd. Als je Athom uitsluitend zulke berichten ontvangt, synchroniseert de fysieke bediening niet. De kaart bevat geen onbewezen GEN, I FEEL, Gentle Wind of reinigingscommando's.

## Testen en terugzetten

Voer python tests/check.py en node tests/card.cjs uit voor losse simulaties. Voor de mobiele weergave vereist tests/mobile.py Playwright en Chromium. Test de versie vóór dagelijks gebruik in je eigen Home Assistant. Controleer de logs, de opgeslagen knoppen en de opdrachten verwarmen, temperatuur wijzigen en uitschakelen.

Herstel bij problemen je back-up. Of verwijder eerst de nieuwe TCL-integratie via de interface, herstel de v1-component en de oude kaartbron en herstart. Laat de MQTT-configuratie en de opslag van je knoppen intact.
