# Tools voor de Mesh3310-print

Scripts om de print na te kijken en de routering op te schonen. Alles werkt op
`Kicad_Mesh3310/Mesh3310.kicad_pcb` en laat de DRC van KiCad steeds de scheidsrechter zijn.

Benodigd op deze pc:
- KiCad 10 (`kicad-cli`, en `pcbnew` in `/usr/bin/python3`)
- Router-python met numpy/scipy/pillow/shapely: `~/.local/venvs/pcb/bin/python`
  (shapely-scripts kunnen ook met `uv run --with shapely python ...`)

## router/ – netjes herrouteren (overgenomen van de ZP Sense, `Mark-Pompen/pcbs/pompcarrier/revB2/tools`)

Rasterrouter (A*, C-versnelling `astar_netjes.so`) die per net de sporen weghaalt en opnieuw legt met
voorkeursrichtingen per laag, weinig bochten en bundels. Per net: export -> router -> vervangen -> DRC; keurt de DRC
af of ontstaat er een open verbinding, dan gaat het bord terug naar de stand van vóór dat net.

```
cd tools
NETJES_GANG=0 NETJES_I2_KOST=3 ~/.local/venvs/pcb/bin/python router/netjes_per_net.py netten.json /tmp/werkmap
```

- `netten.json`: lijst met netnamen.
- Aanpassingen voor de Mesh3310:
  - `router/regels.py`: netklassen en afstanden van de Mesh3310 (geen HV).
  - `router/kilib.py`: project = `Kicad_Mesh3310/Mesh3310` (overschrijven met `PCB_PROJ`/`PCB_NAAM`).
  - Fanout rond fijne-steek-chips blijft vast liggen: `ROUTER_VAST_FP` (standaard `U13,U12`),
    `ROUTER_VAST_MARGE` (standaard 1,0 mm). De router komt op 0,5 mm steek niet zelf uit de chip.
  - In1 (GND-vlak over F/B/In1) wordt herkend en blijft vrij; In2 is het 3V3-vlak: `NETJES_I2_KOST` maakt het
    duur, `ROUTER_GEEN_IN2=1` verbiedt het.
  - Via's 0,45/0,25 mm (`NETJES_VIA_D`, `NETJES_VIA_DRILL`).
  - `NETJES_GANG=0`: geen terugval op de oude route (die gaf afstandsfouten).
  - `ROUTER_RF_KEEPOUT=0.8`: binnen 0,8 mm van RF-koper (netklassen met RF/ANT) geen ander koper op F.Cu en dus geen
    via's van andere netten (massastrook tussen RF-spoor en via-hek blijft heel). `NETJES_FORCEER=1`: nieuwe route ook
    nemen als de oude goedkoper is (bv. omdat de oude in zo'n keepout ligt).
  - Viaprijs: `NETJES_VIA` (keuring) en `DOOLHOF_VIA_KOST` (zoeken), standaard 40 rastercellen (2 mm spoor). Voor
    lange netten die anders veel van laag wisselen 200–500 gebruiken.
  - De keuring vergelijkt met het aantal DRC-fouten bij de start (de 16 bekende randmeldingen van de
    backlight-led-uitsparingen), niet met nul.
- Werkt in KiCad 10-formaat en vult de zones met `kicad-cli` (de DRC draait met `--refill-zones`).

## Losse scripts (shapely, op de tekst van het bord; KiCad 9- en 10-formaat)

Volgorde na een routerronde: `dedupe.py` → `pass_vias.py`/`pass_vias2.py` → `pass_center.py` → `pass_simplify.py`
(`pass_simplify_uitsluiten.json`) → DRC met `--refill-zones --save-board` → `dangling.py` met die DRC-json → DRC → `gerbers.sh`.
Na elke stap de DRC: 16 fouten (led-uitsparingen) en 0 open verbindingen.

| Script | Wat |
|---|---|
| `kicadlib.py` | Bord inlezen (ook custom pads en Edge.Cuts), afstanden controleren, vulling lokaal inkorten en wegschrijven |
| `pass_vias.py` | Via's uit gesoldeerde pads naar een dog-bone ernaast |
| `pass_vias2.py` | Wat `pass_vias.py` niet lukt: naar een bestaande via van hetzelfde net, kleinere dog-bone (0,35/0,2), ruim zoeken in een rooster binnen 1,5 mm met via 0,35/0,2 of 0,3/0,15, of weg als de pad in de eigen vulling ligt (`pass_vias2_uitsluiten.json`: daar niet weghalen, het splitste de GND-vulling; verplaatsen mag wel). Bij NIET staat waarom (meestal: geen plek met 0,2 mm gat-afstand) |
| `dedupe.py` | Dubbele spoorstukken weg (zelfde net/laag/eindpunten) en stukjes < 0,06 mm samenvoegen zonder dat de aansluitende sporen van richting veranderen (`DEDUPE_SKIP=dedupe_overslaan.json` voor plekken waar dat een afstandsfout gaf) |
| `trapjes.py` | Reeksen korte stukken (< 0,35 mm) midden in een spoor vervangen door hoogstens twee stukken op 0/45/90°, met gat-afstand 0,2 mm |
| `knikjes.py` | Rapport: zichtbare korte stukken tussen twee bochten |
| `doorschiet_0312.py` | Eenmalig (03-12-2026): vier sporen recht door het padmidden (R55, C88, C82, C29) |
| `mooi_0312.py` | Eenmalig (03-12-2026): VSYS bij U9 en FB1/U3, VBUS onder BT2, CHG bij X4 (B.Cu) |
| `mooi_0312b.py` | Eenmalig (03-12-2026): VSYS-knooppunt bij FB1 (B.Cu) |
| `net_terug.py` | Eén net terugzetten naar de routing uit een ander bord (`/usr/bin/python3 net_terug.py bron doel net`) |
| `c34_swo_0312.py` | Eenmalig (03-12-2026): +3V3 AD23→C34/C40 en P1.00_SWO onder U13 |
| `rare_stapjes.py` | Rapport: verspringingen (evenwijdig stuk, kort stapje, evenwijdig stuk), scherpe hoeken, stukken niet op 0/45/90°, bultjes (`… bord uit.json`) |
| `glad.py` | Vondsten van `rare_stapjes.py` gladstrijken: stuk keten vervangen door ≤ 2 stukken 0/45/90°, of bij een scheef stuk het knikpunt langs het buurstuk schuiven. `GLAD_SMAL=0.127`: signaalnetten (geen voeding/DEC/RF) mogen daarvoor smaller |
| `col3_0312.py` | Eenmalig (03-12-2026): COL_3 langs Q5/Q6 recht, 0,127 mm |
| `glad_via.py` | Zoals `glad.py`, maar mag losse vlak-via's (GND/+3V3 zonder sporen, > 1,5 mm van RF) tot 0,6 mm opschuiven als die het enige obstakel zijn |
| `viapad_via.py` | Via-in-pad met hetzelfde idee; meldt per via wat er in de weg zit |
| `silk.py` | Silkscreen-meldingen van de DRC oplossen in het bord: lijnen inkorten bij pads/rand/andere opdruk, pin-1-merken tot 1 mm verschuiven, overlappende testpuntcirkels weg (`PYTHONPATH=<shapely> /usr/bin/python3 silk.py bord drc.json`) |
| `lengtes.py` | Spoorlengtes en via's per groep (QSPI, USB, I2S, LoRa-SPI, SIM), voor één of twee borden |
| `lcsc_sync.py` | Velden van de voetafdrukken (LCSC, MPN, ...) gelijk aan het schema; met de DRC-json erbij ook lege/afwijkende velden. Een paar keer herhalen: KiCad meldt per onderdeel één verschil tegelijk |
| `stompjes.py` | Spooreinden die niet netjes aansluiten: alleen in de vulling ('vlak'), alleen via overlappend koper ('overlap') of nergens/net naast een pad ('los'). `write`: overlap naar de hartlijn, vlak-stompjes weg (nooit op In1/In2 bij GND/+3V3: koppelstukjes tussen eilandjes) |
| `simio_0312.py` | Eenmalig (03-12-2026): SIM_IO bij U6 en de B.Cu-aansluiting bij de via netjes |
| `verbreed.py` | Sporen verbreden waar ruimte is (`SIGNAAL` = alle signaalnetten; optioneel een uitsluitlijst) (tot 0,4 mm, nooit breder dan de pad waar het in eindigt; afstand en gat-afstand gecontroleerd) |
| `breedte_gelijk.py` | Eén breedte per spoorstuk (tussen pads/via's/splitsingen): de grootste die past, voeding nooit smaller; stukken uit een uitsluitlijst blijven |
| `stubs.py` | Rapport: sporen die over een pad-/viamidden heen schieten en dubbele verbindingen (lussen) per net |
| `lussen_0312.py` | Eenmalig (03-12-2026): drie dubbele pad-naar-via-verbindingen weg |
| `dangling.py` | DRC-meldingen `track_dangling`/`via_dangling` oplossen: overschietende einden naar het snijpunt, dode eindjes weg (draait met `/usr/bin/python3`, pcbnew) |
| `pass_simplify.py` | Spoorketens rechttrekken (0/45/90°, geen stapjes) |
| `pass_center.py` | Spooreinden naar het padmidden |
| `j10fix.py` | Eenmalige reparatie van de oorluidspreker J10 (01-12-2026) |
| `viapad.py`, `offcenter.py`, `corners2.py`, `parallel.py` | Analyses: via-in-pad, scheve spooreinden (`offcenter.py bord lijst` geeft de lijst), bochten, parallelle sporen |
| `filldiff.py`, `fillgrow.py` | Vulling vergelijken tussen twee borden |
| `render.py` | PNG van een stuk van een koperlaag (`SCALE=px/mm`) |
| `jlc_pos.py` | JLC-positiebestand uit KiCads positie-export (zelfde opmaak als het bestaande; rotatie 0–360) |
| `gerbers.sh` | Gerbers + boorbestanden opnieuw naar `productie/gerber` |
