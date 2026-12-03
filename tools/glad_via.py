"""Verspringingen gladstrijken door een losse vlak-via (GND/+3V3 zonder sporen) een stukje op te schuiven.

Per vondst uit rare_stapjes.py (geen RF): zoals glad.py een stuk keten vervangen door 1 of 2 stukken 0/45/90°.
Faalt dat alleen op losse vlak-via's, dan worden die (max. 2) binnen 0,6 mm verplaatst naar een plek waar ze alle
afstanden houden (koper 0,127+, gat 0,2 mm, niet in een pad). Via's binnen 1,5 mm van RF-koper blijven staan.
gebruik: python glad_via.py bord.kicad_pcb vondsten.json dry|write
"""
import sys, math, json, collections
sys.path.insert(0, sys.path[0])
from kicadlib import Board, seg_geom, CU, RF
from shapely.geometry import Point, LineString
from shapely.strtree import STRtree
from shapely.ops import unary_union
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
rfcu = unary_union([seg_geom(s['a'], s['e'], s['w']) for s in B.segs if B.nclass(s['n']) in RF] +
                   [p['g'] for p in B.pads if p['n'] and B.nclass(p['n']) in RF])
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
def paths(a, b):
    out = []; d = (b[0] - a[0], b[1] - a[1])
    if angle_ok(d): out.append([a, b])
    k = min(abs(d[0]), abs(d[1])); sx = math.copysign(1, d[0]) if d[0] else 0; sy = math.copysign(1, d[1]) if d[1] else 0
    for c in ((a[0] + sx * k, a[1] + sy * k), (b[0] - sx * k, b[1] - sy * k)):
        if math.dist(c, a) > 0.05 and math.dist(c, b) > 0.05: out.append([a, c, b])
    return out
def loose_plane_via(vid):
    v = B.vias[vid]
    if v['n'] not in ('GND', '+3V3') or ('via', vid) in B.removed: return False
    if rfcu.distance(Point(v['x'], v['y'])) < 1.5: return False
    for ly in CU:
        if any(math.dist(p, (v['x'], v['y'])) < v['sz'] / 2 + 1e-3 for _, p in endpts[(ly, v['n'])]): return False
    if any(in_pad((v['x'], v['y']), ly) for ly in ('F.Cu', 'B.Cu')): return False
    return True
def blockers(ly, g, n):
    """alle dingen die te dicht bij g liggen: lijst van tags (None = iets dat niet weg kan)"""
    out = []
    for k in B.trees[ly].query(g.buffer(0.6)):
        og, on, tag = B.items[ly][k]
        if on == n or tag in B.removed: continue
        if g.distance(og) < max(B.clr(n, on), 0.1 if tag[0] == 'pad' else 0) - 1e-4: out.append(tag)
    for og, on in B.added[ly]:
        if on != n and g.distance(og) < B.clr(n, on) - 1e-4: out.append(None)
    for k in B.holetree.query(g.buffer(0.3)):
        hg, hn, tag = B.holes[k]
        if hn != n and tag not in B.removed and g.distance(hg) < 0.205: out.append(tag)
    if g.distance(B.edge) < 0.3: out.append(None)
    return out
def via_spot(vid, avoid):
    v = B.vias[vid]; r = v['sz'] / 2
    B.removed.add(('via', vid))
    for d in [i * 0.025 for i in range(1, 25)]:
        for k in range(16):
            a = k * math.pi / 8; q = (round(v['x'] + d * math.cos(a), 4), round(v['y'] + d * math.sin(a), 4))
            ring = Point(q).buffer(r, 16)
            if any(ring.distance(g) < B.clr(v['n'], nn) + 1e-3 for g, nn in avoid): continue
            if B.check_hole(q[0], q[1], v['dr'], v['n']): continue
            if any(B.check(ly, ring, v['n']) for ly in CU): continue
            if any(in_pad(q, ly) for ly in ('F.Cu', 'B.Cu')): continue
            if rfcu.distance(Point(q)) < 1.5: continue
            # bij een GND-via: moet in de eigen vulling blijven liggen (anders hangt hij nergens aan)
            if not any(zn == v['n'] and zg.buffer(-0.05).contains(Point(q)) for ly in CU for zg, zn, zc, zi, fi in B.zfill[ly]): continue
            B.removed.discard(('via', vid)); return q
    B.removed.discard(('via', vid)); return None
def seg_at(n, ly, x, y):
    best = None
    for sg in B.segs:
        if sg['n'] != n or sg['ly'] != ly or ('seg', sg['id']) in B.removed: continue
        d = LineString([sg['a'], sg['e']]).distance(Point(x, y))
        if d < 0.01 and (best is None or d < best[0]): best = (d, sg)
    return best[1] if best else None

vondsten = json.load(open(VONDST)); report = []; used = set(); moved = set()
for v in vondsten:
    if v['soort'] != 'verspring': continue
    n, ly = v['net'], v['laag']
    if B.nclass(n) in RF: continue
    sg = seg_at(n, ly, v['x'], v['y'])
    if sg is None or sg['id'] in used: continue
    w = sg['w']
    left = [sg['a']]; right = [sg['e']]; lids = []; rids = []
    for pts, ids in ((left, lids), (right, rids)):
        cur = pts[0]; prev = sg['id']
        for _ in range(3):
            if not free_vertex(cur, ly, n): break
            nx = [i for i in node[(key(cur), ly, n)] if i != prev][0]
            if abs(B.segs[nx]['w'] - w) > 1e-6 or nx in used: break
            q = other(B.segs[nx], cur); pts.append(q); ids.append(nx); prev = nx; cur = q
    done = None
    for i in range(len(left)):
        for j in range(len(right)):
            if done: break
            P, Q = left[i], right[j]
            run = [sg['id']] + lids[:i] + rids[:j]
            chain_pts = list(reversed(left[:i + 1])) + right[:j + 1]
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
                gs = [seg_geom(path[k], path[k + 1], w) for k in range(len(path) - 1)]
                bl = set()
                for g in gs: bl.update(blockers(ly, g, n))
                if not bl: continue                         # dan had glad.py het al gedaan
                if None in bl or any(t[0] != 'via' or not loose_plane_via(t[1]) for t in bl) or len(bl) > 2: continue
                plan = []; ok = True
                for t in bl:
                    q = via_spot(t[1], [(g, n) for g in gs])
                    if q is None: ok = False; break
                    plan.append((t[1], q))
                if not ok: continue
                done = (run, path, plan); break
            for idd in run: B.removed.discard(('seg', idd))
    if not done: continue
    run, path, plan = done
    for vid, q in plan:
        vv = B.vias[vid]; B.remove_via(vid); B.new_via(q[0], q[1], vv['sz'], vv['dr'], vv['n']); moved.add(vid)
        viapts.discard(key((vv['x'], vv['y'])))
    for idd in run: B.remove_seg(idd); used.add(idd)
    for k in range(len(path) - 1): B.new_seg(path[k], path[k + 1], w, ly, n)
    report.append((v, '%d stukken -> %d, via %s' % (len(run), len(path) - 1, ', '.join('%s %.2f mm' % (B.vias[vid]['n'], math.dist((B.vias[vid]['x'], B.vias[vid]['y']), q)) for vid, q in plan))))
for v, r in report: print('%-24s %-6s (%.2f, %.2f) %s' % (v['net'], v['laag'], v['x'], v['y'], r))
print('glad met via verschuiven', len(report))
if MODE == 'write': print('zones', B.save())
