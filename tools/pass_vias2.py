"""Stap 1b: via's die pass_vias.py niet uit de pad kreeg (te weinig ruimte).

Per via in een gesoldeerde pad, in volgorde:
  A. aansluiten op een bestaande via van hetzelfde net binnen 1,5 mm (kort 0/45/90°-spoor vanaf het padmidden);
  B. dog-bone met een kleinere via (0,35/0,2 mm);
  C. alleen voor vlaknetten (GND, +3V3, VSYS): via weg als de pad al in de vulling van hetzelfde net ligt.
     Of de pad dan nog verbonden is, beslist de DRC met --schematic-parity (open verbindingen).
Sporen op de andere laag die op de via eindigen worden opnieuw naar de nieuwe via gelegd (A/B); C alleen zonder zulke sporen.

gebruik: pass_vias2.py bord.kicad_pcb positie.csv dry|write [uitsluiten.json]
"""
import sys, math, json, collections
sys.path.insert(0, sys.path[0])
from kicadlib import Board, seg_geom, CU
from shapely.geometry import Point
from shapely.strtree import STRtree
from shapely.ops import unary_union
PCB, POS, MODE = sys.argv[1], sys.argv[2], sys.argv[3]
EXCL = set(json.load(open(sys.argv[4]))) if len(sys.argv) > 4 else set()
VLAK = {'GND', '+3V3', 'VSYS'}
B = Board(PCB)
placed = set(l.split(',')[0] for l in open(POS).read().splitlines()[1:])
padlist = {ly: [p for p in B.pads if ly in p['layers']] for ly in CU}
padtree = {ly: STRtree([p['g'] for p in padlist[ly]]) for ly in CU}
pastes = {}
for p in B.pads:
    if p['paste']: pastes.setdefault(p['ref'], []).append(p['g'])
pastes = {k: unary_union(v) for k, v in pastes.items()}
def soldered(p): return p['ref'] in pastes and p['g'].intersects(pastes[p['ref']])
def unit(d): l = math.hypot(*d); return (d[0] / l, d[1] / l)
def angle_ok(d):
    a = math.degrees(math.atan2(d[1], d[0])) % 45
    return min(a, 45 - a) < 0.3

def pad_for_via(v):
    ring = Point(v['x'], v['y']).buffer(v['sz'] / 2)
    for ly in ('F.Cu', 'B.Cu'):
        for k in padtree[ly].query(ring):
            p = padlist[ly][k]
            if not soldered(p) or p['kind'] != 'smd' or p['ref'] not in placed: continue
            if not p['g'].intersects(ring): continue
            if p['lib'].startswith('XCVR_NRF52840'): return None
            if p['w'] * p['h'] > 1.0 and p['n'] == 'GND' and any(k_ in p['lib'] for k_ in ('QFN', 'SON', 'EP')): return None
            return p, ly
    return None

def via_in_soldered_pad(x, y, sz):
    ring = Point(x, y).buffer(sz / 2 + 0.1, 16)
    for ly in ('F.Cu', 'B.Cu'):
        for k in padtree[ly].query(ring):
            pp = padlist[ly][k]
            if soldered(pp) and pp['g'].intersects(ring): return True
    return False

def paths(a, b):
    out = []
    d = (b[0] - a[0], b[1] - a[1])
    if angle_ok(d): out.append([a, b])
    dx, dy = d; k = min(abs(dx), abs(dy))
    sx = math.copysign(1, dx) if dx else 0; sy = math.copysign(1, dy) if dy else 0
    for c in ((a[0] + sx * k, a[1] + sy * k), (b[0] - sx * k, b[1] - sy * k)):
        if math.dist(c, a) > 0.05 and math.dist(c, b) > 0.05: out.append([a, c, b])
    return out

