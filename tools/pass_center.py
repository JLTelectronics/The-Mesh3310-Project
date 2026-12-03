"""Stap 3: spooreinden die naast het padmidden eindigen naar het midden leggen (0/45/90°)."""
import sys, math, json, collections
sys.path.insert(0, sys.path[0])
from kicadlib import Board, seg_geom, CU, RF
from shapely.geometry import Point
from shapely.strtree import STRtree
PCB, MODE = sys.argv[1], sys.argv[2]
EXCL = set(json.load(open(sys.argv[3]))) if len(sys.argv) > 3 else set()
B = Board(PCB)
key = lambda p: (round(p[0], 3), round(p[1], 3))
padlist = {ly: [p for p in B.pads if ly in p['layers']] for ly in CU}
padtree = {ly: STRtree([p['g'] for p in padlist[ly]]) for ly in CU}
viapts = set(key((v['x'], v['y'])) for v in B.vias)
ends = collections.defaultdict(list)
for sg in B.segs:
    ends[(key(sg['a']), sg['ly'])].append((sg['id'], 'a')); ends[(key(sg['e']), sg['ly'])].append((sg['id'], 'e'))
def unit(d): l = math.hypot(*d); return (d[0] / l, d[1] / l)
def angle_ok(d):
    a = math.degrees(math.atan2(d[1], d[0])) % 45
    return min(a, 45 - a) < 0.3
def inner_angle(p, a, b):
    v0 = (a[0] - p[0], a[1] - p[1]); v1 = (b[0] - p[0], b[1] - p[1])
    n0, n1 = math.hypot(*v0), math.hypot(*v1)
    if n0 < 1e-6 or n1 < 1e-6: return 180
    return math.degrees(math.acos(max(-1, min(1, (v0[0] * v1[0] + v0[1] * v1[1]) / (n0 * n1)))))
report = []; done_seg = set(); seg_paths = {}
for sg in B.segs:
    if B.nclass(sg['n']) in RF: continue
    for endk, othk in (('a', 'e'), ('e', 'a')):
        if sg['id'] in done_seg: break
        E = sg[endk]; A = sg[othk]; ly = sg['ly']
        cp = [padlist[ly][k] for k in padtree[ly].query(Point(E).buffer(sg['w'] / 2 + 0.02))]
        cp = [p for p in cp if p['n'] == sg['n'] and p['g'].buffer(sg['w'] / 2 + 0.02).contains(Point(E))]   # ook einden die net op/naast de padrand stoppen
        if not cp: continue
        p = min(cp, key=lambda p: p['g'].area); pc = p['c']
        if math.dist(E, pc) < 0.02 or p['g'].buffer(-1e-3).contains(Point(A)): continue
        if key(E) in viapts: continue
        if len(ends[(key(E), ly)]) > 1: continue          # knik, geen spooreinde
        kname = 'ctr:%s.%s:%s@%.3f,%.3f' % (p['ref'], p['pn'], ly, E[0], E[1])
        if kname in EXCL: continue
        # pads met een groot oppervlak (contacten, connectoren, EP): alleen als het eind duidelijk scheef zit
        if p['g'].area > 2.0: continue
        others = [x for x in ends[(key(A), ly)] if x[0] != sg['id']]
        prevpts = [B.segs[oid]['e'] if ok == 'a' else B.segs[oid]['a'] for oid, ok in others]
        cands = []
        d = (E[0] - A[0], E[1] - A[1])
        if angle_ok((pc[0] - A[0], pc[1] - A[1])): cands.append([A, pc])
        if angle_ok(d):
            u = unit(d); L = math.hypot(*d)
            t = 0.005
            while t < L + 2.0:
                Bp = (A[0] + u[0] * t, A[1] + u[1] * t)
                if math.dist(Bp, pc) > 1e-3 and angle_ok((pc[0] - Bp[0], pc[1] - Bp[1])) and inner_angle(Bp, A, pc) >= 89.5:
                    cands.append([A, Bp, pc]); break
                t += 0.005
        dx, dy = pc[0] - A[0], pc[1] - A[1]; k = min(abs(dx), abs(dy))
        sx = math.copysign(1, dx) if dx else 0; sy = math.copysign(1, dy) if dy else 0
        for Bp in ((A[0] + sx * k, A[1] + sy * k), (pc[0] - sx * k, pc[1] - sy * k)):
            if math.dist(Bp, A) > 0.05 and math.dist(Bp, pc) > 0.05 and inner_angle(Bp, A, pc) >= 89.5: cands.append([A, Bp, pc])
        chosen = None; why = 'geen route'
        B.removed.add(('seg', sg['id']))
        for path in cands:
            if any(inner_angle(A, pp, path[1]) < 89.5 for pp in prevpts): why = 'scherpe hoek'; continue
            if not all(angle_ok((path[i + 1][0] - path[i][0], path[i + 1][1] - path[i][1])) for i in range(len(path) - 1)): continue
            # de laatste stap moet de pad binnenkomen, niet eerst over een andere pad lopen
            bad = None
            for i in range(len(path) - 1):
                bad = B.check(ly, seg_geom(path[i], path[i + 1], sg['w']), sg['n']) or B.check_hole_seg(seg_geom(path[i], path[i + 1], sg['w']), sg['n'])
                if bad: break
            if bad: why = bad; continue
            chosen = path; break
        if not chosen:
            B.removed.discard(('seg', sg['id'])); report.append((kname, 'NIET: ' + why)); continue
        done_seg.add(sg['id']); report.append((kname, ' -> '.join('(%.3f,%.3f)' % q for q in chosen)))
        B.remove_seg(sg['id'])
        for i in range(len(chosen) - 1): B.new_seg(chosen[i], chosen[i + 1], sg['w'], ly, sg['n'])
ok = [r for r in report if not r[1].startswith('NIET')]
for k, r in report: print(k, r)
print('gecentreerd', len(ok), 'niet', len(report) - len(ok))
if MODE == 'write': print('zones', B.save())
