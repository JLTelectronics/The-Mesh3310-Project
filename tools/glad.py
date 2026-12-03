"""Verspringingen en schuine stukken uit rare_stapjes.py gladstrijken.

Per vondst: de keten rond het stuk (alleen knooppunten met precies twee stukken, niet in pad/via) wordt aan beide
kanten 1 tot 3 stukken uitgebreid; dat stuk tussen P en Q wordt vervangen door 1 of 2 stukken op 0/45/90° als dat
minder stukken geeft, er niets anders op aansluit, de hoeken met de buren minstens 90° zijn en de netklasse-afstand
en 0,205 mm tot gaten blijven. RF-netten blijven onaangeroerd.
gebruik: python glad.py bord.kicad_pcb vondsten.json dry|write
"""
import sys, math, json, collections
sys.path.insert(0, sys.path[0])
from kicadlib import Board, seg_geom, CU, RF
from shapely.geometry import Point, LineString
from shapely.strtree import STRtree
PCB, VONDST, MODE = sys.argv[1], sys.argv[2], sys.argv[3]
B = Board(PCB)
key = lambda p: (round(p[0], 3), round(p[1], 3))
padlist = {ly: [p for p in B.pads if ly in p['layers']] for ly in CU}
padtree = {ly: STRtree([p['g'] for p in padlist[ly]]) for ly in CU}
viapts = set(key((v['x'], v['y'])) for v in B.vias)
node = collections.defaultdict(list)
for sg in B.segs: node[(key(sg['a']), sg['ly'], sg['n'])].append(sg['id']); node[(key(sg['e']), sg['ly'], sg['n'])].append(sg['id'])
endpts = collections.defaultdict(list)
for sg in B.segs: endpts[(sg['ly'], sg['n'])] += [(sg['id'], sg['a']), (sg['id'], sg['e'])]
def in_pad(p, ly): return any(padlist[ly][k]['g'].buffer(1e-3).contains(Point(p)) for k in padtree[ly].query(Point(p)))
def free_vertex(p, ly, n): return len(node[(key(p), ly, n)]) == 2 and key(p) not in viapts and not in_pad(p, ly)
def other(sg, p): return sg['e'] if key(sg['a']) == key(p) else sg['a']
def angle_ok(d):
    a = math.degrees(math.atan2(d[1], d[0])) % 45
    return min(a, 45 - a) < 0.05
def inner(p, a, b):
    v0 = (a[0] - p[0], a[1] - p[1]); v1 = (b[0] - p[0], b[1] - p[1]); n0, n1 = math.hypot(*v0), math.hypot(*v1)
    if n0 < 1e-6 or n1 < 1e-6: return 180
    return math.degrees(math.acos(max(-1, min(1, (v0[0] * v1[0] + v0[1] * v1[1]) / (n0 * n1)))))
def hole_ok(g, n):
    for k in B.holetree.query(g.buffer(0.3)):
        hg, hn, tag = B.holes[k]
        if hn != n and tag not in B.removed and g.distance(hg) < 0.205: return False
    return True
def paths(a, b):
    out = []; d = (b[0] - a[0], b[1] - a[1])
    if angle_ok(d): out.append([a, b])
    k = min(abs(d[0]), abs(d[1])); sx = math.copysign(1, d[0]) if d[0] else 0; sy = math.copysign(1, d[1]) if d[1] else 0
    for c in ((a[0] + sx * k, a[1] + sy * k), (b[0] - sx * k, b[1] - sy * k)):
        if math.dist(c, a) > 0.05 and math.dist(c, b) > 0.05: out.append([a, c, b])
    return out
def seg_at(n, ly, x, y):
    best = None
    for sg in B.segs:
        if sg['n'] != n or sg['ly'] != ly or ('seg', sg['id']) in B.removed: continue
        d = LineString([sg['a'], sg['e']]).distance(Point(x, y))
        if d < 0.01 and (best is None or d < best[0]): best = (d, sg)
    return best[1] if best else None

import os
# GLAD_SMAL=0.127: als het op de eigen breedte niet past, een signaalspoor (geen voeding/DEC/RF) zo smal maken
SMAL = float(os.environ['GLAD_SMAL']) if os.environ.get('GLAD_SMAL') else None
VOEDING = ('GND', 'VSYS', 'VBUS', 'VBAT', '+3V3', 'DEC', 'VDD', 'VCC', 'SIM_VCC', 'POWER/VBAT')
def smal_ok(n, w): return w > SMAL + 1e-6 and not any(k in n for k in VOEDING) and B.nclass(n) not in RF
vondsten = json.load(open(VONDST)); report = []; used = set()
def fix_scheef(v):
    """scheef stuk a-e: een knikpunt (vrij, met één buurstuk) langs dat buurstuk schuiven tot a-e op 0/45/90° ligt"""
    n, ly = v['net'], v['laag']; sg = seg_at(n, ly, v['x'], v['y'])
    if sg is None or sg['id'] in used: return None
    w = sg['w']
    for mov, fix in ((sg['e'], sg['a']), (sg['a'], sg['e'])):
        if not free_vertex(mov, ly, n): continue
        nb = [B.segs[k] for k in node[(key(mov), ly, n)] if k != sg['id']][0]
        if nb['id'] in used: continue
        far = other(nb, mov); dx, dy = mov[0] - far[0], mov[1] - far[1]; L = math.hypot(dx, dy)
        if L < 1e-6: continue
        ux, uy = dx / L, dy / L
        for t in [i * 0.005 for i in range(-120, 121)]:
            q = (round(mov[0] + ux * t, 4), round(mov[1] + uy * t, 4))
            if math.dist(q, far) < 0.05 or math.dist(q, fix) < 0.05 or ((q[0] - far[0]) * ux + (q[1] - far[1]) * uy) < 0: continue
            if not angle_ok((q[0] - fix[0], q[1] - fix[1])): continue
            prevF = [other(B.segs[k], fix) for k in node[(key(fix), ly, n)] if k != sg['id']]
            if inner(q, fix, far) < 89.5 or any(inner(fix, pp, q) < 89.5 for pp in prevF): continue
            B.removed.add(('seg', sg['id'])); B.removed.add(('seg', nb['id']))
            g1 = seg_geom(fix, q, w); g2 = seg_geom(far, q, nb['w'])
            ok = not B.check(ly, g1, n) and not B.check(ly, g2, n) and hole_ok(g1, n) and hole_ok(g2, n)
            B.removed.discard(('seg', sg['id'])); B.removed.discard(('seg', nb['id']))
            if ok: return (sg, nb, fix, q, far, abs(t))
    return None
