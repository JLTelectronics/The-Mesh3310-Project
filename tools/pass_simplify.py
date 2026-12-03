"""Stap 2: ketens van spoorstukken vereenvoudigen tot zo min mogelijk 0/45/90°-stukken."""
import sys, math, json, collections
sys.path.insert(0, sys.path[0])
from kicadlib import Board, seg_geom, CU, RF
from shapely.geometry import Point, LineString
from shapely.strtree import STRtree
PCB, MODE = sys.argv[1], sys.argv[2]
EXCL = set(json.load(open(sys.argv[3]))) if len(sys.argv) > 3 else set()
MAXDEV = 0.6
B = Board(PCB)
key = lambda p: (round(p[0], 3), round(p[1], 3))
padlist = {ly: [p for p in B.pads if ly in p['layers']] for ly in CU}
padtree = {ly: STRtree([p['g'] for p in padlist[ly]]) for ly in CU}
viapts = {}
for v in B.vias: viapts[key((v['x'], v['y']))] = v
arcpts = set()
for a in B.arcs: arcpts.add((key(a['pts'][0]), a['ly'])); arcpts.add((key(a['pts'][2]), a['ly']))
node = collections.defaultdict(list)
for sg in B.segs:
    node[(key(sg['a']), sg['ly'], sg['n'])].append(sg['id']); node[(key(sg['e']), sg['ly'], sg['n'])].append(sg['id'])
def in_pad(p, ly, n):
    return any(padlist[ly][k]['n'] == n and padlist[ly][k]['g'].buffer(1e-3).contains(Point(p)) for k in padtree[ly].query(Point(p)))
def is_inner(p, ly, n, w):
    ids = node[(key(p), ly, n)]
    if len(ids) != 2: return False
    if key(p) in viapts or (key(p), ly) in arcpts or in_pad(p, ly, n): return False
    return all(abs(B.segs[i]['w'] - w) < 1e-6 for i in ids)
def angle_ok(d):
    a = math.degrees(math.atan2(d[1], d[0])) % 45
    return min(a, 45 - a) < 0.3
def inner_angle(p, a, b):
    v0 = (a[0] - p[0], a[1] - p[1]); v1 = (b[0] - p[0], b[1] - p[1])
    n0, n1 = math.hypot(*v0), math.hypot(*v1)
    if n0 < 1e-6 or n1 < 1e-6: return 180
    return math.degrees(math.acos(max(-1, min(1, (v0[0] * v1[0] + v0[1] * v1[1]) / (n0 * n1)))))

# ketens bouwen
seen = set(); chains = []
for sg in B.segs:
    if sg['id'] in seen or B.nclass(sg['n']) in RF: continue
    # loop naar het begin
    cur = sg; start = sg['a']; prev_end = sg['e']
    path_ids = [sg['id']]; pts = [sg['a'], sg['e']]
    # uitbreiden aan beide kanten
    for direction in (0, 1):
        while True:
            end = pts[-1] if direction == 0 else pts[0]
            if not is_inner(end, sg['ly'], sg['n'], sg['w']): break
            ids = [i for i in node[(key(end), sg['ly'], sg['n'])] if i not in path_ids]
            if not ids: break
            nx = B.segs[ids[0]]
            other = nx['e'] if key(nx['a']) == key(end) else nx['a']
            if direction == 0: pts.append(other); path_ids.append(nx['id'])
            else: pts.insert(0, other); path_ids.insert(0, nx['id'])
    for i in path_ids: seen.add(i)
    if len(path_ids) >= 2: chains.append(dict(ids=path_ids, pts=pts, ly=sg['ly'], n=sg['n'], w=sg['w']))

def ext_dirs(p, ly, n, exclude):
    """richtingen van andere segmenten die in p eindigen (buiten de keten)"""
    out = []
    for i in node[(key(p), ly, n)]:
        if i in exclude: continue
        s2 = B.segs[i]; out.append(s2['e'] if key(s2['a']) == key(p) else s2['a'])
    return out

report = []; changed = 0
endpts_by = collections.defaultdict(list)
for sg in B.segs:
    endpts_by[(sg['ly'], sg['n'])].append((sg['id'], sg['a'])); endpts_by[(sg['ly'], sg['n'])].append((sg['id'], sg['e']))
def has_attachment(ch):
    line = LineString(ch['pts']); ids = set(ch['ids'])
    ends = (key(ch['pts'][0]), key(ch['pts'][-1]))
    for sid, p in endpts_by[(ch['ly'], ch['n'])]:
        if sid in ids or key(p) in ends: continue
        if line.distance(Point(p)) < ch['w'] / 2 + 1e-3: return True
    for v in B.vias:
        q = (v['x'], v['y'])
        if v['n'] != ch['n'] or key(q) in ends: continue
        # via die het (blijvende) begin- of eindpunt al raakt: blijft verbonden
        if min(math.dist(q, ch['pts'][0]), math.dist(q, ch['pts'][-1])) < v['sz'] / 2 + 1e-3: continue
        if line.distance(Point(q)) < v['sz'] / 2 + ch['w'] / 2: return True
    return False

