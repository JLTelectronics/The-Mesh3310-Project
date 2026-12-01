"""Naden dichtzetten: spooreinden die tot 0,02 mm naast het midden van een via of pad, of naast een ander spooreinde
van hetzelfde net liggen (afrondingsresten van router en export), precies op dat punt zetten. Elektrisch verandert er
niets (ze overlappen al); in KiCad wordt het één knooppunt in plaats van twee 'blobs'. DRC keurt; wat botst gaat terug.

  python3 tools/naden.py        # KiCad-python, werkt op het bord in kilib.PROJ
"""
import os, sys
from collections import defaultdict
import pcbnew

sys.path.insert(0, os.path.dirname(__file__))
import kilib, route_ronde

PCB = os.path.join(kilib.PROJ, kilib.NAAM + ".kicad_pcb")
MAX = int(float(os.environ.get("NADEN_MAX", "0.02")) * 1e6)   # mm; groter mag alleen als het stuk 0/45/90 blijft


def main():
    b = pcbnew.LoadBoard(PCB)
    tr = [t for t in b.GetTracks() if t.GetClass() == "PCB_TRACK"]
    ankers = defaultdict(list)                  # (net, laag of None) -> exacte punten (via-, padmiddens)
    for v in b.GetTracks():
        if v.GetClass() == "PCB_VIA":
            ankers[(v.GetNetCode(), None)].append((v.GetPosition().x, v.GetPosition().y))
    for fp in b.GetFootprints():
        for p in fp.Pads():
            for L in (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.In2_Cu, pcbnew.B_Cu):
                if p.IsOnLayer(L):
                    ankers[(p.GetNetCode(), L)].append((p.GetPosition().x, p.GetPosition().y))
    # spooreinden die vaker voorkomen zijn ook ankers (een knooppunt)
    tel = defaultdict(int)
    for t in tr:
        for q in (t.GetStart(), t.GetEnd()):
            tel[(t.GetNetCode(), t.GetLayer(), q.x, q.y)] += 1
    for (n, L, x, y), k in tel.items():
        if k >= 2:
            ankers[(n, L)].append((x, y))

    def doel(t, q):
        best = None
        for key in ((t.GetNetCode(), None), (t.GetNetCode(), t.GetLayer())):
            for a in ankers.get(key, []):
                d = max(abs(a[0] - q.x), abs(a[1] - q.y))
                if d == 0:
                    return None                 # ligt al precies op een via-/pad-/knooppuntmidden: blijft staan
                if d <= MAX and (best is None or d < best[0]):
                    best = (d, a)
        return best[1] if best else None

    gewijzigd = []
    for t in tr:
        for get, put in ((t.GetStart, t.SetStart), (t.GetEnd, t.SetEnd)):
            q = get()
            if tel[(t.GetNetCode(), t.GetLayer(), q.x, q.y)] >= 2:
                continue                        # zelf al een knooppunt: niet verschuiven
            a = doel(t, q)
            if a and MAX > 20000:
                # verder dan 0,02 mm: alleen als het spoor daarna nog precies 0/45/90 graden loopt
                o = t.GetEnd() if get == t.GetStart else t.GetStart()
                dx, dy = a[0] - o.x, a[1] - o.y
                if not (dx == 0 or dy == 0 or abs(abs(dx) - abs(dy)) <= 2):
                    a = None
            if a:
                gewijzigd.append((t, put, (q.x, q.y))); put(pcbnew.VECTOR2I(*a))
    print(f"naden: {len(gewijzigd)} spooreinden op hun via-/pad-/knooppuntmidden gezet", flush=True)
    rep = route_ronde.drc(b)
    slecht = {it["uuid"] for v in rep["violations"] if v["type"] in route_ronde.FOUT for it in v["items"]}
    terug = [(t, put, q) for t, put, q in gewijzigd if t.m_Uuid.AsString() in slecht]
    for t, put, q in terug:
        put(pcbnew.VECTOR2I(*q))
    rep = route_ronde.drc(b)
    print(f"naden klaar: {len(gewijzigd) - len(terug)} vast, {len(terug)} terug; DRC "
          f"{sum(1 for v in rep['violations'] if v['severity'] == 'error')} fouten, {len(rep.get('unconnected_items', []))} open")
    b.Save(PCB)


if __name__ == "__main__":
    main()
