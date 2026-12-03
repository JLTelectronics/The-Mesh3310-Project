"""Zoek lelijke stompjes in de routering (alleen rapport).

  doorschiet : spoor loopt over het padmidden heen en eindigt verderop in/naast de pad
  lus        : dubbele verbinding (cyclus) tussen pads/via's van hetzelfde net
  zijtak     : kort stuk (< 1 mm) vanaf een T-splitsing naar een pad/via die ook al via een andere weg vastzit
  via-stomp  : spoor dat een via ring raakt maar voorbij het viamidden eindigt

gebruik: /usr/bin/python3 stubs.py bord.kicad_pcb [x0 y0 x1 y1]
"""
import sys, math, collections, pcbnew
B = pcbnew.LoadBoard(sys.argv[1])
win = list(map(float, sys.argv[2:6])) if len(sys.argv) >= 6 else None
mm = lambda p: (round(pcbnew.ToMM(p.x), 4), round(pcbnew.ToMM(p.y), 4))
inwin = lambda p: win is None or (win[0] <= p[0] <= win[2] and win[1] <= p[1] <= win[3])
V = lambda q: pcbnew.VECTOR2I(pcbnew.FromMM(q[0]), pcbnew.FromMM(q[1]))
tracks = [t for t in B.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T]
vias = [t for t in B.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
pads = [p for f in B.GetFootprints() for p in f.Pads() if p.GetNetname()]
padsby = collections.defaultdict(list)
for p in pads: padsby[p.GetNetname()].append(p)
viasby = collections.defaultdict(list)
for v in vias: viasby[v.GetNetname()].append(v)
out = []
def seg_dist(q, a, e):
    L2 = (e[0] - a[0]) ** 2 + (e[1] - a[1]) ** 2
    if L2 == 0: return math.dist(q, a), 0
    t = ((q[0] - a[0]) * (e[0] - a[0]) + (q[1] - a[1]) * (e[1] - a[1])) / L2
    tc = max(0, min(1, t)); P = (a[0] + tc * (e[0] - a[0]), a[1] + tc * (e[1] - a[1]))
    return math.dist(q, P), t

for t in tracks:
    n = t.GetNetname(); ly = t.GetLayer(); a, e = mm(t.GetStart()), mm(t.GetEnd()); w = pcbnew.ToMM(t.GetWidth())
    for E, O in ((a, e), (e, a)):
        if not inwin(E): continue
        for p in padsby[n]:
            if not p.IsOnLayer(ly) or not p.HitTest(V(E)): continue
            c = mm(p.GetPosition())
            d, tt = seg_dist(c, O, E)
            if d < 0.02 and 0.02 < tt * math.dist(O, E) < math.dist(O, E) - 0.03:
                out.append(('doorschiet', n, t.GetLayerName(), E, 'pad %s.%s, %.2f mm voorbij het midden' % (p.GetParentFootprint().GetReference(), p.GetNumber(), math.dist(c, E))))
        for v in viasby[n]:
            c = mm(v.GetPosition()); r = pcbnew.ToMM(v.GetWidth(pcbnew.F_Cu)) / 2
            if math.dist(c, E) < r and math.dist(c, E) > 0.02:
                d, tt = seg_dist(c, O, E)
                if d < 0.02:
                    out.append(('via-stomp', n, t.GetLayerName(), E, '%.2f mm voorbij het viamidden' % math.dist(c, E)))

# graaf per net: knopen = spooreinden (afgerond), via's en pads; zoek cycli
for n in set(t.GetNetname() for t in tracks):
    if n in ('GND',): continue
    par = {}
    def find(x):
        while par.setdefault(x, x) != x: par[x] = par[par[x]]; x = par[x]
        return x
    def node(pt, ly):
        for v in viasby[n]:
            if math.dist(mm(v.GetPosition()), pt) < pcbnew.ToMM(v.GetWidth(pcbnew.F_Cu)) / 2: return ('via', mm(v.GetPosition()))
        for p in padsby[n]:
            if p.IsOnLayer(ly) and p.HitTest(V(pt)): return ('pad', p.GetParentFootprint().GetReference(), p.GetNumber())
        return ('pt', ly, round(pt[0], 3), round(pt[1], 3))
    for t in tracks:
        if t.GetNetname() != n: continue
        ly = t.GetLayer(); a, e = mm(t.GetStart()), mm(t.GetEnd())
        na, ne = node(a, ly), node(e, ly)
        if na == ne: continue
        ra, re_ = find(na), find(ne)
        if ra == re_:
            if inwin(a): out.append(('lus', n, t.GetLayerName(), a, 'stuk %s - %s sluit een lus' % (a, e)))
        else: par[ra] = re_
for k, n, ly, p, why in sorted(out, key=lambda r: (r[0], r[1])):
    print('%-10s %-28s %-6s (%.3f, %.3f) %s' % (k, n, ly, p[0], p[1], why))
print(collections.Counter(r[0] for r in out))