def touched(ch):
    """indices i van de stukken pts[i]-pts[i+1] waar iets anders van hetzelfde net op aansluit"""
    ids = set(ch['ids']); P = ch['pts']; out = set()
    segl = [LineString([P[i], P[i + 1]]) for i in range(len(P) - 1)]
    pts = [(p, ch['w'] / 2 + 1e-3) for sid, p in endpts_by[(ch['ly'], ch['n'])] if sid not in ids]
    pts += [((v['x'], v['y']), v['sz'] / 2 + ch['w'] / 2) for v in B.vias if v['n'] == ch['n']]
    for q, r in pts:
        if key(q) in (key(P[0]), key(P[-1])): continue
        for i, L in enumerate(segl):
            if L.distance(Point(q)) < r:
                # raakt alleen een hoekpunt dat toch blijft staan (begin/eind)? dan niet vastzetten
                if (i == 0 and math.dist(q, P[0]) < r) or (i == len(segl) - 1 and math.dist(q, P[-1]) < r): continue
                out.add(i)
    return out
def split_chains(chs):
    res = []
    for ch in chs:
        if not has_attachment(ch): res.append(ch); continue
        t = touched(ch); P = ch['pts']; run = []
        for i in range(len(P) - 1):
            if i in t:
                if len(run) >= 2: res.append(dict(ch, ids=[ch['ids'][j] for j in run], pts=P[run[0]:run[-1] + 2]))
                run = []
            else: run.append(i)
        if len(run) >= 2: res.append(dict(ch, ids=[ch['ids'][j] for j in run], pts=P[run[0]:run[-1] + 2]))
    return res
chains = split_chains(chains)
for ch in chains:
    P = ch['pts']; ly, n, w = ch['ly'], ch['n'], ch['w']
    old_line = LineString(P)
    if has_attachment(ch): continue
    kname = 'simp:%s:%s@%.3f,%.3f' % (n, ly, P[0][0], P[0][1])
    if kname in EXCL: continue
    for i in ch['ids']: B.removed.add(('seg', i))
    start_ext = ext_dirs(P[0], ly, n, set(ch['ids'])); end_ext = ext_dirs(P[-1], ly, n, set(ch['ids']))
    res = [P[0]]; i = 0; ok_all = True
    while i < len(P) - 1:
        found = None
        for j in range(len(P) - 1, i, -1):
            A, Z = res[-1], P[j]
            cands = []
            d = (Z[0] - A[0], Z[1] - A[1])
            if angle_ok(d): cands.append([Z])
            dx, dy = d; k = min(abs(dx), abs(dy))
            sx = math.copysign(1, dx) if dx else 0; sy = math.copysign(1, dy) if dy else 0
            for C in ((A[0] + sx * k, A[1] + sy * k), (Z[0] - sx * k, Z[1] - sy * k)):
                if math.dist(C, A) > 0.05 and math.dist(C, Z) > 0.05: cands.append([C, Z])
            for c in cands:
                path = [A] + c
                if not all(angle_ok((path[q + 1][0] - path[q][0], path[q + 1][1] - path[q][1])) for q in range(len(path) - 1)): continue
                prevs = [res[-2]] if len(res) >= 2 else start_ext
                if any(inner_angle(A, pp, path[1]) < 89.5 for pp in prevs): continue
                nexts = [P[j + 1]] if j < len(P) - 1 else end_ext
                if any(inner_angle(Z, path[-2], nn) < 89.5 for nn in nexts): continue
                if len(path) == 3 and inner_angle(path[1], path[0], path[2]) < 89.5: continue
                if any(LineString([pt, pt]).distance(old_line) > MAXDEV for pt in path) or LineString(path).hausdorff_distance(LineString(P[i:j + 1])) > MAXDEV: continue
                bad = None
                for q in range(len(path) - 1):
                    bad = B.check(ly, seg_geom(path[q], path[q + 1], w), n) or B.check_hole_seg(seg_geom(path[q], path[q + 1], w), n)
                    if bad: break
                if bad: continue
                found = (c, j); break
            if found: break
        if not found:
            res.append(P[i + 1]); i += 1
        else:
            res += found[0]; i = found[1]
    # opschonen: collineaire punten weg
    clean = [res[0]]
    for q in range(1, len(res) - 1):
        a, b, c = clean[-1], res[q], res[q + 1]
        cr = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        if abs(cr) < 1e-6 and math.dist(a, b) > 1e-6: continue
        clean.append(b)
    clean.append(res[-1])
    short_old = sum(1 for q in range(len(P) - 1) if math.dist(P[q], P[q + 1]) < 0.3)
    short_new = sum(1 for q in range(len(clean) - 1) if math.dist(clean[q], clean[q + 1]) < 0.3)
    if len(clean) >= len(P) and short_new >= short_old:
        for i in ch['ids']: B.removed.discard(('seg', i))
        continue
    changed += 1
    report.append((kname, '%d -> %d stukken, korte %d -> %d' % (len(P) - 1, len(clean) - 1, short_old, short_new)))
    for i in ch['ids']: B.remove_seg(i)
    for q in range(len(clean) - 1): B.new_seg(clean[q], clean[q + 1], w, ly, n)
for k, r in report: print(k, r)
print('ketens', len(chains), 'vereenvoudigd', changed)
if MODE == 'write': print('zones', B.save())
