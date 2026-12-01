"""Sporen precies in het padmidden laten eindigen.

Een router op een raster stopt zodra hij koper van het pad raakt: het spoor eindigt dan op de rand of een hoek van het
pad. Per spooreinde dat in een pad van het eigen net ligt (en daar alleen is, zonder via) zoekt dit script de nette
aansluiting op het padmidden C, met alleen 0/45/90-gradenrichtingen en zonder haakse of scherpe bochten:
  1. het laatste stuk B-E wordt B-C, als B-C een 45-gradenveelvoud is en de hoek bij B stomp (>= 135) blijft
  2. anders B-K-C: K ligt op de oude lijn B-E (richting blijft), K-C met hooguit 45 graden draai
De DRC (snel, zonder kruipweg) keurt: een aanpassing met een melding gaat terug en de volgende kandidaat wordt
geprobeerd. Een net dat open zou komen gaat ook terug.

  python3 tools/padmidden.py        # KiCad-python, werkt op het bord in kilib.PROJ
"""
import math, os, re, sys
from collections import defaultdict
import pcbnew

sys.path.insert(0, os.path.dirname(__file__))
import kilib, route_ronde

PCB = os.path.join(kilib.PROJ, kilib.NAAM + ".kicad_pcb")
TOL = 20000                                  # 0,02 mm: dichterbij telt als 'in het midden'
RICHT = [(math.cos(math.radians(a)), math.sin(math.radians(a))) for a in range(0, 360, 45)]


def octi(dx, dy):
    """Is (dx, dy) een 45-gradenveelvoud?"""
    if dx == 0 and dy == 0:
        return False
    return dx == 0 or dy == 0 or abs(abs(dx) - abs(dy)) <= 2


def hoek(p, q, r):
    """Binnenhoek bij q (graden) tussen q->p en q->r."""
    a = math.atan2(p[1] - q[1], p[0] - q[0]); b = math.atan2(r[1] - q[1], r[0] - q[0])
    d = abs(math.degrees(a - b)) % 360
    return min(d, 360 - d)


