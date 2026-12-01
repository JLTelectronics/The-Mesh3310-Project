"""Stap 1: via's uit gesoldeerde pads naar een dog-bone ernaast."""
import sys, math, json
sys.path.insert(0, sys.path[0])
from kicadlib import Board, seg_geom, CU
from shapely.geometry import Point
PCB, POS, MODE = sys.argv[1], sys.argv[2], sys.argv[3]
EXCL = set(json.load(open(sys.argv[4]))) if len(sys.argv) > 4 else set()
B = Board(PCB)
placed = set(l.split(',')[0] for l in open(POS).read().splitlines()[1:])
padlist = {ly: [p for p in B.pads if ly in p['layers']] for ly in CU}
from shapely.strtree import STRtree
padtree = {ly: STRtree([p['g'] for p in padlist[ly]]) for ly in CU}
from shapely.ops import unary_union
pastes = {}
for p in B.pads:
    if p['paste']: pastes.setdefault(p['ref'], []).append(p['g'])
pastes = {k: unary_union(v) for k, v in pastes.items()}
def soldered(p): return p['ref'] in pastes and p['g'].intersects(pastes[p['ref']])
newvias = []
DIRS = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]
def unit(d): l = math.hypot(*d); return (d[0] / l, d[1] / l)

def pad_for_via(v):
    ring = Point(v['x'], v['y']).buffer(v['sz'] / 2)
    best = None
    for ly in ('F.Cu', 'B.Cu'):
        for k in padtree[ly].query(ring):
            p = padlist[ly][k]
            if not soldered(p) or p['kind'] != 'smd' or p['ref'] not in placed: continue
            if not p['g'].intersects(ring): continue
            if p['lib'].startswith('XCVR_NRF52840'): return None
            if p['w'] * p['h'] > 1.0 and p['n'] == 'GND' and any(k_ in p['lib'] for k_ in ('QFN', 'SON', 'EP')): return None
            best = (p, ly)
    return best

report = []
segs_at = {}
for sg in B.segs:
    for k in ('a', 'e'): segs_at.setdefault((round(sg[k][0], 3), round(sg[k][1], 3)), []).append(sg)
for v in B.vias:
    pf = pad_for_via(v)
    if not pf: continue
    p, ly = pf
    key = 'via:%s.%s@%.3f,%.3f' % (p['ref'], p['pn'], v['x'], v['y'])
    if key in EXCL: report.append((key, 'uitgesloten')); continue
    pc = p['c']; out = (pc[0] - p['fc'][0], pc[1] - p['fc'][1])
    if math.hypot(*out) < 1e-3: out = (v['x'] - pc[0], v['y'] - pc[1])
    if math.hypot(*out) < 1e-3: out = (1, 0)
    ang = math.atan2(out[1], out[0])
    order = sorted(DIRS, key=lambda d: abs(((math.atan2(d[1], d[0]) - ang + math.pi) % (2 * math.pi)) - math.pi))
    conns = []
    for sg in B.segs:
        if sg['n'] != v['n'] or ('seg', sg['id']) in B.removed: continue
        for k_ in ('a', 'e'):
            if math.dist(sg[k_], (v['x'], v['y'])) < v['sz'] / 2: conns.append((sg, sg[k_])); break
    zconn = set(ly2 for ly2 in CU for zg, zn, zc, zi, fi in B.zfill[ly2] if zn == v['n'] and zg.distance(Point(v['x'], v['y'])) < v['sz'] / 2)
    wd = min(max([sg['w'] for sg, _ in conns if sg['ly'] == ly] + [0.2]), 0.3, min(p['w'], p['h']))
    r = v['sz'] / 2
    B.removed.add(('via', v['id']))
    done = None; why = 'geen positie'
    for d in order:
        u = unit(d); t0 = None
        for i in range(120):
            t = i * 0.025; q = (pc[0] + u[0] * t, pc[1] + u[1] * t)
            if Point(q).buffer(r, 16).distance(p['g']) >= 0.1: t0 = t; break
        if t0 is None: continue
        for extra in [i * 0.05 for i in range(25)]:
            q = (round(pc[0] + u[0] * (t0 + extra), 4), round(pc[1] + u[1] * (t0 + extra), 4))
            ringg = Point(q).buffer(r, 16)
            bad = B.check_hole(q[0], q[1], v['dr'], v['n'])
            reuse = None
            for nv in newvias:
                dd = math.dist(nv[:2], q)
                if nv[2] == v['n'] and dd < 0.05: reuse = nv; q = nv[:2]; break
                if dd - nv[3] / 2 - v['dr'] / 2 < 0.2: bad = bad or 'gat-gat nieuw'
            if reuse: bad = None
            if not bad:
                for ly2 in CU:
                    for k in padtree[ly2].query(ringg.buffer(0.1)):
                        pp = padlist[ly2][k]
                        if soldered(pp) and ringg.distance(pp['g']) < 0.1: bad = 'raakt pad %s' % pp['ref']; break
                    if bad: break
            newg = []
            if not bad:
                newg = [(ly2, ringg) for ly2 in CU] + [(ly, seg_geom(pc, q, wd))]
                newg += [(sg['ly'], seg_geom(ep, q, sg['w'])) for sg, ep in conns if sg['ly'] != ly]
                for ly2, g in newg:
                    bad = B.check(ly2, g, v['n'])
                    if bad: break
            if not bad:
                for ly2 in zconn:
                    if not any(zn == v['n'] and zg.buffer(-0.05).contains(Point(q)) for zg, zn, zc, zi, fi in B.zfill[ly2]):
                        bad = 'geen %s-vulling op %s' % (v['n'], ly2); break
            if bad: why = bad; continue
            done = (q, newg); break
        if done: break
    if not done:
        B.removed.discard(('via', v['id'])); report.append((key, 'NIET: ' + why)); continue
    q, newg = done
    report.append((key, '-> (%.3f,%.3f)' % q))
    B.repl.append((v['span'][0], v['span'][1], ''))
    if not any(nv[2] == v['n'] and math.dist(nv[:2], q) < 0.05 for nv in newvias):
        B.new_via(q[0], q[1], v['sz'], v['dr'], v['n']); newvias.append((q[0], q[1], v['n'], v['dr']))
    B.new_seg(pc, q, wd, ly, v['n'])
    for sg, ep in conns:
        if sg['ly'] != ly: B.new_seg(ep, q, sg['w'], sg['ly'], v['n'])
for k, r_ in report: print(k, r_)
print('verplaatst', sum(1 for k, r_ in report if r_.startswith('->')), 'niet', sum(1 for k, r_ in report if r_.startswith('NIET')))
if MODE == 'write': print('zones', B.save())
