"""Na doolhof_kicad.py vervang2: teruggezette (oude) sporen en via's komen uit een export met afgeronde coördinaten
(0,1 um). Dit zet ze weer op de exacte coördinaten uit het bord van vóór de ronde, zodat een spoor dat precies op een
regelgrens lag (keepout, afstand) daar niet net overheen staat.
  python3 tools/exact_terug.py bord_voor.kicad_pcb            # KiCad-python, werkt op het bord in kilib.PROJ
"""
import os, sys
import pcbnew
sys.path.insert(0, os.path.dirname(__file__))
import kilib

PCB = os.path.join(kilib.PROJ, kilib.NAAM + ".kicad_pcb")
R = lambda v: round(v / 1e6, 4)
oud = pcbnew.LoadBoard(sys.argv[1])
punt = {}
for t in oud.GetTracks():
    for p in ((t.GetPosition(),) if t.GetClass() == "PCB_VIA" else (t.GetStart(), t.GetEnd())):
        punt[(t.GetNetname(), R(p.x), R(p.y))] = (p.x, p.y)
b = pcbnew.LoadBoard(PCB)
n = 0
for t in b.GetTracks():
    if t.GetClass() == "PCB_VIA":
        q = punt.get((t.GetNetname(), R(t.GetPosition().x), R(t.GetPosition().y)))
        if q and q != (t.GetPosition().x, t.GetPosition().y):
            t.SetPosition(pcbnew.VECTOR2I(*q)); n += 1
    else:
        for get, put in ((t.GetStart, t.SetStart), (t.GetEnd, t.SetEnd)):
            p = get(); q = punt.get((t.GetNetname(), R(p.x), R(p.y)))
            if q and q != (p.x, p.y):
                put(pcbnew.VECTOR2I(*q)); n += 1
b.Save(PCB)
print(f"exact_terug: {n} punten teruggezet op hun oude coördinaat")
