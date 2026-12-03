"""Trapjes en bultjes gladstrijken: een reeks korte stukken (< KORT mm) tussen twee langere stukken wordt vervangen door
hoogstens twee stukken op 0/45/90° tussen dezelfde eindpunten. Alleen als:
  - de tussenpunten precies twee stukken van hetzelfde net hebben en niet in een pad of via liggen;
  - er niets anders op de weg te halen stukken aansluit;
  - de nieuwe stukken de netklasse-afstand en 0,2 mm tot gaten houden, en geen scherpe hoek maken met de buren.
gebruik: python trapjes.py bord.kicad_pcb dry|write [uitsluiten.json]
"""
import sys, math, json, collections
sys.path.insert(0, sys.path[0])
from kicadlib import Board, seg_geom, CU, RF
from shapely.geometry import Point, LineString
from shapely.strtree import STRtree
PCB, MODE = sys.argv[1], sys.argv[2]
EXCL = set(json.load(open(sys.argv[3]))) if len(sys.argv) > 3 else set()
import os
KORT = float(os.environ.get("TRAP_KORT", "0.35"))
B = Board(PCB)
key = lambda p: (round(p[0], 3), round(p[1], 3))
padlist = {ly: [p for p in B.pads if ly in p['layers']] for ly in CU}
padtree = {ly: STRtree([p['g'] for p in padlist[ly]]) for ly in CU}
viapts = set(key((v['x'], v['y'])) for v in B.vias)
node = collections.defaultdict(list)
for sg in B.segs: node[(key(sg['a']), sg['ly'], sg['n'])].append(sg['id']); node[(key(sg['e']), sg['ly'], sg['n'])].append(sg['id'])
def in_pad(p, ly, n): return any(padlist[ly][k]['g'].buffer(1e-3).contains(Point(p)) for k in padtree[ly].query(Point(p)))
def angle_ok(d):
    a = math.degrees(math.atan2(d[1], d[0])) % 45
    return min(a, 45 - a) < 0.3
def inner(p, a, b):
    v0 = (a[0] - p[0], a[1] - p[1]); v1 = (b[0] - p[0], b[1] - p[1]); n0, n1 = math.hypot(*v0), math.hypot(*v1)
    if n0 < 1e-6 or n1 < 1e-6: return 180
    return math.degrees(math.acos(max(-1, min(1, (v0[0] * v1[0] + v0[1] * v1[1]) / (n0 * n1)))))
def other(sg, p): return sg['e'] if key(sg['a']) == key(p) else sg['a']
def free_vertex(p, ly, n, w):
    ids = node[(key(p), ly, n)]
    return len(ids) == 2 and key(p) not in viapts and not in_pad(p, ly, n) and all(abs(B.segs[i]['w'] - w) < 1e-6 for i in ids)
def hole_ok(g, n):
    for k in B.holetree.query(g.buffer(0.3)):
        hg, hn, tag = B.holes[k]
        if hn != n and g.distance(hg) < 0.205: return False   # 0,2 mm + marge (afronding)
    return True
def paths(a, b):
    out = []; d = (b[0] - a[0], b[1] - a[1])
    if angle_ok(d): out.append([a, b])
    k = min(abs(d[0]), abs(d[1])); sx = math.copysign(1, d[0]) if d[0] else 0; sy = math.copysign(1, d[1]) if d[1] else 0
    for c in ((a[0] + sx * k, a[1] + sy * k), (b[0] - sx * k, b[1] - sy * k)):
        if math.dist(c, a) > 0.05 and math.dist(c, b) > 0.05: out.append([a, c, b])
    return out

endpts = collections.defaultdict(list)
for sg in B.segs: endpts[(sg['ly'], sg['n'])] += [(sg['id'], sg['a']), (sg['id'], sg['e'])]
used = set(); report = []
for sg in B.segs:
    if sg['id'] in used or B.nclass(sg['n']) in RF: continue
    if math.dist(sg['a'], sg['e']) >= KORT: continue
    ly, n, w = sg['ly'], sg['n'], sg['w']
    # uitbreiden zolang de stukken kort zijn
    run = [sg['id']]; pts = [sg['a'], sg['e']]
    for side in (0, 1):
        while True:
            p = pts[-1] if side == 0 else pts[0]
            if not free_vertex(p, ly, n, w): break
            nx = [i for i in node[(key(p), ly, n)] if i not in run][0]
            if math.dist(B.segs[nx]['a'], B.segs[nx]['e']) >= KORT: break
            q = other(B.segs[nx], p)
            if side == 0: pts.append(q); run.append(nx)
            else: pts.insert(0, q); run.insert(0, nx)
    if len(run) < 2: continue
    A, Z = pts[0], pts[-1]
    if not (free_vertex(A, ly, n, w) and free_vertex(Z, ly, n, w)): continue   # alleen midden in een spoor
    prevA = [other(B.segs[i], A) for i in node[(key(A), ly, n)] if i not in run]
    nextZ = [other(B.segs[i], Z) for i in node[(key(Z), ly, n)] if i not in run]
    kname = 'trap:%s:%s@%.3f,%.3f' % (n, ly, A[0], A[1])
    if kname in EXCL or any(i in used for i in run): continue
    # niets anders mag op de weg te halen stukken aansluiten
    line = LineString(pts); ends = (key(A), key(Z))
    if any(sid not in run and key(p) not in ends and line.distance(Point(p)) < w / 2 + 1e-3 for sid, p in endpts[(ly, n)]): continue
    if any(v['n'] == n and line.distance(Point(v['x'], v['y'])) < v['sz'] / 2 + w / 2 for v in B.vias): continue
    for i in run: B.removed.add(('seg', i))
    best = None
    for path in sorted(paths(A, Z), key=len):
        if len(path) - 1 >= len(run): continue     # alleen als het echt minder stukken worden (anders heen en weer)
        if any(inner(A, pp, path[1]) < 89.5 for pp in prevA) or any(inner(Z, path[-2], nn) < 89.5 for nn in nextZ): continue
        if len(path) == 3 and inner(path[1], path[0], path[2]) < 89.5: continue
        gs = [seg_geom(path[i], path[i + 1], w) for i in range(len(path) - 1)]
        if any(B.check(ly, g, n) for g in gs) or not all(hole_ok(g, n) for g in gs): continue
        best = path; break
    if not best:
        for i in run: B.removed.discard(('seg', i))
        continue
    for i in run: B.remove_seg(i); used.add(i)
    for i in range(len(best) - 1): B.new_seg(best[i], best[i + 1], w, ly, n)
    report.append((kname, '%d korte stukken -> %d' % (len(run), len(best) - 1)))
for k, r in report: print(k, r)
print('trapjes', len(report))
if MODE == 'write': print('zones', B.save())