for v in vondsten:
    if v['soort'] == 'scheef' and B.nclass(v['net']) not in RF:
        r = fix_scheef(v)
        if r:
            sg, nb, fix, q, far, t = r
            B.remove_seg(sg['id']); B.remove_seg(nb['id']); used.update([sg['id'], nb['id']])
            B.new_seg(fix, q, sg['w'], sg['ly'], sg['n']); B.new_seg(q, far, nb['w'], nb['ly'], nb['n'])
            report.append((v, 'knikpunt %.3f mm verschoven' % t)); continue
    if v['soort'] not in ('verspring', 'scheef'): continue
    n, ly = v['net'], v['laag']
    if B.nclass(n) in RF: report.append((v, 'RF, niet aangeraakt')); continue
    sg = seg_at(n, ly, v['x'], v['y'])
    if sg is None or sg['id'] in used: continue
    w = sg['w']
    # keten opbouwen: punten links en rechts
    left = [sg['a']]; right = [sg['e']]; lids = []; rids = []
    for pts, ids in ((left, lids), (right, rids)):
        cur = pts[0]; prev = sg['id']
        for _ in range(3):
            if not free_vertex(cur, ly, n): break
            nx = [i for i in node[(key(cur), ly, n)] if i != prev][0]
            if abs(B.segs[nx]['w'] - w) > 1e-6 or nx in used: break
            q = other(B.segs[nx], cur); pts.append(q); ids.append(nx); prev = nx; cur = q
    best = None
    for i in range(len(left)):
        for j in range(len(right)):
            P, Q = left[i], right[j]
            run = [sg['id']] + lids[:i] + rids[:j]
            chain_pts = list(reversed(left[:i + 1])) + right[:j + 1]
            # buren buiten het stuk
            prevP = [other(B.segs[k], P) for k in node[(key(P), ly, n)] if k not in run]
            nextQ = [other(B.segs[k], Q) for k in node[(key(Q), ly, n)] if k not in run]
            line = LineString(chain_pts); ends = (key(P), key(Q))
            if any(sid not in run and key(p) not in ends and line.distance(Point(p)) < w / 2 + 1e-3 for sid, p in endpts[(ly, n)]): continue
            if any(vv['n'] == n and key((vv['x'], vv['y'])) not in ends and line.distance(Point(vv['x'], vv['y'])) < vv['sz'] / 2 + w / 2 for vv in B.vias): continue
            for idd in run: B.removed.add(('seg', idd))
            for path in sorted(paths(P, Q), key=len):
                if len(path) - 1 >= len(run): continue
                if any(inner(P, pp, path[1]) < 89.5 for pp in prevP) or any(inner(Q, path[-2], nn) < 89.5 for nn in nextQ): continue
                if len(path) == 3 and inner(path[1], path[0], path[2]) < 89.5: continue
                if LineString(path).hausdorff_distance(line) > 0.8: continue
                wn = None
                for wt in [w] + ([SMAL] if SMAL and smal_ok(n, w) else []):
                    gs = [seg_geom(path[k], path[k + 1], wt) for k in range(len(path) - 1)]
                    if any(B.check(ly, g, n) for g in gs) or not all(hole_ok(g, n) for g in gs): continue
                    wn = wt; break
                if wn is None: continue
                cand = (len(run) - (len(path) - 1) - (0.5 if wn != w else 0), run, path, wn)
                if best is None or cand[0] > best[0]: best = cand
                break
            for idd in run: B.removed.discard(('seg', idd))
    if not best: report.append((v, 'NIET (geen ruimte)')); continue
    _, run, path, wn = best
    for idd in run: B.remove_seg(idd); used.add(idd)
    for k in range(len(path) - 1): B.new_seg(path[k], path[k + 1], wn, ly, n)
    report.append((v, '%d stukken -> %d%s' % (len(run), len(path) - 1, '' if wn == w else ', breedte %.3f -> %.3f' % (w, wn))))
for v, r in report: print('%-9s %-24s %-6s (%.2f, %.2f) %s' % (v['soort'], v['net'], v['laag'], v['x'], v['y'], r))
print('glad', sum(1 for _, r in report if '->' in r), 'van', len(report))
if MODE == 'write': print('zones', B.save())
