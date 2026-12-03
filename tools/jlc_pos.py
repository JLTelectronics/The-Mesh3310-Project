"""JLC-positiebestand maken uit KiCads positie-export (zelfde opmaak als productie/Mesh3310-JLC-positie.csv):
Designator, Mid X/Y met 'mm', Top/Bottom, rotatie 0..360.
gebruik: kicad-cli pcb export pos --format csv --units mm --exclude-dnp -o positie.csv bord.kicad_pcb
         python3 jlc_pos.py positie.csv JLC-positie.csv"""
import csv, sys
rows = list(csv.DictReader(open(sys.argv[1])))
with open(sys.argv[2], 'w', newline='') as f:
    f.write('Designator,Mid X,Mid Y,Layer,Rotation\n')
    for r in rows:
        rot = float(r['Rot']) % 360
        rs = ('%d' % round(rot)) if abs(rot - round(rot)) < 1e-6 else ('%g' % rot)
        f.write('%s,%.4fmm,%.4fmm,%s,%s\n' % (r['Ref'], float(r['PosX']), float(r['PosY']), r['Side'].capitalize(), rs))
