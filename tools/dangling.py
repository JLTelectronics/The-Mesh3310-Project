"""Losse spooreinden (DRC track_dangling) netjes maken.

Twee soorten:
  - het einde schiet net langs het einde van een ander spoor van hetzelfde net (de verbinding loopt via overlappend
    koper): beide sporen worden verlengd/ingekort tot het snijpunt van hun lijnen;
  - een echt dood eind (niets in de buurt): het stuk gaat weg, en daarna de stukken die daardoor los komen.

gebruik: /usr/bin/python3 dangling.py bord.kicad_pcb drc.json
"""
import sys, json, re, math, pcbnew
B = pcbnew.LoadBoard(sys.argv[1]); d = json.load(open(sys.argv[2]))
mm = lambda p: (pcbnew.ToMM(p.x), pcbnew.ToMM(p.y))
V = lambda q: pcbnew.VECTOR2I(pcbnew.FromMM(q[0]), pcbnew.FromMM(q[1]))
todo = []
for x in d['violations']:
    if x['type'] != 'track_dangling': continue
    m = re.match(r'Track \[(.*)\] on (\S+), length ([\d.e+-]+) mm', x['items'][0]['description'])
    todo.append((m.group(1), m.group(2), float(m.group(3))))
gone = set()   # pas aan het eind echt weghalen (Remove tijdens de lus maakt objecten ongeldig)
def tracks(): return [t for t in B.GetTracks() if t.m_Uuid.AsString() not in gone]
same = lambda a, b: a.m_Uuid.AsString() == b.m_Uuid.AsString()   # SWIG geeft per aanroep een nieuw Python-object

def connected_at(t, p):
    """is punt p van spoor t verbonden met iets anders van hetzelfde net (spoor-einde, via, pad)?"""
    n, ly = t.GetNetname(), t.GetLayer()
    for o in tracks():
        if same(o, t) or o.GetNetname() != n: continue
        if o.Type() == pcbnew.PCB_VIA_T:
            if math.dist(mm(o.GetPosition()), p) < pcbnew.ToMM(o.GetWidth(pcbnew.F_Cu)) / 2: return True
        elif o.GetLayer() == ly and min(math.dist(mm(o.GetStart()), p), math.dist(mm(o.GetEnd()), p)) < 1e-3: return True
    for fp in B.GetFootprints():
        for pd in fp.Pads():
            if pd.GetNetname() == n and pd.IsOnLayer(ly) and pd.HitTest(V(p)): return True
    return False

def intersect(a1, a2, b1, b2):
    d1 = (a2[0] - a1[0], a2[1] - a1[1]); d2 = (b2[0] - b1[0], b2[1] - b1[1])
    den = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(den) < 1e-9: return None
    t = ((b1[0] - a1[0]) * d2[1] - (b1[1] - a1[1]) * d2[0]) / den
    return (a1[0] + t * d1[0], a1[1] + t * d1[1])

def set_end(t, which, q):
    (t.SetStart if which == 'a' else t.SetEnd)(V(q))

