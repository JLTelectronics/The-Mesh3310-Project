"""Velden van de voetafdrukken (LCSC, MPN, PN, MF, Resource, Voltage, ..., Datasheet) gelijk zetten aan het schema
(het schema is de bron van de JLC-stuklijst). Nieuwe velden worden verborgen.
gebruik: kicad-cli sch export bom --fields 'Reference,LCSC,MPN,...,${DATASHEET}' --group-by '' --labels 'Ref,LCSC,MPN,...,Datasheet'
             -o sch.csv <schema>
         /usr/bin/python3 lcsc_sync.py bord.kicad_pcb sch.csv [drc.json]"""
import sys, csv, collections, pcbnew
B = pcbnew.LoadBoard(sys.argv[1])
rows = {r['Ref']: r for r in csv.DictReader(open(sys.argv[2]))}
FPS = list(B.GetFootprints()); tel = collections.Counter()
for f in FPS:
    r = rows.get(f.GetReference())
    if not r: continue
    for k, v in r.items():
        if k == 'Ref' or not v: continue
        if k == 'Datasheet':
            if f.GetFieldText('Datasheet') != v: f.SetField('Datasheet', v); tel['Datasheet gewijzigd'] += 1
            continue
        if f.HasField(k):
            if f.GetFieldText(k) != v: f.SetField(k, v); tel[k + ' gewijzigd'] += 1
        else:
            f.SetField(k, v); tel[k + ' nieuw'] += 1
            fld = f.GetField(k)
            if fld: fld.SetVisible(False)
# rest uit de DRC-json (derde argument): ontbrekende (lege) velden en afwijkingen bij onderdelen buiten de stuklijst
if len(sys.argv) > 3:
    import json, re
    fp = {f.GetReference(): f for f in FPS}
    for x in json.load(open(sys.argv[3])).get('schematic_parity', []):
        ref = x['items'][0]['description'].replace('Footprint ', '')
        f = fp.get(ref)
        if f is None: continue
        m = re.match(r"Missing symbol field '([^']+)' in footprint", x['description'])
        if m and not f.HasField(m.group(1)):
            f.SetField(m.group(1), ''); fld = f.GetField(m.group(1)); fld.SetVisible(False); tel[m.group(1) + ' leeg toegevoegd'] += 1
        m = re.match(r"Field '([^']+)' differs \(PCB: '(.*)', Schematic: '(.*)'\)$", x['description'])
        if m: f.SetField(m.group(1), m.group(3)); tel[m.group(1) + ' uit DRC'] += 1
pcbnew.SaveBoard(sys.argv[1], B); print(dict(tel))
