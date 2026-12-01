import sys, re, math
sys.path.insert(0, sys.path[0])
from kicadlib import Board, seg_geom, CU
from shapely.geometry import Point
B = Board(sys.argv[1]); WRITE = len(sys.argv) > 2 and sys.argv[2] == 'write'
C = (140.53, 50.62)            # midden J10 (pad 1)
R_IN, R_OUT, R_DOT = 1.2, 2.65, 1.0
P1, P2 = 'Net-(J10-Pin_1)', 'Net-(J10-Pin_2)'
problems = []

def find_seg(n, a, e, tol=0.02):
    for sg in B.segs:
        if sg['n'] != n: continue
        if (math.dist(sg['a'], a) < tol and math.dist(sg['e'], e) < tol) or (math.dist(sg['a'], e) < tol and math.dist(sg['e'], a) < tol): return sg
    raise SystemExit('segment niet gevonden %s %s %s' % (n, a, e))
def find_via(x, y, tol=0.02):
    for v in B.vias:
        if math.dist((v['x'], v['y']), (x, y)) < tol: return v
    raise SystemExit('via niet gevonden %s %s' % (x, y))

# 1. oude luidsprekerroutes + via's weg
for sg in B.segs:
    if sg['n'] in (P1, P2): B.remove_seg(sg['id'])
for xy in ((145.50, 49.50), (144.80, 49.20)): B.remove_via(find_via(*xy)['id'])

# 2. bundel Shutdown_Mono / I2S_LRCK / I2S_BCLK onder J10 verleggen
SH, LR, BC = '/Shutdown_Mono', '/I2S_LRCK', '/I2S_BCLK'
sh = [find_seg(SH, (149.86, 47.88), (144.94, 52.79)), find_seg(SH, (144.94, 52.79), (141.22, 52.79)),
      find_seg(SH, (141.22, 52.79), (139.29, 54.72)), find_seg(SH, (139.29, 54.72), (132.11, 54.72))]
lr = [find_seg(LR, (146.00, 52.44), (145.28, 53.16)), find_seg(LR, (141.59, 53.16), (145.28, 53.16)),
      find_seg(LR, (139.50, 55.26), (141.59, 53.16)), find_seg(LR, (136.07, 55.26), (139.50, 55.26))]
bc = [find_seg(BC, (140.6312, 54.7135), (147.0488, 54.7135)), find_seg(BC, (139.7542, 55.5905), (140.6312, 54.7135)),
      find_seg(BC, (136.2134, 55.5905), (139.7542, 55.5905))]
for sg in sh + lr + bc: B.remove_seg(sg['id'])
def pt(sg, which): return sg[which]
# exacte eindpunten
sh_start = sh[0]['a'] if math.dist(sh[0]['a'], (149.86, 47.88)) < 0.02 else sh[0]['e']
sh_end = sh[3]['e'] if math.dist(sh[3]['e'], (132.11, 54.72)) < 0.02 else sh[3]['a']
lr_start = lr[0]['a'] if math.dist(lr[0]['a'], (146.00, 52.44)) < 0.02 else lr[0]['e']
lr_end = lr[3]['a'] if math.dist(lr[3]['a'], (136.07, 55.26)) < 0.02 else lr[3]['e']
bc_start = (147.0488, 54.7135); bc_end = (136.2134, 55.5905)
def diag_y(p, y):  # punt op 45°-lijn (-1,+1) door p op hoogte y
    return (p[0] - (y - p[1]), y)
ysh, ylr = 53.56, 53.90
k_sh, k_lr, k_bc = 195.26, 195.73, 196.20
sh_path = [sh_start, diag_y(sh_start, ysh), (k_sh - ysh, ysh), (k_sh - sh_end[1], sh_end[1]), sh_end]
lr_path = [lr_start, diag_y(lr_start, ylr), (k_lr - ylr, ylr), (k_lr - lr_end[1], lr_end[1]), lr_end]
bc_path = [bc_start, (k_bc - bc_start[1], bc_start[1]), (k_bc - bc_end[1], bc_end[1]), bc_end]
paths = [(SH, sh_path, 0.2, 'B.Cu'), (LR, lr_path, 0.2, 'B.Cu'), (BC, bc_path, 0.2, 'B.Cu')]