def main():
    b = pcbnew.LoadBoard(PCB)
    BEWAAR = []
    tr = [t for t in b.GetTracks() if t.GetClass() == "PCB_TRACK"]
    vias = {(v.GetPosition().x, v.GetPosition().y) for v in b.GetTracks() if v.GetClass() == "PCB_VIA"}
    pads = [p for fp in b.GetFootprints() for p in fp.Pads()]
    # via's tellen ook als doel: een spoor dat in een via eindigt maar niet in het midden (naad) gaat naar het midden
    pads += [v for v in b.GetTracks() if v.GetClass() == "PCB_VIA"]
    eind = defaultdict(list)
    for t in tr:
        for p in (t.GetStart(), t.GetEnd()):
            eind[(t.GetLayer(), p.x, p.y)].append(t)

    def andere(t, pt):
        """Het eind van t dat niet pt is."""
        s, e = t.GetStart(), t.GetEnd()
        return (e.x, e.y) if (s.x, s.y) == pt else (s.x, s.y)

    taken = []                                # (spoor, E, B, C, laag, voorganger-richting bij B, pad)
    for (L, x, y), ts in eind.items():
        if len(ts) != 1 or (x, y) in vias:
            continue
        t = ts[0]
        pt = pcbnew.VECTOR2I(x, y)
        # ook een spoor dat alleen met zijn ronde kop op het pad ligt (eindpunt net buiten het koper)
        pad = next((p for p in pads if p.GetNetCode() == t.GetNetCode() and p.IsOnLayer(L)
                    and p.HitTest(pt, t.GetWidth() // 2 + 1000)), None)
        if pad is None:
            continue
        c = pad.GetPosition()
        if abs(c.x - x) <= TOL and abs(c.y - y) <= TOL:
            continue
        if not pad.HitTest(c):                # padmidden zelf niet op koper (vreemde vorm): overslaan
            continue
        B = andere(t, (x, y))
        voor = [u for u in eind[(L, B[0], B[1])] if u is not t]
        A = andere(voor[0], B) if len(voor) == 1 and B not in vias else None
        taken.append((t, (x, y), B, (c.x, c.y), L, A))
    print(f"padmidden: {len(taken)} spooreinden naast het padmidden", flush=True)

    def kandidaten(E, B, C, A):
        """Mogelijke nieuwe vormen: lijst van puntenreeksen vanaf B tot C."""
        uit = []
        dx, dy = C[0] - B[0], C[1] - B[1]
        if octi(dx, dy) and (A is None or hoek(A, B, C) >= 134):
            uit.append([B, C])
        ux, uy = E[0] - B[0], E[1] - B[1]
        n = math.hypot(ux, uy)
        if n == 0:
            return uit
        ux, uy = ux / n, uy / n
        opties = []
        for vx, vy in RICHT:
            # B + s*u = C - r*v  ->  s*u + r*v = C - B
            det = ux * vy - uy * vx
            if abs(det) < 1e-9:
                continue
            s = (dx * vy - dy * vx) / det
            r = (ux * dy - uy * dx) / det
            if s <= 0 or r <= 0:
                continue
            K = (int(round(B[0] + s * ux)), int(round(B[1] + s * uy)))
            if hoek(B, K, C) < 134:            # alleen 45 graden draaien (geen haakse of scherpe knik)
                continue
            opties.append((r, K))
        for r, K in sorted(opties):
            if octi(K[0] - B[0], K[1] - B[1]) or (K[0] - B[0], K[1] - B[1]) == (0, 0):
                uit.append([B, K, C])
        return uit

    def zet(t, E, pts):
        """Pas spoor t (eind E) aan naar de puntenreeks pts (B ... C); geeft de nieuwe/gewijzigde items."""
        s = t.GetStart()
        B = pts[0]
        if (s.x, s.y) == E:
            t.SetStart(pcbnew.VECTOR2I(*pts[1])); t.SetEnd(pcbnew.VECTOR2I(*B))
        else:
            t.SetStart(pcbnew.VECTOR2I(*B)); t.SetEnd(pcbnew.VECTOR2I(*pts[1]))
        nieuw = []
        for p, q in zip(pts[1:], pts[2:]):
            n = pcbnew.PCB_TRACK(b)
            n.SetStart(pcbnew.VECTOR2I(*p)); n.SetEnd(pcbnew.VECTOR2I(*q))
            n.SetWidth(t.GetWidth()); n.SetLayer(t.GetLayer()); n.SetNet(t.GetNet())
            b.Add(n); nieuw.append(n)
        return nieuw

    def herstel(t, E, B, nieuw):
        s = t.GetStart()
        if (s.x, s.y) == B:
            t.SetEnd(pcbnew.VECTOR2I(*E))
        else:
            t.SetStart(pcbnew.VECTOR2I(*E))
        for n in nieuw:
            b.Remove(n); BEWAAR.append(n)

    open0 = route_ronde.open_aantal(b)
    wacht = [(tk, kandidaten(tk[1], tk[2], tk[3], tk[5])) for tk in taken]
    wacht = [(tk, ks) for tk, ks in wacht if ks]
    gelukt = 0
    for ronde in range(4):
        actief, bezet, later = [], set(), []
        for tk, ks in wacht:
            t, E, B, C, L, A = tk
            if id(t) in bezet:                   # beide einden van één spoor: het tweede in een volgende run
                continue
            bezet.add(id(t))
            actief.append((tk, ks[1:], zet(t, E, ks[0])))
        if not actief:
            break
        rep = route_ronde.drc(b)
        slecht = {it["uuid"] for v in rep["violations"]
                  if v["type"] in route_ronde.FOUT for it in v["items"]}
        open_netten = {m.group(1) for v in rep.get("unconnected_items", []) for it in v["items"]
                       for m in [re.search(r"\[([^\]]+)\]", it["description"])] if m}
        wacht = []
        for tk, rest, nieuw in actief:
            t = tk[0]
            if {x.m_Uuid.AsString() for x in [t] + nieuw} & slecht or t.GetNetname() in open_netten:
                herstel(t, tk[1], tk[2], nieuw)
                if rest:
                    wacht.append((tk, rest))
            else:
                gelukt += 1
        print(f"  ronde {ronde + 1}: {len(actief) - len(wacht)} vast, {len(wacht)} opnieuw met een andere vorm "
              f"(open {len(rep.get('unconnected_items', []))})", flush=True)
    # eindcontrole: alles wat nu nog botst eruit (kan alleen een laatste-rondegeval zijn)
    rep = route_ronde.drc(b)
    fout = sum(1 for v in rep["violations"] if v["severity"] == "error")
    print(f"padmidden klaar: {gelukt} van {len(taken)} in het midden; DRC {fout} fouten, "
          f"{len(rep.get('unconnected_items', []))} open (begon met {open0})", flush=True)
    b.Save(PCB)


def scheef():
    """Scheve (niet 0/45/90) laatste stukjes naar een pad: het voorgaande stuk A-B loopt in zijn eigen richting door
    of wordt korter tot K, en K-C (C = padmidden) gaat recht of onder 45 graden. Alleen draaien van 45 graden."""
    b = pcbnew.LoadBoard(PCB)
    tr = [t for t in b.GetTracks() if t.GetClass() == "PCB_TRACK"]
    vias = {(v.GetPosition().x, v.GetPosition().y) for v in b.GetTracks() if v.GetClass() == "PCB_VIA"}
    pads = [p for fp in b.GetFootprints() for p in fp.Pads()]
    eind = defaultdict(list)
    for t in tr:
        for p in (t.GetStart(), t.GetEnd()):
            eind[(t.GetLayer(), p.x, p.y)].append(t)
    pt = lambda v: (v.x, v.y)
    taken = []
    for t in tr:
        s, e = pt(t.GetStart()), pt(t.GetEnd())
        if octi(e[0] - s[0], e[1] - s[1]):
            continue
        L = t.GetLayer()
        for P, B in ((s, e), (e, s)):
            pad = next((p for p in pads if p.GetNetCode() == t.GetNetCode() and p.IsOnLayer(L)
                        and p.HitTest(pcbnew.VECTOR2I(*P), t.GetWidth() // 2 + 1000)), None)
            if pad is None or B in vias:
                continue
            c0 = pt(pad.GetPosition())
            op_midden = abs(P[0] - c0[0]) <= TOL and abs(P[1] - c0[1]) <= TOL
            if len(eind[(L, *P)]) != 1 and not op_midden:     # P verschuift alleen als er niets anders aan hangt
                continue
            vo = [u for u in eind[(L, *B)] if u is not t]
            if len(vo) != 1:
                continue
            u = vo[0]
            A = pt(u.GetEnd()) if pt(u.GetStart()) == B else pt(u.GetStart())
            if not octi(B[0] - A[0], B[1] - A[1]):
                continue
            C = P if op_midden else (c0 if pad.HitTest(pad.GetPosition()) else P)
            taken.append((t, u, A, B, P, C))
            break
    print(f"scheef: {len(taken)} scheve aansluitingen op een pad", flush=True)

    def kand(A, B, C):
        ux, uy = B[0] - A[0], B[1] - A[1]
        n = math.hypot(ux, uy); ux, uy = ux / n, uy / n
        dx, dy = C[0] - B[0], C[1] - B[1]
        uit = []
        for vx, vy in RICHT:
            det = ux * vy - uy * vx
            if abs(det) < 1e-9:
                continue
            s_ = (dx * vy - dy * vx) / det
            r = (ux * dy - uy * dx) / det
            if r <= 0 or s_ <= -n + 1000:
                continue
            K = (int(round(B[0] + s_ * ux)), int(round(B[1] + s_ * uy)))
            if hoek(A, K, C) < 134:
                continue
            uit.append((r, K))
        return [K for r, K in sorted(uit)]

    def zet(t, u, A, B, P, K, C):
        if pt(u.GetStart()) == B: u.SetStart(pcbnew.VECTOR2I(*K))
        else: u.SetEnd(pcbnew.VECTOR2I(*K))
        t.SetStart(pcbnew.VECTOR2I(*K)); t.SetEnd(pcbnew.VECTOR2I(*C))

    def terug(t, u, A, B, P):
        if pt(u.GetStart()) != A: u.SetStart(pcbnew.VECTOR2I(*B))
        else: u.SetEnd(pcbnew.VECTOR2I(*B))
        t.SetStart(pcbnew.VECTOR2I(*B)); t.SetEnd(pcbnew.VECTOR2I(*P))

    wacht = [(tk, kand(tk[2], tk[3], tk[5])) for tk in taken]
    wacht = [(tk, ks) for tk, ks in wacht if ks]
    gelukt = 0
    for ronde in range(4):
        actief, bezet = [], set()
        for tk, ks in wacht:
            t, u = tk[0], tk[1]
            if id(t) in bezet or id(u) in bezet:
                continue
            bezet |= {id(t), id(u)}
            zet(*tk[:5], ks[0], tk[5]); actief.append((tk, ks[1:]))
        if not actief:
            break
        rep = route_ronde.drc(b)
        slecht = {it["uuid"] for v in rep["violations"] if v["type"] in route_ronde.FOUT for it in v["items"]}
        open_netten = {m.group(1) for v in rep.get("unconnected_items", []) for it in v["items"]
                       for m in [re.search(r"\[([^\]]+)\]", it["description"])] if m}
        gedaan = {id(tk[0]) for tk, _ in actief}
        nieuw_wacht = [(tk, ks) for tk, ks in wacht if id(tk[0]) not in gedaan]
        for tk, rest in actief:
            t, u = tk[0], tk[1]
            if {t.m_Uuid.AsString(), u.m_Uuid.AsString()} & slecht or t.GetNetname() in open_netten:
                terug(*tk[:5])
                if rest:
                    nieuw_wacht.append((tk, rest))
            else:
                gelukt += 1
        wacht = nieuw_wacht
        print(f"  ronde {ronde + 1}: {gelukt} recht, nog {len(wacht)} te proberen", flush=True)
    rep = route_ronde.drc(b)
    print(f"scheef klaar: {gelukt} van {len(taken)}; DRC {sum(1 for v in rep['violations'] if v['severity'] == 'error')} "
          f"fouten, {len(rep.get('unconnected_items', []))} open", flush=True)
    b.Save(PCB)


if __name__ == "__main__":
    scheef() if "--scheef" in sys.argv else main()