def path_ok(path, ly, n, w, p):
    # alleen de eerste stap mag binnen de eigen pad liggen; geen andere gesoldeerde pads raken
    for i in range(len(path) - 1):
        g = seg_geom(path[i], path[i + 1], w)
        if B.check(ly, g, n): return False
        for k in padtree[ly].query(g):
            pp = padlist[ly][k]
            if (p is not None and pp is p) or not soldered(pp): continue
            if pp['g'].intersects(g): return False
    return True

report = []; newvias = []
for v in list(B.vias):
    pf = pad_for_via(v)
    if not pf: continue
    p, ly = pf
    key = 'via:%s.%s@%.3f,%.3f' % (p['ref'], p['pn'], v['x'], v['y'])
    noC = key in EXCL   # uitgesloten: alleen niet weghalen (C), verplaatsen mag wel
    n = v['n']; pc = p['c']; vp = (v['x'], v['y'])
    conns = []
    for sg in B.segs:
        if sg['n'] != n or ('seg', sg['id']) in B.removed: continue
        for k_ in ('a', 'e'):
            if math.dist(sg[k_], vp) < v['sz'] / 2: conns.append((sg, sg[k_])); break
    other = [(sg, ep) for sg, ep in conns if sg['ly'] != ly]
    for sg, _ in other: B.removed.add(('seg', sg['id']))
    def other_paths(q):
        """sporen op de andere laag: het oude spoor inkorten tot het laatste knikpunt en naar q leggen"""
        res = []
        for sg, ep in other:
            far = sg['e'] if ep is sg['a'] else sg['a']
            found = None
            for pth in paths(far, q):
                if path_ok(pth, sg['ly'], n, sg['w'], None): found = pth; break
            if not found: return None
            res.append((sg, found))
        return res
    wd = min(max([sg['w'] for sg, _ in conns] + [0.2]), 0.3, min(p['w'], p['h']))
    B.removed.add(('via', v['id']))
    done = None
    # A. bestaande via van hetzelfde net
    cands = sorted((math.dist(pc, (o['x'], o['y'])), o) for o in B.vias
                   if o['id'] != v['id'] and o['n'] == n and ('via', o['id']) not in B.removed
                   and math.dist(pc, (o['x'], o['y'])) < 1.5 and not via_in_soldered_pad(o['x'], o['y'], o['sz']))
    cands += sorted((math.dist(pc, nv[:2]), dict(x=nv[0], y=nv[1], sz=nv[3])) for nv in newvias
                    if nv[2] == n and math.dist(pc, nv[:2]) < 1.5)
    for _, o in sorted(cands, key=lambda t: t[0]):
        for path in paths(pc, (o['x'], o['y'])):
            if path_ok(path, ly, n, wd, p):
                op = other_paths((o['x'], o['y']))
                if op is not None: done = ('A', path, None, op); break
        if done: break
    # B. kleinere dog-bone-via
    if not done:
        sz, dr = 0.35, 0.2; r = sz / 2
        out = (v['x'] - pc[0], v['y'] - pc[1])
        ang = math.atan2(out[1], out[0]) if math.hypot(*out) > 1e-3 else 0
        dirs = [(math.cos(ang + i * math.pi / 4), math.sin(ang + i * math.pi / 4)) for i in (0, 1, -1, 2, -2, 3, -3, 4)]
        dirs = [(round(math.cos(round(math.atan2(d[1], d[0]) / (math.pi / 4)) * math.pi / 4), 6),
                 round(math.sin(round(math.atan2(d[1], d[0]) / (math.pi / 4)) * math.pi / 4), 6)) for d in dirs]
        for u in dict.fromkeys(dirs):
            t0 = None
            for i in range(120):
                q = (pc[0] + u[0] * i * 0.025, pc[1] + u[1] * i * 0.025)
                if Point(q).buffer(r, 16).distance(p['g']) >= 0.1: t0 = i * 0.025; break
            if t0 is None: continue
            for extra in [i * 0.05 for i in range(20)]:
                q = (round(pc[0] + u[0] * (t0 + extra), 4), round(pc[1] + u[1] * (t0 + extra), 4))
                if B.check_hole(q[0], q[1], dr, n): continue
                if any(math.dist(nv[:2], q) - nv[4] / 2 - dr / 2 < 0.2 for nv in newvias): continue
                if via_in_soldered_pad(q[0], q[1], sz): continue
                ringg = Point(q).buffer(r, 16)
                if any(B.check(l2, ringg, n) for l2 in CU): continue
                if not path_ok([pc, q], ly, n, wd, p): continue
                op = other_paths(q)
                if op is None: continue
                done = ('B', [pc, q], (sz, dr), op); break
            if done: break
    # B2. ruimer zoeken: rooster binnen 1,5 mm, via 0,35/0,2 of 0,3/0,15, aansluiten met hoogstens 2 stukken 0/45/90°
    if not done:
        cands = []
        for sz, dr in ((0.35, 0.2), (0.3, 0.15)):
            r = sz / 2
            for ix in range(-30, 31):
                for iy in range(-30, 31):
                    q = (round(pc[0] + ix * 0.05, 4), round(pc[1] + iy * 0.05, 4))
                    dq = math.dist(q, pc)
                    if dq > 1.5 or Point(q).buffer(r, 16).distance(p['g']) < 0.1: continue
                    cands.append((dq + (0.2 if sz < 0.35 else 0), q, sz, dr))
        why = collections.Counter()
        for _, q, sz, dr in sorted(cands):
            r = sz / 2
            if B.check_hole(q[0], q[1], dr, n): why['gat'] += 1; continue
            if any(math.dist(nv[:2], q) - nv[4] / 2 - dr / 2 < 0.2 for nv in newvias): why['nieuwe via'] += 1; continue
            if via_in_soldered_pad(q[0], q[1], sz): why['in andere pad'] += 1; continue
            ringg = Point(q).buffer(r, 16)
            bad = next((B.check(l2, ringg, n) for l2 in CU if B.check(l2, ringg, n)), None)
            if bad: why['ring ' + bad.split(' ')[0]] += 1; continue
            pth = next((pp for pp in sorted(paths(pc, q), key=len) if path_ok(pp, ly, n, wd, p)), None)
            if pth is None: why['geen spoor'] += 1; continue
            op = other_paths(q)
            if op is None: why['andere laag'] += 1; continue
            done = ('B', pth, (sz, dr), op); break
    # C. weg als de pad al in de eigen vulling ligt
    if not done and n in VLAK and not other and not noC:
        if any(zn == n and zg.intersects(p['g']) for zg, zn, zc, zi, fi in B.zfill[ly]):
            done = ('C', None, None, [])
    if not done:
        B.removed.discard(('via', v['id']))
        for sg, _ in other: B.removed.discard(('seg', sg['id']))
        report.append((key, 'NIET ' + (str(dict(why)) if 'why' in dir() else ''))); continue
    kind, path, vs, op = done
    for sg, pth in op:
        B.remove_seg(sg['id'])
        for i in range(len(pth) - 1): B.new_seg(pth[i], pth[i + 1], sg['w'], sg['ly'], n)
    B.repl.append((v['span'][0], v['span'][1], ''))
    if kind == 'B':
        B.new_via(path[-1][0], path[-1][1], vs[0], vs[1], n); newvias.append((path[-1][0], path[-1][1], n, vs[0], vs[1]))
    if path:
        for i in range(len(path) - 1): B.new_seg(path[i], path[i + 1], wd, ly, n)
    report.append((key, kind + (' ' + ' -> '.join('(%.3f,%.3f)' % q for q in path) if path else ' via weg (vulling)')))
for k, r_ in report: print(k, r_)
print('opgelost', sum(1 for k, r_ in report if not r_.startswith(('NIET', 'uitgesl'))), 'niet', sum(1 for k, r_ in report if r_.startswith('NIET')))
if MODE == 'write': print('zones', B.save())
