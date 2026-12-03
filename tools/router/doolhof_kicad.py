"""KiCad-kant van de doolhofrouter (tools/doolhof.py).

  python3 tools/doolhof_kicad.py export build/doolhof_in.json     # koper, randen, keepouts, losse eilanden per net
  python3 tools/doolhof_kicad.py import build/doolhof_uit.json    # sporen/via's erin, DRC keurt, rest vastzetten

Draaien met de Python van KiCad. Het routeren zelf (numpy/scipy) gebeurt in tools/doolhof.py.
"""
import json, math, os, sys
from math import cos as _cos, sin as _sin, pi as _pi
import pcbnew

sys.path.insert(0, os.path.dirname(__file__))
import kilib, route

PCB = os.path.join(kilib.PROJ, kilib.NAAM + ".kicad_pcb")
LAGEN = {pcbnew.F_Cu: "F", pcbnew.In2_Cu: "I2", pcbnew.B_Cu: "B", pcbnew.In1_Cu: "I1"}   # In1: alleen buiten de vlakken
NM = 1e6


def pt(v):
    return [round(v.x / NM, 4), round(v.y / NM, 4)]


def poly_pts(sps):
    uit = []
    for i in range(sps.OutlineCount()):
        o = sps.Outline(i)
        uit.append([pt(o.CPoint(j)) for j in range(o.PointCount())])
    return uit


_VAST = None


def _vaste_gebieden():
    """Rechthoeken rond footprints met een fijne steek (ROUTER_VAST_FP, standaard U13,U12): de fanout daar blijft
    liggen, de router legt alleen de rest opnieuw (hij komt op 0,5 mm steek niet zelf uit de chip)."""
    global _VAST
    if _VAST is None:
        _VAST = []
        refs = [r for r in os.environ.get("ROUTER_VAST_FP", "U13,U12").split(",") if r]
        m = float(os.environ.get("ROUTER_VAST_MARGE", "1.0"))
        b = pcbnew.LoadBoard(PCB)
        for fp in b.GetFootprints():
            if fp.GetReference() in refs:
                bb = fp.GetBoundingBox(False)
                _VAST.append((bb.GetX() / NM - m, bb.GetY() / NM - m, bb.GetRight() / NM + m, bb.GetBottom() / NM + m))
    return _VAST


def _in_vast(x, y):
    return any(x0 <= x <= x1 and y0 <= y <= y1 for x0, y0, x1, y1 in _vaste_gebieden())


def vast_fanout(t):
    """Via of spoor in een vast gebied (fanout rond een fijne-steek-chip): blijft liggen."""
    if t.GetClass() == "PCB_VIA":
        return _in_vast(t.GetPosition().x / NM, t.GetPosition().y / NM)
    return _in_vast(t.GetStart().x / NM, t.GetStart().y / NM) or _in_vast(t.GetEnd().x / NM, t.GetEnd().y / NM)


