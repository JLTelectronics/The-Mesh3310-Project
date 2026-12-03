"""Eén breedte per spoorstuk: ketens (tussen pads, via's en splitsingen) met verschillende breedtes gelijk maken.

Per keten: eerst de grootste breedte uit de keten over de hele lengte (begrensd door de kleinste maat van een pad waar
de keten in eindigt), met netklasse-afstand en 0,205 mm tot gaten. Lukt dat niet en is het geen voedingsnet, dan de
breedte die het meeste van de lengte al heeft. Voedingsnetten worden nooit smaller. Stukken uit UITSLUIT (json met
[laag, net, [[x,y],[x,y]]] of ['via', ...]) blijven onaangeroerd, en daarmee hun hele keten.
gebruik: python breedte_gelijk.py bord.kicad_pcb dry|write [uitsluiten.json]
"""
import sys, math, json, collections
sys.path.insert(0, sys.path[0])
from kicadlib import Board, seg_geom, CU, RF
from shapely.geometry import Point
from shapely.strtree import STRtree
PCB, MODE = sys.argv[1], sys.argv[2]
B = Board(PCB)
key = lambda p: (round(p[0], 3), round(p[1], 3))
excl = set()
if len(sys.argv) > 3:
    for u in json.load(open(sys.argv[3])):
        if u[0] != 'via': excl.add((u[0], u[1], frozenset(key(tuple(p)) for p in u[2])))
VOEDING = ('GND', 'VSYS', 'VBUS', 'VBAT', '+3V3', 'VDD', 'DEC', 'SIM_VCC', 'VREG', 'U14-L', 'DCC_SW')
padlist = {ly: [p for p in B.pads if ly in p['layers']] for ly in CU}
padtree = {ly: STRtree([p['g'] for p in padlist[ly]]) for ly in CU}
viapts = set(key((v['x'], v['y'])) for v in B.vias)
node = collections.defaultdict(list)
for sg in B.segs: node[(key(sg['a']), sg['ly'], sg['n'])].append(sg['id']); node[(key(sg['e']), sg['ly'], sg['n'])].append(sg['id'])
def pads_at(p, ly): return [padlist[ly][k] for k in padtree[ly].query(Point(p)) if padlist[ly][k]['g'].buffer(1e-3).contains(Point(p))]
def free(p, ly, n): return len(node[(key(p), ly, n)]) == 2 and key(p) not in viapts and not pads_at(p, ly)
def other(sg, p): return sg['e'] if key(sg['a']) == key(p) else sg['a']
seen = set(); report = []; skipped = collections.Counter()
for sg in B.segs:
    if sg['id'] in seen: continue
    ly, n = sg['ly'], sg['n']
    ids = [sg['id']]; ends = []
    for start in (sg['a'], sg['e']):
        cur, prev = start, sg['id']
        while free(cur, ly, n):
            nx = [i for i in node[(key(cur), ly, n)] if i != prev][0]
            if nx in ids: break
            ids.append(nx); prev = nx; cur = other(B.segs[nx], cur)
        ends.append(cur)
    seen.update(ids)
    ws = collections.defaultdict(float)
    for i in ids: ws[round(B.segs[i]['w'], 4)] += math.dist(B.segs[i]['a'], B.segs[i]['e'])
    if len(ws) < 2: continue
    if B.nclass(n) in RF or n == 'ANT': skipped['RF'] += 1; continue
    if any((B.segs[i]['ly'], n, frozenset((key(B.segs[i]['a']), key(B.segs[i]['e'])))) in excl for i in ids): skipped['gebruiker'] += 1; continue
    cap = 9.9
    for E in ends:
        for p in pads_at(E, ly): cap = min(cap, p['w'], p['h'])
    voeding = any(k in n for k in VOEDING)
    kandidaten = [max(ws)]
    if not voeding: kandidaten.append(max(ws, key=ws.get))
    done = None
    for wt in kandidaten:
        if wt > cap + 1e-6: continue
        if voeding and wt < max(ws) - 1e-6: continue
        for i in ids: B.removed.add(('seg', i))
        ok = all(not B.check(ly, seg_geom(B.segs[i]['a'], B.segs[i]['e'], wt), n) and not B.check_hole_seg(seg_geom(B.segs[i]['a'], B.segs[i]['e'], wt), n) for i in ids)
        for i in ids: B.removed.discard(('seg', i))
        if ok: done = wt; break
    if done is None: skipped['geen ruimte'] += 1; report.append((n, ly, dict(ws), None)); continue
    for i in ids:
        s = B.segs[i]
        if abs(s['w'] - done) > 1e-6: B.remove_seg(i); B.new_seg(s['a'], s['e'], done, ly, n)
    report.append((n, ly, dict(ws), done))
for n, ly, ws, d in report:
    print('%-24s %-6s %s -> %s' % (n, ly, ', '.join('%.3f:%.2fmm' % (w, l) for w, l in sorted(ws.items())), 'NIET' if d is None else '%.3f' % d))
print('gelijk gemaakt', sum(1 for r in report if r[3] is not None), 'overgeslagen', dict(skipped))
if MODE == 'write': print('zones', B.save())