# 3. nieuwe luidsprekerroutes (F.Cu) + via's
u59 = [p for p in B.pads if p['ref'] == 'U5' and p['pn'] == '9'][0]['c']
u510 = [p for p in B.pads if p['ref'] == 'U5' and p['pn'] == '10'][0]['c']
via1 = C
via2 = (C[0] + (R_IN + R_OUT) / 2, C[1])
p1_path = [u59, (C[0] + (u59[1] - C[1]) * -1 + 0, u59[1]), via1]
p1_path[1] = (C[0] + (C[1] - u59[1]), u59[1])         # 45° naar beneden-links eindigt in C
p2_path = [u510, (via2[0] + (via2[1] - u510[1]), u510[1]), via2]
paths += [(P1, p1_path, 0.2, 'F.Cu'), (P2, p2_path, 0.2, 'F.Cu')]
newvias = [(via1, P1), (via2, P2)]

# 4. GND-stitching-via's die in de weg zitten weg (alleen zonder sporen)
ring_geom = Point(C).buffer(R_OUT, 64).difference(Point(C).buffer(R_IN, 64))
dot_geom = Point(C).buffer(R_DOT, 64)
newgeom = [('B.Cu', ring_geom, P2), ('B.Cu', dot_geom, P1)]
for n, path, w, ly in paths:
    for i in range(len(path) - 1): newgeom.append((ly, seg_geom(path[i], path[i + 1], w), n))
for (x, y), n in newvias:
    for ly in CU: newgeom.append((ly, Point(x, y).buffer(0.225, 16), n))
endpts = set()
for sg in B.segs: endpts.add((round(sg['a'][0], 2), round(sg['a'][1], 2))); endpts.add((round(sg['e'][0], 2), round(sg['e'][1], 2)))
for v in B.vias:
    if v['n'] != 'GND' or ('via', v['id']) in B.removed: continue
    if (round(v['x'], 2), round(v['y'], 2)) in endpts: continue
    vg = Point(v['x'], v['y']).buffer(v['sz'] / 2)
    if any(vg.distance(g) < B.clr("GND", n) + 0.001 for ly, g, n in newgeom) or any(Point(v["x"], v["y"]).buffer(v["dr"]/2).distance(Point(p)) < 0.2 + 0.125 for p, _ in newvias):
        B.remove_via(v['id']); print('GND-via weg', v['x'], v['y'])

# 5. controleren
J10 = [i for i, p in enumerate(B.pads) if p['ref'] == 'J10']
for ly, g, n in newgeom:
    r = B.check(ly, g, n, ignore=tuple(('pad', i) for i in J10))
    if r: problems.append((n, ly, r))
for (x, y), n in newvias:
    r = B.check_hole(x, y, 0.25, n)
    if r: problems.append((n, 'gat', r))
for n, path, w, ly in paths: print(n, ly, ' -> '.join('(%.3f,%.3f)' % p for p in path))
print('problemen:', problems if problems else 'geen')
if not WRITE or problems: sys.exit()

# 6. wegschrijven
for n, path, w, ly in paths:
    for i in range(len(path) - 1): B.new_seg(path[i], path[i + 1], w, ly, n)
for (x, y), n in newvias: B.new_via(x, y, 0.45, 0.25, n)
B.add_copper('B.Cu', ring_geom, P2); B.add_copper('B.Cu', dot_geom, P1)
# footprint J10 aanpassen
fp = B.fps['J10']; t = B.s[fp['span'][0]:fp['span'][1]]
t2 = t.replace('(at 0.04 0.04 90)\n\t\t\t(size 1.5 1.5)', '(at 0.04 0.04 90)\n\t\t\t(size %g %g)' % (2 * R_DOT, 2 * R_DOT))
t2 = t2.replace('(at 1.21 0.04 180)', '(at %g 0.04 180)' % (0.04 + (R_IN + R_OUT) / 2))
t2 = t2.replace('(layers "B.Cu" "B.Mask" "B.Paste")', '(layers "B.Cu" "B.Mask")')
t2 = t2.replace('(primitives)', '(primitives\n\t\t\t\t(gr_circle\n\t\t\t\t\t(center %g 0)\n\t\t\t\t\t(end 0 0)\n\t\t\t\t\t(width %g)\n\t\t\t\t\t(fill no)\n\t\t\t\t)\n\t\t\t)' % (-(R_IN + R_OUT) / 2, R_OUT - R_IN))
assert t2.count('(size 2 2)') == 1 and t2.count('gr_circle') == 1 and 'B.Paste' not in t2, 'footprint-tekst onverwacht'
B.replace_text(fp['span'][0], fp['span'][1], t2)
print('zones bijgesneden:', B.save())
