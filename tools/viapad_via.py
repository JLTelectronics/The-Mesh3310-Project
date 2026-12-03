"""Via's uit gesoldeerde pads halen waar dat alleen lukt door een losse vlak-via (GND/+3V3 zonder sporen) op te schuiven.

Voor elke via in een gesoldeerde pad (geplaatste onderdelen, niet de nRF52840-aQFN en niet de middenpads):
dog-bone-plekken binnen 1,2 mm (via 0,35/0,2 of 0,3/0,15), aangesloten met 1 of 2 stukken 0/45/90° vanaf het
padmidden. Een plek mag alleen blokkeren op hoogstens twee losse vlak-via's; die gaan dan maximaal 0,6 mm opzij.
Via's met sporen op een andere laag dan de pad worden overgeslagen. Geen vlak-via's binnen 1,5 mm van RF-koper.
gebruik: python viapad_via.py bord.kicad_pcb positie.csv dry|write
"""
import sys, math, json, collections
sys.path.insert(0, sys.path[0])
from kicadlib import Board, seg_geom, CU, RF
from shapely.geometry import Point, LineString
from shapely.strtree import STRtree
from shapely.ops import unary_union
PCB, POS, MODE = sys.argv[1], sys.argv[2], sys.argv[3]
B = Board(PCB)
key = lambda p: (round(p[0], 3), round(p[1], 3))
placed = set(l.split(',')[0].strip('"') for l in open(POS).read().splitlines()[1:])
padlist = {ly: [p for p in B.pads if ly in p['layers']] for ly in CU}
padtree = {ly: STRtree([p['g'] for p in padlist[ly]]) for ly in CU}
pastes = {}
for p in B.pads:
    if p['paste']: pastes.setdefault(p['ref'], []).append(p['g'])
pastes = {k: unary_union(v) for k, v in pastes.items()}
def soldered(p): return p['ref'] in pastes and p['g'].intersects(pastes[p['ref']]) and p['ref'] in placed
endpts = collections.defaultdict(list)
for sg in B.segs: endpts[(sg['ly'], sg['n'])] += [(sg['id'], sg['a']), (sg['id'], sg['e'])]
rfcu = unary_union([seg_geom(s['a'], s['e'], s['w']) for s in B.segs if B.nclass(s['n']) in RF] +
                   [p['g'] for p in B.pads if p['n'] and B.nclass(p['n']) in RF])
def in_pad(p, ly): return any(padlist[ly][k]['g'].buffer(1e-3).contains(Point(p)) for k in padtree[ly].query(Point(p)))
def in_soldered(q, r):
    ring = Point(q).buffer(r + 0.1, 16)
    return any(soldered(padlist[ly][k]) and padlist[ly][k]['g'].intersects(ring) for ly in ('F.Cu', 'B.Cu') for k in padtree[ly].query(ring))
def angle_ok(d):
    a = math.degrees(math.atan2(d[1], d[0])) % 45
    return min(a, 45 - a) < 0.05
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
    return not any(in_pad((v['x'], v['y']), ly) for ly in ('F.Cu', 'B.Cu'))
def blockers_copper(ly, g, n, own_pad=None):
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
def blockers_hole(q, dr, n):
    hole = Point(q).buffer(dr / 2, 16); out = []
    for k in B.holetree.query(hole.buffer(0.5)):
        hg, hn, tag = B.holes[k]
        if tag not in B.removed and hole.distance(hg) < 0.205: out.append(tag)
    for ly in CU:
        for k in B.trees[ly].query(hole.buffer(0.5)):
            og, on, tag = B.items[ly][k]
            if on != n and tag not in B.removed and hole.distance(og) < 0.205: out.append(tag)
        for og, on in B.added[ly]:
            if on != n and hole.distance(og) < 0.205: out.append(None)
    return out
def via_spot(vid, avoid):
    v = B.vias[vid]; r = v['sz'] / 2
    B.removed.add(('via', vid))
    for d in [i * 0.025 for i in range(1, 25)]:
        for k in range(16):
            a = k * math.pi / 8; q = (round(v['x'] + d * math.cos(a), 4), round(v['y'] + d * math.sin(a), 4))
            ring = Point(q).buffer(r, 16); hole = Point(q).buffer(v['dr'] / 2, 16)
            if any(ring.distance(g) < B.clr(v['n'], nn) + 1e-3 or hole.distance(g) < 0.21 for g, nn in avoid): continue
            if B.check_hole(q[0], q[1], v['dr'], v['n']): continue
            if any(B.check(ly, ring, v['n']) for ly in CU): continue
            if any(in_pad(q, ly) for ly in ('F.Cu', 'B.Cu')) or rfcu.distance(Point(q)) < 1.5: continue
            if not any(zn == v['n'] and zg.buffer(-0.05).contains(Point(q)) for ly in CU for zg, zn, zc, zi, fi in B.zfill[ly]): continue
            B.removed.discard(('via', vid)); return q
    B.removed.discard(('via', vid)); return None

