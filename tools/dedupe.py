"""Dubbele spoorstukken weg en piepkleine stukjes (< MIN mm) samenvoegen.

  - zelfde net, laag en eindpunten (ook omgekeerd): alleen de breedste blijft;
  - een stukje korter dan MIN: weg, en de andere sporen die in het ene eind aansluiten schuiven naar het andere eind
    (het eind in een pad of via blijft staan).
gebruik: /usr/bin/python3 dedupe.py bord.kicad_pcb [write]
"""
import sys, math, collections, pcbnew
MIN = 0.06
import os, json
# plekken (x, y) waar samenvoegen een afstandsfout gaf: daar binnen 1 mm niets samenvoegen
_skip = os.environ.get('DEDUPE_SKIP') or os.path.join(os.path.dirname(os.path.abspath(__file__)), 'dedupe_overslaan.json')
SKIP = json.load(open(_skip)) if os.path.exists(_skip) else []   # standaard tools/dedupe_overslaan.json
B = pcbnew.LoadBoard(sys.argv[1]); WRITE = len(sys.argv) > 2 and sys.argv[2] == 'write'
mm = lambda p: (pcbnew.ToMM(p.x), pcbnew.ToMM(p.y))
V = lambda q: pcbnew.VECTOR2I(pcbnew.FromMM(q[0]), pcbnew.FromMM(q[1]))
k3 = lambda p: (round(p[0], 3), round(p[1], 3))
uid = lambda o: o.m_Uuid.AsString()
gone = set()
live = lambda: [t for t in B.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T and uid(t) not in gone]

# 1. dubbele stukken
groups = collections.defaultdict(list)
for t in live():
    a, e = k3(mm(t.GetStart())), k3(mm(t.GetEnd()))
    groups[(t.GetNetname(), t.GetLayer(), min(a, e), max(a, e))].append(t)
dup = 0
for k, ts in groups.items():
    if len(ts) < 2: continue
    ts.sort(key=lambda t: -t.GetWidth())
    for t in ts[1:]: gone.add(uid(t)); dup += 1
print('dubbel weg', dup)

# 2. piepkleine stukjes
vias = [t for t in B.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
pads = [p for f in B.GetFootprints() for p in f.Pads() if p.GetNetname()]
def anchored(p, n, ly):
    if any(v.GetNetname() == n and math.dist(mm(v.GetPosition()), p) < 1e-3 for v in vias): return 2
    if any(pd.GetNetname() == n and pd.IsOnLayer(ly) and math.dist(mm(pd.GetPosition()), p) < 1e-3 for pd in pads): return 2
    if any(pd.GetNetname() == n and pd.IsOnLayer(ly) and pd.HitTest(V(p)) for pd in pads): return 1
    return 0
def angle_ok(p, q):
    """True als p->q op 0/45/90° ligt (of te kort is om te tellen)"""
    if math.dist(p, q) < 0.1: return True
    a = math.degrees(math.atan2(q[1] - p[1], q[0] - p[0])) % 45
    return min(a, 45 - a) < 0.01
tiny = 0; skip_id = set()
changed = True
while changed:
    changed = False
    for t in live():
        a, e = mm(t.GetStart()), mm(t.GetEnd())
        if math.dist(a, e) >= MIN: continue
        if uid(t) in skip_id or any(math.dist(a, q) < 1.0 for q in SKIP): continue
        n, ly = t.GetNetname(), t.GetLayer()
        # kies het eind dat blijft zo dat de sporen die meeschuiven hun richting (0/45/90°) houden
        choice = None
        for keep, drop in sorted(((a, e), (e, a)), key=lambda c: -anchored(c[0], n, ly)):
            if anchored(drop, n, ly) == 2: continue
            ok = True
            for o in live():
                if uid(o) == uid(t) or o.GetNetname() != n or o.GetLayer() != ly: continue
                for P, Q in ((mm(o.GetStart()), mm(o.GetEnd())), (mm(o.GetEnd()), mm(o.GetStart()))):
                    if math.dist(P, drop) < 1e-3 and math.dist(keep, drop) > 0.005 and not (angle_ok(P, Q) <= angle_ok(keep, Q)):
                        ok = False
            if ok: choice = (keep, drop); break
        if choice is None: skip_id.add(uid(t)); continue
        keep, drop = choice
        gone.add(uid(t)); tiny += 1; changed = True
        for o in live():
            if o.GetNetname() != n or o.GetLayer() != ly: continue
            if math.dist(mm(o.GetStart()), drop) < 1e-3: o.SetStart(V(keep))
            if math.dist(mm(o.GetEnd()), drop) < 1e-3: o.SetEnd(V(keep))
        break
print('piepklein weg', tiny)
for t in list(B.GetTracks()):
    if uid(t) in gone: B.Remove(t)
if WRITE: pcbnew.SaveBoard(sys.argv[1], B)