def export(pad):
    b = pcbnew.LoadBoard(PCB)
    b.BuildConnectivity()
    conn = b.GetConnectivity()
    rk = {n.GetNetname(): route.klasse(n.GetNetname(), n.GetNetClassName())
          for n in b.GetNetsByName().values() if n.GetNetname()}
    items, ankers = [], {}
    for p in b.GetPads():
        net = p.GetNetname()
        if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
            # gat zonder koper: op alle lagen, met de gatafstand (0,25 mm) i.p.v. koperafstand
            c, r = pt(p.GetPosition()), max(p.GetDrillSize().x, p.GetDrillSize().y) / NM / 2
            rond = [[round(c[0] + r * _cos(i * _pi / 12), 4), round(c[1] + r * _sin(i * _pi / 12), 4)]
                    for i in range(24)]
            for naam in LAGEN.values():
                items.append({"t": "pad", "net": "", "k": "NPTH", "lay": naam, "poly": [rond]})
            continue
        for lay, naam in LAGEN.items():
            if p.IsOnLayer(lay):
                items.append({"t": "pad", "net": net, "k": rk.get(net, "NC"), "lay": naam, "pid": p.m_Uuid.AsString(),
                              "poly": poly_pts(p.GetEffectivePolygon(lay, pcbnew.ERROR_INSIDE))})
    fanout_vias = {(t.GetNetname(), tuple(pt(t.GetPosition()))) for t in b.GetTracks()
                   if t.GetClass() == "PCB_VIA" and vast_fanout(t)}
    for t in b.GetTracks():
        net = t.GetNetname()
        if t.GetClass() == "PCB_VIA":
            items.append({"t": "via", "net": net, "k": rk.get(net, "NC"), "p": pt(t.GetPosition()),
                          "d": t.GetWidth(pcbnew.F_Cu) / NM, "drill": t.GetDrillValue() / NM,
                          "vast": (net, tuple(pt(t.GetPosition()))) in fanout_vias})
        elif t.GetLayer() in LAGEN:
            items.append({"t": "spoor", "net": net, "k": rk.get(net, "NC"), "lay": LAGEN[t.GetLayer()],
                          "a": pt(t.GetStart()), "b": pt(t.GetEnd()), "w": t.GetWidth() / NM,
                          "vast": vast_fanout(t)})
    # losse eilanden per net: BFS over direct verbonden items
    per_net = {}
    for p in b.GetPads():
        if p.GetNetname():
            per_net.setdefault(p.GetNetname(), []).append(p)
    for t in b.GetTracks():
        if t.GetNetname():
            per_net.setdefault(t.GetNetname(), []).append(t)
    for net, its in per_net.items():
        if net.startswith("unconnected"):
            continue                      # GND/GND_ISO: de BFS loopt via de vlakken (zones) mee
        gezien, eilanden = set(), []
        uid = lambda x: x.m_Uuid.AsString()
        for start in its:
            if uid(start) in gezien:
                continue
            comp, stapel = [], [start]
            gezien.add(uid(start))
            while stapel:
                x = stapel.pop()
                comp.append(x)
                for y in conn.GetConnectedItems(x):        # ook zones: GND-pads aan het vlak zijn één eiland
                    if y.GetNetname() == net and uid(y) not in gezien:
                        gezien.add(uid(y)); stapel.append(y)
            anker = []
            for x in comp:
                if x.GetClass() == "PAD":
                    anker.append({"p": pt(x.GetPosition()), "lay": [n for l, n in LAGEN.items() if x.IsOnLayer(l)]})
                elif x.GetClass() == "PCB_VIA":
                    anker.append({"p": pt(x.GetPosition()), "lay": list(LAGEN.values())})
                elif x.GetClass() == "PCB_TRACK" and x.GetLayer() in LAGEN:
                    anker.append({"p": pt(x.GetStart()), "lay": [LAGEN[x.GetLayer()]]})
                    anker.append({"p": pt(x.GetEnd()), "lay": [LAGEN[x.GetLayer()]]})
            if anker:
                eilanden.append(anker)
        if len(eilanden) > 1:
            ankers[net] = eilanden
    randen = []
    for d in b.GetDrawings():
        if d.GetLayer() == pcbnew.Edge_Cuts:
            s = d.GetShapeStr() if hasattr(d, "GetShapeStr") else ""
            if d.GetShape() == pcbnew.SHAPE_T_ARC:
                c, r = d.GetCenter(), d.GetRadius()
                import math
                a0 = math.atan2(d.GetStart().y - c.y, d.GetStart().x - c.x)
                a1 = math.atan2(d.GetEnd().y - c.y, d.GetEnd().x - c.x)
                am = math.atan2(d.GetArcMid().y - c.y, d.GetArcMid().x - c.x)
                # richting via het middelpunt van de boog
                def norm(a): return a % (2 * math.pi)
                if not (norm(am - a0) < norm(a1 - a0)):
                    a0, a1 = a1, a0
                span = norm(a1 - a0)
                pts = [[round((c.x + r * math.cos(a0 + span * i / 12)) / NM, 4),
                        round((c.y + r * math.sin(a0 + span * i / 12)) / NM, 4)] for i in range(13)]
                randen.append(pts)
            elif d.GetShape() == pcbnew.SHAPE_T_RECT:
                r = d.GetBoundingBox()
                x0, y0, x1, y1 = r.GetX() / NM, r.GetY() / NM, r.GetRight() / NM, r.GetBottom() / NM
                randen.append([[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]])
            else:
                randen.append([pt(d.GetStart()), pt(d.GetEnd())])
    # Edge.Cuts binnen footprints (Mesh3310: uitsparingen voor de backlight-led's): als randen meenemen
    for fp in b.GetFootprints():
        for d in fp.GraphicalItems():
            if d.GetLayer() != pcbnew.Edge_Cuts:
                continue
            sh = d.GetShape()
            if sh == pcbnew.SHAPE_T_CIRCLE:
                c, r = d.GetCenter(), d.GetRadius()
                randen.append([[round((c.x + r * math.cos(i * math.pi / 16)) / NM, 4),
                                round((c.y + r * math.sin(i * math.pi / 16)) / NM, 4)] for i in range(33)])
            elif sh == pcbnew.SHAPE_T_RECT:
                pts = [pt(p) for p in d.GetRectCorners()]
                randen.append(pts + [pts[0]])
            elif sh == pcbnew.SHAPE_T_POLY:
                for o in poly_pts(d.GetPolyShape()):
                    randen.append(o + [o[0]])
            elif sh == pcbnew.SHAPE_T_ARC:
                c, r = d.GetCenter(), d.GetRadius()
                a0 = math.atan2(d.GetStart().y - c.y, d.GetStart().x - c.x)
                a1 = math.atan2(d.GetEnd().y - c.y, d.GetEnd().x - c.x)
                am = math.atan2(d.GetArcMid().y - c.y, d.GetArcMid().x - c.x)
                nrm = lambda a: a % (2 * math.pi)
                if not (nrm(am - a0) < nrm(a1 - a0)):
                    a0, a1 = a1, a0
                span = nrm(a1 - a0)
                randen.append([[round((c.x + r * math.cos(a0 + span * i / 12)) / NM, 4),
                                round((c.y + r * math.sin(a0 + span * i / 12)) / NM, 4)] for i in range(13)])
            else:
                randen.append([pt(d.GetStart()), pt(d.GetEnd())])
    keep, vlak, in1_vlak = [], [], []
    for z in b.Zones():
        if z.GetIsRuleArea() and z.GetDoNotAllowTracks():
            lays = [n for l, n in LAGEN.items() if z.GetLayerSet().Contains(l)]
            if lays:
                keep.append({"lay": lays, "poly": poly_pts(z.Outline())})
        elif not z.GetIsRuleArea() and z.GetLayerSet().Contains(pcbnew.In1_Cu):
            if z.GetNetname() == "GND":
                vlak.extend(poly_pts(z.Outline()))
            in1_vlak.extend(poly_pts(z.Outline()))
    if os.environ.get("ROUTER_RF_KEEPOUT"):
        # rond RF-koper (sporen en pads van RF/ANT-netklassen) geen ander koper op F.Cu en dus geen via's van andere
        # netten: de massastrook tussen RF-spoor en via-hek blijft heel. Afstand in mm.
        d = float(os.environ["ROUTER_RF_KEEPOUT"])
        def is_rf(item):
            nc = item.GetNetClassName() if hasattr(item, "GetNetClassName") else ""
            return any(k in nc for k in ("RF", "ANT"))
        rings = []
        for t in b.GetTracks():
            if t.Type() != pcbnew.PCB_TRACE_T or t.GetLayer() != pcbnew.F_Cu or not is_rf(t): continue
            a, e = t.GetStart(), t.GetEnd(); h = t.GetWidth() / 2 / NM + d
            ax, ay, ex, ey = a.x / NM, a.y / NM, e.x / NM, e.y / NM
            L = math.hypot(ex - ax, ey - ay) or 1e-6; ux, uy = (ex - ax) / L, (ey - ay) / L; nx_, ny_ = -uy, ux
            ax, ay, ex, ey = ax - ux * h, ay - uy * h, ex + ux * h, ey + uy * h
            rings.append([[ax + nx_ * h, ay + ny_ * h], [ex + nx_ * h, ey + ny_ * h], [ex - nx_ * h, ey - ny_ * h], [ax - nx_ * h, ay - ny_ * h]])
        for fp in b.GetFootprints():
            for pd in fp.Pads():
                if not pd.IsOnLayer(pcbnew.F_Cu) or not is_rf(pd): continue
                bbp = pd.GetBoundingBox(); x0, y0, x1, y1 = bbp.GetX() / NM - d, bbp.GetY() / NM - d, bbp.GetRight() / NM + d, bbp.GetBottom() / NM + d
                rings.append([[x0, y0], [x1, y0], [x1, y1], [x0, y1]])
        if rings: keep.append({"lay": ["F"], "poly": rings})
    bb = b.GetBoardEdgesBoundingBox()
    if os.environ.get("ROUTER_GEEN_IN2"):
        # In2 is het 3V3-vlak: geen nieuwe sporen erop (keepout over de hele print, alleen voor de router)
        x0, y0, x1, y1 = bb.GetX() / NM, bb.GetY() / NM, bb.GetRight() / NM, bb.GetBottom() / NM
        keep.append({"lay": ["I2"], "poly": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1]]]})
    json.dump({"bbox": [bb.GetX() / NM, bb.GetY() / NM, bb.GetRight() / NM, bb.GetBottom() / NM],
               "items": items, "ankers": ankers, "randen": randen, "keepouts": keep, "gnd_vlak_in1": vlak, "in1_vlak": in1_vlak,
               "klasse": rk}, open(pad, "w"))
    print(f"export: {len(items)} items, {len(ankers)} netten met losse eilanden "
          f"({sum(len(v) - 1 for v in ankers.values())} verbindingen)")


