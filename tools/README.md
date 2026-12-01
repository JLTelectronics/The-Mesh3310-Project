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
  - De keuring vergelijkt met het aantal DRC-fouten bij de start (de 16 bekende randmeldingen van de
    backlight-led-uitsparingen), niet met nul.
- Werkt in KiCad 10-formaat en vult de zones met `kicad-cli` (de DRC draait met `--refill-zones`).

## Losse scripts (shapely, op de tekst van het bord)

| Script | Wat |
|---|---|
| `kicadlib.py` | Bord inlezen (ook custom pads en Edge.Cuts), afstanden controleren, vulling lokaal inkorten en wegschrijven |
| `pass_vias.py` | Via's uit gesoldeerde pads naar een dog-bone ernaast |
| `pass_simplify.py` | Spoorketens rechttrekken (0/45/90°, geen stapjes) |
| `pass_center.py` | Spooreinden naar het padmidden |
| `j10fix.py` | Eenmalige reparatie van de oorluidspreker J10 (01-12-2026) |
| `viapad.py`, `offcenter.py`, `corners2.py`, `parallel.py` | Analyses: via-in-pad, scheve spooreinden, bochten, parallelle sporen |
| `filldiff.py`, `fillgrow.py` | Vulling vergelijken tussen twee borden |
| `render.py` | PNG van een stuk van een koperlaag (`SCALE=px/mm`) |
| `gerbers.sh` | Gerbers + boorbestanden opnieuw naar `productie/gerber` |