snapped = removed = 0
for net, lyname, L in todo:
    T = next((t for t in tracks() if t.Type() == pcbnew.PCB_TRACE_T and t.GetNetname() == net
              and t.GetLayerName() == lyname and abs(pcbnew.ToMM(t.GetLength()) - L) < 2e-3), None)
    if T is None: print('niet gevonden', net, lyname, L); continue
    ends = {'a': mm(T.GetStart()), 'e': mm(T.GetEnd())}
    free = [k for k, p in ends.items() if not connected_at(T, p)]
    if not free: print('al verbonden', net); continue
    k = free[0]; E = ends[k]; O = ends['e' if k == 'a' else 'a']
    # ander spoor-einde vlakbij?
    best = None
    for U in tracks():
        if same(U, T) or U.Type() != pcbnew.PCB_TRACE_T or U.GetNetname() != net or U.GetLayer() != T.GetLayer(): continue
        for kk, Q in (('a', mm(U.GetStart())), ('e', mm(U.GetEnd()))):
            dq = math.dist(Q, E)
            if dq < 0.6 and (best is None or dq < best[0]): best = (dq, U, kk, Q)
    if best:
        _, U, kk, Q = best
        Uo = mm(U.GetEnd()) if kk == 'a' else mm(U.GetStart())
        X = intersect(O, E, Uo, Q)
        if X and math.dist(X, E) < 0.8 and math.dist(X, Q) < 0.8 and math.dist(X, O) > 0.05:
            set_end(T, k, X); set_end(U, kk, X); snapped += 1
            print('snijpunt', net, '(%.3f,%.3f)' % X); continue
    # dood eind: inkorten tot de dichtstbijzijnde aansluiting op het lijf van het spoor (T-aansluiting),
    # of helemaal weghalen als er niets op aansluit, en dan doorlopen naar het volgende stuk
    cur, curfree = T, k; tly = T.GetLayer()
    while cur is not None:
        Ec = mm(cur.GetStart()) if curfree == 'a' else mm(cur.GetEnd())
        Oc = mm(cur.GetEnd()) if curfree == 'a' else mm(cur.GetStart())
        hw = pcbnew.ToMM(cur.GetWidth()) / 2
        J = None
        for o in tracks():
            if same(o, cur) or o.GetNetname() != net: continue
            if o.Type() == pcbnew.PCB_VIA_T:
                pts = [(mm(o.GetPosition()), pcbnew.ToMM(o.GetWidth(pcbnew.F_Cu)) / 2)]
            elif o.GetLayer() == tly:
                pts = [(mm(o.GetStart()), pcbnew.ToMM(o.GetWidth()) / 2), (mm(o.GetEnd()), pcbnew.ToMM(o.GetWidth()) / 2)]
            else: continue
            for q, r in pts:
                if math.dist(q, Oc) < 1e-3: continue
                L2 = (Oc[0] - Ec[0]) ** 2 + (Oc[1] - Ec[1]) ** 2
                t = max(0, min(1, ((q[0] - Ec[0]) * (Oc[0] - Ec[0]) + (q[1] - Ec[1]) * (Oc[1] - Ec[1])) / L2))
                P = (Ec[0] + t * (Oc[0] - Ec[0]), Ec[1] + t * (Oc[1] - Ec[1]))
                if math.dist(P, q) < hw + r + 0.01 and (J is None or t < J[0]):   # de aansluiting het dichtst bij het losse eind: alles daarachter blijft
                    J = (t, P, q, o)
        if J:
            t, P, q, o = J
            if math.dist(P, Oc) < 0.01: J = None
            else:
                if o.Type() != pcbnew.PCB_VIA_T and math.dist(P, q) > 1e-3:
                    ko = 'a' if math.dist(mm(o.GetStart()), q) < 1e-6 else 'e'
                    oo = mm(o.GetEnd()) if ko == 'a' else mm(o.GetStart())
                    X = intersect(Ec, Oc, oo, q)      # langs de eigen richting doorlopen tot het andere spoor
                    if X and math.dist(X, q) < 0.4: P = X
                    set_end(o, ko, P)
                set_end(cur, curfree, P)
                print('ingekort', net, '(%.3f,%.3f)' % P); break
        gone.add(cur.m_Uuid.AsString()); removed += 1; print('weg', net, lyname)
        nxt = [o for o in tracks() if o.Type() == pcbnew.PCB_TRACE_T and o.GetNetname() == net and o.GetLayer() == tly
               and min(math.dist(mm(o.GetStart()), Oc), math.dist(mm(o.GetEnd()), Oc)) < 1e-3]
        cur = None
        if len(nxt) == 1:
            o = nxt[0]; kk = 'a' if math.dist(mm(o.GetStart()), Oc) < 1e-3 else 'e'
            if not connected_at(o, Oc): cur, curfree = o, kk
# vias die nergens meer aan hangen (alleen als er geen pad onder zit)
for x in d['violations']:
    if x['type'] != 'via_dangling': continue
    pos = x['items'][0]['pos']
    for v in tracks():
        if v.Type() == pcbnew.PCB_VIA_T and math.dist(mm(v.GetPosition()), (pos['x'], pos['y'])) < 1e-3:
            gone.add(v.m_Uuid.AsString()); removed += 1; print('via weg', v.GetNetname())
for t in list(B.GetTracks()):
    if t.m_Uuid.AsString() in gone: B.Remove(t)
pcbnew.SaveBoard(sys.argv[1], B)
print('snijpunt', snapped, 'weggehaald', removed)