def importeer(pad):
    sys.path.insert(0, os.path.dirname(__file__))
    import route_ronde
    d = json.load(open(pad))
    b = pcbnew.LoadBoard(PCB)
    nieuw = []
    lagen = {"F": pcbnew.F_Cu, "I2": pcbnew.In2_Cu, "B": pcbnew.B_Cu, "I1": pcbnew.In1_Cu}
    for s in d["sporen"]:
        t = pcbnew.PCB_TRACK(b)
        t.SetStart(pcbnew.VECTOR2I(int(s["a"][0] * NM), int(s["a"][1] * NM)))
        t.SetEnd(pcbnew.VECTOR2I(int(s["b"][0] * NM), int(s["b"][1] * NM)))
        t.SetWidth(int(s["w"] * NM)); t.SetLayer(lagen[s["lay"]]); t.SetNet(b.FindNet(s["net"]))
        b.Add(t); nieuw.append(t)
    gehouden = []
    for v in d["vias"]:
        # twee verbindingen van hetzelfde net kunnen dezelfde plek kiezen: één via (sporen eindigen erin)
        if any(g["net"] == v["net"] and math.dist(g["p"], v["p"]) < v["d"] for g in gehouden):
            continue
        gehouden.append(v)
        t = pcbnew.PCB_VIA(b)
        t.SetPosition(pcbnew.VECTOR2I(int(v["p"][0] * NM), int(v["p"][1] * NM)))
        t.SetWidth(int(v["d"] * NM)); t.SetDrill(int(v["drill"] * NM)); t.SetNet(b.FindNet(v["net"]))
        t.SetViaType(pcbnew.VIATYPE_THROUGH); t.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        b.Add(t); nieuw.append(t)
    weg_tot, redenen = 0, []
    for _ in range(8):
        rep = route_ronde.drc(b)
        slecht = {it["uuid"] for v in rep["violations"] if v["type"] in route_ronde.FOUT for it in v["items"]}
        ids = {t.m_Uuid.AsString() for t in nieuw}
        for v in rep["violations"]:
            if v["type"] in route_ronde.FOUT and any(it["uuid"] in ids for it in v["items"]):
                redenen.append(v["type"] + ": " + v["description"][:90] + " | " +
                               " / ".join(it["description"][:45] for it in v["items"]))
        weg = [t for t in nieuw if t.m_Uuid.AsString() in slecht]
        if not weg:
            break
        for t in weg:
            b.Remove(t); nieuw.remove(t)
        weg_tot += len(weg)
    for t in nieuw:
        t.SetLocked(True)
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    b.Save(PCB)
    b2 = pcbnew.LoadBoard(PCB); b2.BuildConnectivity()
    print(f"import: {len(nieuw)} goedgekeurd, {weg_tot} afgekeurd; open nu {b2.GetConnectivity().GetUnconnectedCount(True)}")
    import collections
    json.dump(redenen, open(pad + ".afgekeurd.json", "w"), indent=0)
    print(collections.Counter(r.split(":")[0] for r in redenen).most_common())