report = []
for v in list(B.vias):
    if ('via', v['id']) in B.removed: continue
    ring = Point(v['x'], v['y']).buffer(v['sz'] / 2)
    hit = None
    for ly in ('F.Cu', 'B.Cu'):
        for k in padtree[ly].query(ring):
            p = padlist[ly][k]
            if soldered(p) and p['kind'] == 'smd' and p['g'].intersects(ring): hit = (p, ly)
    if not hit: continue
    p, ly = hit
    # nRF52840-aQFN (nodig) en middenpads/thermische pads (bedoeld) overslaan
    if p['lib'].startswith('XCVR_NRF52840') or p['w'] * p['h'] > 1.0: continue
    if p['pn'] == '' and not p['lib'].startswith(('C_', 'R_', 'L_')): continue
    n = v['n']; pc = p['c']; vp = (v['x'], v['y'])
    conns = [sg for sg in B.segs if sg['n'] == n and ('seg', sg['id']) not in B.removed and min(math.dist(sg['a'], vp), math.dist(sg['e'], vp)) < v['sz'] / 2]
    if any(sg['ly'] != ly for sg in conns): report.append((p, vp, 'NIET: sporen op een andere laag')); continue
    wd = min(max([sg['w'] for sg in conns] + [0.2]), 0.3, min(p['w'], p['h']))
    B.removed.add(('via', v['id']))
    cands = []
    for sz, dr in ((0.35, 0.2), (0.3, 0.15)):
        for ix in range(-24, 25):
            for iy in range(-24, 25):
                q = (round(pc[0] + ix * 0.05, 4), round(pc[1] + iy * 0.05, 4)); dq = math.dist(q, pc)
                if dq > 1.2 or Point(q).buffer(sz / 2, 16).distance(p['g']) < 0.1: continue
                cands.append((dq + (0.15 if sz < 0.35 else 0), q, sz, dr))
    done = None
    for _, q, sz, dr in sorted(cands):
        if in_soldered(q, sz / 2) or any(in_pad(q, l2) for l2 in ('F.Cu', 'B.Cu')): continue
        ringg = Point(q).buffer(sz / 2, 16)
        bl = set(blockers_hole(q, dr, n))
        for l2 in CU: bl.update(blockers_copper(l2, ringg, n))
        if None in bl or len(bl) > 2: continue
        for pth in sorted(paths(pc, q), key=len):
            gs = [seg_geom(pth[i], pth[i + 1], wd) for i in range(len(pth) - 1)]
            if any(soldered(padlist[ly][k]) and padlist[ly][k] is not p and padlist[ly][k]['g'].intersects(g) for g in gs for k in padtree[ly].query(g)): continue
            b2 = set(bl)
            for g in gs: b2.update(blockers_copper(ly, g, n))
            if None in b2 or len(b2) > 2: continue
            if any(t[0] != 'via' or not loose_plane_via(t[1]) for t in b2): continue
            plan = []; ok = True
            for t in b2:
                s2 = via_spot(t[1], [(g, n) for g in gs] + [(ringg, n)])
                if s2 is None: ok = False; break
                plan.append((t[1], s2))
            if not ok: continue
            done = (q, sz, dr, pth, plan); break
        if done: break
    if not done:
        # waarom: soorten blokkades bij de 40 dichtstbijzijnde plekken
        why = collections.Counter()
        for _, q, sz, dr in sorted(cands)[:40]:
            ringg = Point(q).buffer(sz / 2, 16); bl = set(blockers_hole(q, dr, n))
            for l2 in CU: bl.update(blockers_copper(l2, ringg, n))
            for t in bl:
                if t is None: why['nieuw koper/rand'] += 1
                elif t[0] == 'via': why['via ' + B.vias[t[1]]['n'] + (' (los vlak)' if loose_plane_via(t[1]) else '')] += 1
                elif t[0] == 'pad': why['pad'] += 1
                else: why[t[0]] += 1
        B.removed.discard(('via', v['id'])); report.append((p, vp, 'NIET ' + ', '.join('%s %d' % kv for kv in why.most_common(4)))); continue
    q, sz, dr, pth, plan = done
    B.remove_via(v['id'])
    for vid, s2 in plan:
        vv = B.vias[vid]; B.remove_via(vid); B.new_via(s2[0], s2[1], vv['sz'], vv['dr'], vv['n'])
    B.new_via(q[0], q[1], sz, dr, n)
    for i in range(len(pth) - 1): B.new_seg(pth[i], pth[i + 1], wd, ly, n)
    report.append((p, vp, 'uit de pad naar (%.3f,%.3f) %.2f/%.2f, %d vlak-via verschoven' % (q[0], q[1], sz, dr, len(plan))))
for p, vp, r in report: print('%s.%s (%.3f,%.3f) %s' % (p['ref'], p['pn'], vp[0], vp[1], r))
print('opgelost', sum(1 for *_, r in report if r.startswith('uit')), 'van', len(report))
if MODE == 'write': print('zones', B.save())
