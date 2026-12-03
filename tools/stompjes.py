"""Spooreinden die nergens netjes op aansluiten (rapport, met 'write' ook herstel).

Een spoor-einde is netjes aangesloten als het in een via-ring, in een pad (zelfde laag) of precies op het einde van
een ander spoor (zelfde net en laag) ligt. Anders:
  - 'vlak'     : het einde hangt alleen in een vulling van het eigen net (KiCad vindt dat goed, maar het is een stompje);
  - 'overlap'  : het einde raakt een ander spoor alleen via overlappend koper (niet op de hartlijn of niet op een einde);
  - 'los'      : nergens aan (ook geen vulling).
Herstel (write):
  - vlak: het stuk tot aan het vorige knooppunt (via/pad/splitsing) weghalen;
  - overlap: het einde langs de eigen richting verlengen/inkorten tot de hartlijn van het andere spoor (als dat
    binnen 0,3 mm ligt); lukt dat niet (evenwijdig), dan een einde op het eindpunt van het andere spoor leggen als
    dat spoor op 0/45/90° blijft.
gebruik: /usr/bin/python3 stompjes.py bord.kicad_pcb [write]
"""
import sys, math, collections, pcbnew
B = pcbnew.LoadBoard(sys.argv[1]); WRITE = len(sys.argv) > 2 and sys.argv[2] == 'write'
mm = lambda p: (pcbnew.ToMM(p.x), pcbnew.ToMM(p.y))
V = lambda q: pcbnew.VECTOR2I(pcbnew.FromMM(q[0]), pcbnew.FromMM(q[1]))
FPS = list(B.GetFootprints())
TR = [t for t in B.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T]
VIAS = [(mm(t.GetPosition()), pcbnew.ToMM(t.GetWidth(pcbnew.F_Cu)) / 2, t.GetNetname()) for t in B.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
PADS = [p for f in FPS for p in f.Pads()]
ZONES = list(B.Zones())
uid = lambda o: o.m_Uuid.AsString()
ends = collections.defaultdict(list)
for t in TR:
    for p in (mm(t.GetStart()), mm(t.GetEnd())): ends[(round(p[0], 3), round(p[1], 3), t.GetLayer(), t.GetNetname())].append(uid(t))
def seg_proj(q, a, e):
    L2 = (e[0] - a[0]) ** 2 + (e[1] - a[1]) ** 2
    if L2 == 0: return 0, math.dist(q, a)
    t = ((q[0] - a[0]) * (e[0] - a[0]) + (q[1] - a[1]) * (e[1] - a[1])) / L2
    tc = max(0, min(1, t)); P = (a[0] + tc * (e[0] - a[0]), a[1] + tc * (e[1] - a[1]))
    return t, math.dist(q, P)
def classify(t, p):
    n, ly = t.GetNetname(), t.GetLayer(); w = pcbnew.ToMM(t.GetWidth())
    if any(nn == n and math.dist(c, p) < r - 1e-3 for c, r, nn in VIAS): return 'ok', None
    if any(pd.GetNetname() == n and pd.IsOnLayer(ly) and pd.HitTest(V(p)) for pd in PADS): return 'ok', None
    if len(ends[(round(p[0], 3), round(p[1], 3), ly, n)]) > 1: return 'ok', None
    # op de hartlijn van een ander spoor (T-aansluiting precies)?
    best = None
    for o in TR:
        if uid(o) == uid(t) or o.GetNetname() != n or o.GetLayer() != ly: continue
        a, e = mm(o.GetStart()), mm(o.GetEnd()); tt, d = seg_proj(p, a, e)
        if d < 0.003 and -1e-3 <= tt <= 1 + 1e-3: return 'ok', None
        if d < w / 2 + pcbnew.ToMM(o.GetWidth()) / 2 and (best is None or d < best[0]): best = (d, o)
    if best: return 'overlap', best[1]
    for z in ZONES:
        if z.GetNetname() == n and not z.GetIsRuleArea() and z.IsOnLayer(ly) and z.HitTestFilledArea(ly, V(p)): return 'vlak', None
    return 'los', None
found = []
for t in TR:
    for which, p in (('a', mm(t.GetStart())), ('e', mm(t.GetEnd()))):
        k, o = classify(t, p)
        if k != 'ok': found.append((k, t, which, p, o))
for k, t, which, p, o in found:
    print('%-8s %-24s %-7s (%.3f, %.3f) lengte %.2f' % (k, t.GetNetname(), t.GetLayerName(), p[0], p[1], pcbnew.ToMM(t.GetLength())))
print(collections.Counter(k for k, *_ in found))
if not WRITE: sys.exit()
gone = set(); fixed = 0
def intersect(a1, a2, b1, b2):
    d1 = (a2[0] - a1[0], a2[1] - a1[1]); d2 = (b2[0] - b1[0], b2[1] - b1[1]); den = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(den) < 1e-9: return None
    s = ((b1[0] - a1[0]) * d2[1] - (b1[1] - a1[1]) * d2[0]) / den
    return (a1[0] + s * d1[0], a1[1] + s * d1[1])
for k, t, which, p, o in found:
    if uid(t) in gone: continue
    other = mm(t.GetEnd()) if which == 'a' else mm(t.GetStart())
    if k == 'overlap':
        X = intersect(other, p, mm(o.GetStart()), mm(o.GetEnd()))
        if X and math.dist(X, p) < 0.3:
            tt, d = seg_proj(X, mm(o.GetStart()), mm(o.GetEnd()))
            if -1e-3 <= tt <= 1 + 1e-3:
                (t.SetStart if which == 'a' else t.SetEnd)(V(X)); fixed += 1; print('hartlijn', t.GetNetname(), '(%.3f,%.3f)' % X); continue
        # (bijna) evenwijdig: een einde precies op het eindpunt van het andere leggen, als dat spoor daarbij op 0/45/90° blijft
        def ang_ok(a, b):
            if math.dist(a, b) < 1e-6: return False
            d = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 45
            return min(d, 45 - d) < 0.05
        oa, oe = mm(o.GetStart()), mm(o.GetEnd())
        q = min((oa, oe), key=lambda c: math.dist(c, p))         # eindpunt van het andere spoor het dichtst bij
        qo = oe if q == oa else oa
        if math.dist(q, p) < 0.3:
            if ang_ok(other, q):                                     # eigen einde naar het eindpunt van het andere spoor
                (t.SetStart if which == 'a' else t.SetEnd)(V(q)); fixed += 1; print('naar eindpunt', t.GetNetname(), '(%.3f,%.3f)' % q)
            elif ang_ok(qo, p):                                      # eindpunt van het andere spoor naar ons einde
                (o.SetStart if q == oa else o.SetEnd)(V(p)); fixed += 1; print('ander naar eindpunt', t.GetNetname(), '(%.3f,%.3f)' % p)
            elif 'RF' not in t.GetNetClassName() and t.GetNetname() != 'ANT':
                # einden die net langs elkaar stoppen: allebei naar het snijpunt van hun lijnen
                X = intersect(other, p, qo, q)
                if X and math.dist(X, p) < 0.3 and math.dist(X, q) < 0.3 and math.dist(X, other) > 0.05 and math.dist(X, qo) > 0.05:
                    (t.SetStart if which == 'a' else t.SetEnd)(V(X)); (o.SetStart if q == oa else o.SetEnd)(V(X)); fixed += 1
                    print('snijpunt', t.GetNetname(), '(%.3f,%.3f)' % X)
    elif k == 'vlak':
        # terug langs de keten; alleen weghalen als die bij een via van hetzelfde net uitkomt die zelf al in de
        # vulling op deze laag staat (dan voegt het stuk niets toe). Eindigt hij op een pad: alleen melden.
        cur, cw, n, ly = t, which, t.GetNetname(), t.GetLayer(); chain = []; ok = False
        while cur is not None:
            chain.append(cur)
            q = mm(cur.GetEnd()) if cw == 'a' else mm(cur.GetStart())
            if any(nn == n and math.dist(c, q) < r for c, r, nn in VIAS):
                ok = any(z.GetNetname() == n and not z.GetIsRuleArea() and z.IsOnLayer(ly) and z.HitTestFilledArea(ly, V(q), pcbnew.FromMM(0.3)) for z in ZONES); break
            if any(pd.GetNetname() == n and pd.IsOnLayer(ly) and pd.HitTest(V(q)) for pd in PADS): break
            nxt = [x for x in TR if uid(x) not in gone and uid(x) not in [uid(c) for c in chain] and x.GetNetname() == n and x.GetLayer() == ly
                   and min(math.dist(mm(x.GetStart()), q), math.dist(mm(x.GetEnd()), q)) < 1e-3]
            if len(nxt) != 1: break
            cur = nxt[0]; cw = 'a' if math.dist(mm(cur.GetStart()), q) < 1e-3 else 'e'
        if ok and n in ('+3V3', 'GND') and ly in (pcbnew.In1_Cu, pcbnew.In2_Cu): ok = False   # op de vlaklagen: koppelstukjes tussen eilandjes, nooit weg
        if ok:
            for c in chain: gone.add(uid(c)); fixed += 1
            print('weg', n, t.GetLayerName(), '%d stuk(ken)' % len(chain))
        else: print('NIET weg (eindigt op pad of splitsing)', n, t.GetLayerName(), '(%.3f,%.3f)' % p)
for t in list(B.GetTracks()):
    if uid(t) in gone: B.Remove(t)
pcbnew.SaveBoard(sys.argv[1], B); print('hersteld', fixed)