def vervang(pad, export_pad):
    """Gladgetrokken sporen (doolhof.py met DOOLHOF_GLAD) in plaats van de oude sporen van die netten. De DRC keurt;
    raakt een net daardoor een verbinding kwijt, dan krijgt dat net zijn oude sporen terug."""
    sys.path.insert(0, os.path.dirname(__file__))
    import route_ronde, re as _re
    d = json.load(open(pad))
    oud = json.load(open(export_pad))
    netten = set(d["netten"])
    lagen = {"F": pcbnew.F_Cu, "I2": pcbnew.In2_Cu, "B": pcbnew.B_Cu, "I1": pcbnew.In1_Cu}
    import subprocess, tempfile
    def open_per_net(rep):
        tel = {}
        for v in rep.get("unconnected_items", []):
            for it in v["items"]:
                m = _re.search(r"\[([^\]]+)\]", it["description"])
                if m:
                    tel[m.group(1)] = tel.get(m.group(1), 0) + 1
        return tel
    # 'voor' met kicad-cli op het bestand zelf (route_ronde.drc() in dit proces maakt de bordobjecten onbruikbaar)
    voor = open_per_net(route_ronde.drc_bestand(PCB))
    b = pcbnew.LoadBoard(PCB)
    weg = [t for t in list(b.GetTracks()) if t.GetClass() == "PCB_TRACK" and t.GetNetname() in netten]
    for t in weg:
        b.Remove(t)
    def maak(s):
        t = pcbnew.PCB_TRACK(b)
        t.SetStart(pcbnew.VECTOR2I(int(round(s["a"][0] * NM)), int(round(s["a"][1] * NM))))
        t.SetEnd(pcbnew.VECTOR2I(int(round(s["b"][0] * NM)), int(round(s["b"][1] * NM))))
        t.SetWidth(int(round(float(s["w"]) * NM))); t.SetLayer(lagen[s["lay"]]); t.SetNet(b.FindNet(s["net"]))
        t.SetLocked(True); b.Add(t)
        return t
    nieuw = [maak(s) for s in d["sporen"]]
    rep = None
    redenen = []
    for _ in range(8):
        rep = route_ronde.drc(b)
        slecht = {it["uuid"] for v in rep["violations"] if v["type"] in route_ronde.FOUT for it in v["items"]}
        ids = {t.m_Uuid.AsString() for t in nieuw}
        redenen += [v["type"] + ": " + v["description"][:90] + " | " + " / ".join(it["description"][:45] for it in v["items"])
                    for v in rep["violations"] if v["type"] in route_ronde.FOUT and any(it["uuid"] in ids for it in v["items"])]
        w_ = [t for t in nieuw if t.m_Uuid.AsString() in slecht]
        if not w_:
            break
        for t in w_:
            b.Remove(t); nieuw.remove(t)
    na = open_per_net(rep)
    terug = sorted(n for n in netten if na.get(n, 0) > voor.get(n, 0))
    for t in [t for t in nieuw if t.GetNetname() in terug]:
        b.Remove(t); nieuw.remove(t)
    for it in oud["items"]:
        if it["t"] == "spoor" and it["net"] in terug:
            maak(it)
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    b.Save(PCB)
    json.dump(redenen, open(pad + ".afgekeurd.json", "w"), indent=0)
    print(f"glad: {len(netten) - len(terug)} netten gladgetrokken, {len(terug)} terug naar het oude: {terug[:20]}")


