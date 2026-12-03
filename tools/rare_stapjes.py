"""Rapport: rare vormen in sporen (alleen buiten pads en via's).

  verspring : kort stuk (< 0,8 mm) tussen twee evenwijdige stukken in dezelfde richting (zijwaartse stap)
  scherp    : hoek kleiner dan 90° tussen twee stukken
  scheef    : stuk dat niet op 0/45/90° ligt (langer dan 0,05 mm)
  bult      : drie stukken waarbij het spoor terugloopt (richting 1 en 3 tegengesteld, midden < 1,5 mm)

gebruik: /usr/bin/python3 rare_stapjes.py bord.kicad_pcb [uit.json]
"""
import sys, math, json, collections, pcbnew
B = pcbnew.LoadBoard(sys.argv[1])
mm = lambda p: (round(pcbnew.ToMM(p.x), 3), round(pcbnew.ToMM(p.y), 3))
V = lambda q: pcbnew.VECTOR2I(pcbnew.FromMM(q[0]), pcbnew.FromMM(q[1]))
tr = [t for t in B.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T]
vias = [(mm(t.GetPosition()), pcbnew.ToMM(t.GetWidth(pcbnew.F_Cu)) / 2) for t in B.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
pads = [p for f in B.GetFootprints() for p in f.Pads()]
def covered(p, ly):
    return any(math.dist(c, p) < r for c, r in vias) or any(pd.IsOnLayer(ly) and pd.HitTest(V(p)) for pd in pads)
segs = [(t.GetNetname(), t.GetLayer(), t.GetLayerName(), mm(t.GetStart()), mm(t.GetEnd()), pcbnew.ToMM(t.GetWidth())) for t in tr]
node = collections.defaultdict(list)
for i, (n, ly, lyn, a, e, w) in enumerate(segs):
    node[(n, ly, a)].append((i, e)); node[(n, ly, e)].append((i, a))
cov = {}
def isfree(n, ly, p):
    k = (ly, p)
    if k not in cov: cov[k] = covered(p, ly)
    return len(node[(n, ly, p)]) == 2 and not cov[k]
def ang(a, b): return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
def adiff(x, y): d = abs((x - y + 180) % 360 - 180); return d
out = []
for i, (n, ly, lyn, a, e, w) in enumerate(segs):
    L = math.dist(a, e)
    if L > 0.05:
        dev = ang(a, e) % 45; dev = min(dev, 45 - dev)
        if dev > 0.5 and not (covered(a, ly) and covered(e, ly)):
            out.append(('scheef', n, lyn, ((a[0] + e[0]) / 2, (a[1] + e[1]) / 2), '%.1f° naast 45°-raster, %.2f mm' % (dev, L)))
# knooppunten met twee stukken
for (n, ly, p), lst in node.items():
    if len(lst) != 2 or not isfree(n, ly, p): continue
    (i1, q1), (i2, q2) = lst
    v0 = (q1[0] - p[0], q1[1] - p[1]); v1 = (q2[0] - p[0], q2[1] - p[1])
    n0, n1 = math.hypot(*v0), math.hypot(*v1)
    if n0 < 1e-6 or n1 < 1e-6: continue
    inner = math.degrees(math.acos(max(-1, min(1, (v0[0] * v1[0] + v0[1] * v1[1]) / (n0 * n1)))))
    if inner < 89.5: out.append(('scherp', n, segs[i1][2], p, 'hoek %.0f°' % inner))
# korte middenstukken: verspring en bult
for i, (n, ly, lyn, a, e, w) in enumerate(segs):
    L = math.dist(a, e)
    if L > 1.5 or L < 1e-6: continue
    if not (isfree(n, ly, a) and isfree(n, ly, e)): continue
    pa = [q for j, q in node[(n, ly, a)] if j != i][0]; pe = [q for j, q in node[(n, ly, e)] if j != i][0]
    d1 = ang(pa, a); d2 = ang(a, e); d3 = ang(e, pe)
    mid = ((a[0] + e[0]) / 2, (a[1] + e[1]) / 2)
    if adiff(d1, d3) < 1 and adiff(d1, d2) > 1 and L < 0.8:
        off = abs((e[0] - a[0]) * math.sin(math.radians(d1)) - (e[1] - a[1]) * math.cos(math.radians(d1)))
        out.append(('verspring', n, lyn, mid, 'zijwaarts %.2f mm via stuk van %.2f mm' % (off, L)))
    elif adiff(d1, d3) > 179:
        out.append(('bult', n, lyn, mid, 'spoor keert om, middenstuk %.2f mm' % L))
out.sort(key=lambda r: (r[0], r[1]))
for r in out: print('%-9s %-26s %-6s (%.2f, %.2f) %s' % (r[0], r[1], r[2], r[3][0], r[3][1], r[4]))
print(collections.Counter(r[0] for r in out))
if len(sys.argv) > 2: json.dump([dict(soort=r[0], net=r[1], laag=r[2], x=r[3][0], y=r[3][1], wat=r[4]) for r in out], open(sys.argv[2], 'w'), indent=1)
