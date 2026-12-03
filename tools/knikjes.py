"""Rapport: zichtbare korte spoorstukken (< MAXL mm) die niet onder een pad of via liggen, met beide einden aan een
ander spoorstuk (dus een knikje/trapje midden in een spoor). gebruik: /usr/bin/python3 knikjes.py bord [MAXL]"""
import sys, math, collections, pcbnew
B = pcbnew.LoadBoard(sys.argv[1]); MAXL = float(sys.argv[2]) if len(sys.argv) > 2 else 0.3
mm = lambda p: (round(pcbnew.ToMM(p.x), 3), round(pcbnew.ToMM(p.y), 3))
V = lambda q: pcbnew.VECTOR2I(pcbnew.FromMM(q[0]), pcbnew.FromMM(q[1]))
tr = [t for t in B.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T]
vias = [t for t in B.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
pads = [p for f in B.GetFootprints() for p in f.Pads()]
ends = collections.Counter()
for t in tr:
    for p in (mm(t.GetStart()), mm(t.GetEnd())): ends[(p, t.GetLayer(), t.GetNetname())] += 1
def covered(p, ly):
    return any(math.dist(mm(v.GetPosition()), p) < pcbnew.ToMM(v.GetWidth(pcbnew.F_Cu)) / 2 for v in vias) or \
           any(pd.IsOnLayer(ly) and pd.HitTest(V(p)) for pd in pads)
out = []
for t in tr:
    a, e = mm(t.GetStart()), mm(t.GetEnd()); L = math.dist(a, e)
    if L >= MAXL: continue
    ly, n = t.GetLayer(), t.GetNetname()
    if covered(a, ly) or covered(e, ly): continue
    if ends[(a, ly, n)] < 2 or ends[(e, ly, n)] < 2: continue
    out.append((n, t.GetLayerName(), a, e, round(L, 3)))
for o in sorted(out): print(o)
print('knikjes', len(out), collections.Counter(o[1] for o in out))