def vervang2(pad, export_pad):
    """Uitvoer van tools/netjes.py: van die netten alle losse sporen én via's (niet de vaste J2-fanout) weg, de
    nieuwe erin. De DRC keurt; een net dat daardoor een verbinding kwijtraakt krijgt alles terug."""
    sys.path.insert(0, os.path.dirname(__file__))
    import route_ronde, re as _re, subprocess, tempfile
    d = json.load(open(pad))
    oud = json.load(open(export_pad))
    netten = set(d["netten"])
    lagen = {"F": pcbnew.F_Cu, "I2": pcbnew.In2_Cu, "B": pcbnew.B_Cu, "I1": pcbnew.In1_Cu}
    def open_per_net(rep):
        tel = {}
        for v in rep.get("unconnected_items", []):
            for it in v["items"]:
                m = _re.search(r"\[([^\]]+)\]", it["description"])
                if m:
                    tel[m.group(1)] = tel.get(m.group(1), 0) + 1
        return tel
    voor = open_per_net(route_ronde.drc_bestand(PCB))
    b = pcbnew.LoadBoard(PCB)
    weg = []                 # vasthouden: een weggehaald item dat Python opruimt, sloopt de swig-typen van pcbnew
    for t in list(b.GetTracks()):
        if t.GetNetname() in netten and not vast_fanout(t):
            b.Remove(t); weg.append(t)
    def spoor(s):
        t = pcbnew.PCB_TRACK(b)
        t.SetStart(pcbnew.VECTOR2I(int(round(s["a"][0] * NM)), int(round(s["a"][1] * NM))))
        t.SetEnd(pcbnew.VECTOR2I(int(round(s["b"][0] * NM)), int(round(s["b"][1] * NM))))
        t.SetWidth(int(round(float(s["w"]) * NM))); t.SetLayer(lagen[s["lay"]]); t.SetNet(b.FindNet(s["net"]))
        t.SetLocked(True); b.Add(t)
        return t
    def via(v):
        t = pcbnew.PCB_VIA(b)
        t.SetPosition(pcbnew.VECTOR2I(int(round(v["p"][0] * NM)), int(round(v["p"][1] * NM))))
        t.SetWidth(int(round(v["d"] * NM))); t.SetDrill(int(round(v["drill"] * NM))); t.SetNet(b.FindNet(v["net"]))
        t.SetViaType(pcbnew.VIATYPE_THROUGH); t.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu); t.SetLocked(True)
        b.Add(t)
        return t
    nieuw = [spoor(s) for s in d["sporen"]] + [via(v) for v in d["vias"]]
    uid = {id(t): t.m_Uuid.AsString() for t in nieuw}
    netnaam = {id(t): t.GetNetname() for t in nieuw}
    rep, redenen = None, []
    for _ in range(8):
        rep = route_ronde.drc(b)
        slecht = {it["uuid"] for v in rep["violations"] if v["type"] in route_ronde.FOUT for it in v["items"]}
        ids = {uid[id(t)] for t in nieuw}
        redenen += [v["type"] + ": " + v["description"][:90] + " | " + " / ".join(it["description"][:45] for it in v["items"])
                    for v in rep["violations"] if v["type"] in route_ronde.FOUT and any(it["uuid"] in ids for it in v["items"])]
        w_ = [t for t in nieuw if uid[id(t)] in slecht]
        if not w_:
            break
        for t in w_:
            b.Remove(t); nieuw.remove(t); weg.append(t)
    na = open_per_net(rep)
    terug = sorted(n for n in netten if na.get(n, 0) > voor.get(n, 0))
    for t in [t for t in nieuw if netnaam[id(t)] in terug]:
        b.Remove(t); nieuw.remove(t); weg.append(t)
    # oude route terug voor 'terug'. Botst die met de nieuwe sporen van een ander net, dan gaat dat net óók terug
    # naar zijn oude route (de oude print was als geheel goedgekeurd), tot er niets meer botst: zo blijft er nooit
    # een net open liggen.
    terug = set(terug)
    hersteld, gedaan = [], set()
    for _ in range(40):
        erbij = sorted(terug - gedaan)
        if not erbij:
            break
        for t in [t for t in nieuw if netnaam[id(t)] in erbij]:
            b.Remove(t); nieuw.remove(t); weg.append(t)
        for it in oud["items"]:
            if it["net"] in erbij and not it.get("vast"):
                t = spoor(it) if it["t"] == "spoor" else via(it) if it["t"] == "via" else None
                if t is not None:
                    hersteld.append(t)
        gedaan |= set(erbij)
        huid = {t.m_Uuid.AsString() for t in hersteld}
        nuid = {uid[id(t)]: netnaam[id(t)] for t in nieuw}
        rep = route_ronde.drc(b)
        for v in rep["violations"]:
            if v["type"] not in route_ronde.FOUT:
                continue
            u = [it["uuid"] for it in v["items"]]
            if any(x in huid for x in u):
                terug |= {nuid[x] for x in u if x in nuid}
        print(f"terugzetten: {len(gedaan)} netten terug, nog {len(terug - gedaan)} erbij door botsingen", flush=True)
    terug = sorted(terug)
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    b.Save(PCB)
    json.dump(redenen, open(pad + ".afgekeurd.json", "w"), indent=0)
    print(f"netjes: {len(netten) - len(terug)} netten vervangen, {len(terug)} terug naar het oude: {terug[:30]}")


if __name__ == "__main__":
    if sys.argv[1] == "vervang2":
        vervang2(sys.argv[2], sys.argv[3])
    elif sys.argv[1] == "vervang":
        vervang(sys.argv[2], sys.argv[3])
    else:
        (export if sys.argv[1] == "export" else importeer)(sys.argv[2])
