"""Silkscreen-meldingen van de DRC (silk_over_copper, silk_overlap, silk_edge_clearance) oplossen in het bord.

- lijnen/rechthoeken/omtrekken: omgezet naar losse lijnstukken en ingekort waar ze over koper (pads + 0,05 mm), te
  dicht bij de bordrand (0,3 mm) of over andere opdruk (0,05 mm); alleen de vormen die de DRC noemt lopen; stukjes < 0,2 mm vervallen;
- kleine gevulde vormen en cirkels (pin-1-merk): tot 1,0 mm opgeschoven naar een vrije plek, anders weg;
- cirkels rond testpunten die elkaar overlappen: weg (de pads blijven zichtbaar).
Alleen het bord verandert, niet de bibliotheek (KiCad meldt daarna 'footprint wijkt af van bibliotheek').
gebruik: PYTHONPATH=<shapely> /usr/bin/python3 silk.py bord.kicad_pcb drc.json
"""
import sys, json, math, pcbnew
from shapely.geometry import Point, LineString, Polygon
from shapely.ops import unary_union
from shapely import affinity
B = pcbnew.LoadBoard(sys.argv[1]); d = json.load(open(sys.argv[2]))
FPS = list(B.GetFootprints())          # één keer ophalen: later opnieuw opvragen geeft kale SWIG-objecten
FPMAP = {f.GetReference(): f for f in FPS}
mm = lambda p: (pcbnew.ToMM(p.x), pcbnew.ToMM(p.y))
V = lambda q: pcbnew.VECTOR2I(pcbnew.FromMM(q[0]), pcbnew.FromMM(q[1]))
SILK = {pcbnew.F_SilkS: pcbnew.F_Cu, pcbnew.B_SilkS: pcbnew.B_Cu}

# welke voetafdrukken/vormen worden genoemd
noemd = []
for x in d['violations']:
    if not x['type'].startswith('silk'): continue
    for it in x['items']:
        dsc = it['description']
        if ' of ' in dsc and 'Silkscreen' in dsc:
            soort = dsc.split(' of ')[0]; ref = dsc.split(' of ')[1].split(' on ')[0]
            noemd.append((ref, soort, (it['pos']['x'], it['pos']['y']), x['type']))
refs = sorted(set(r for r, *_ in noemd))
print('voetafdrukken:', refs)

def shape_geom(s):
    w = pcbnew.ToMM(s.GetWidth()) if s.GetWidth() > 0 else 0.12
    st = s.GetShape()
    if st == pcbnew.SHAPE_T_SEGMENT: return [[mm(s.GetStart()), mm(s.GetEnd())]], None, w
    if st == pcbnew.SHAPE_T_RECTANGLE:
        x0, y0 = mm(s.GetStart()); x1, y1 = mm(s.GetEnd()); pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
        return [pts], (Polygon(pts) if s.IsSolidFill() else None), w
    if st == pcbnew.SHAPE_T_POLY:
        ps = s.GetPolyShape(); o = ps.Outline(0); pts = [mm(o.CPoint(i)) for i in range(o.PointCount())]
        return [pts + [pts[0]]], (Polygon(pts) if s.IsSolidFill() else None), w
    if st == pcbnew.SHAPE_T_CIRCLE:
        c = mm(s.GetCenter()); r = pcbnew.ToMM(s.GetRadius())
        return None, Point(c).buffer(r + w / 2), w
    return None, None, w

def copper(ly_cu):
    """pads op deze koperlaag als (gedraaide) rechthoek"""
    gs = []
    for f in FPS:
        for p in f.Pads():
            if not p.IsOnLayer(ly_cu): continue
            try: sz = p.GetSize(ly_cu)
            except TypeError: sz = p.GetSize()
            w, h = pcbnew.ToMM(sz.x), pcbnew.ToMM(sz.y)
            g = Polygon([(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)])
            g = affinity.rotate(g, -p.GetOrientationDegrees(), origin=(0, 0))
            gs.append(affinity.translate(g, *mm(p.GetPosition())))
    return unary_union(gs)
def silk_of_others(ly_silk, fp):
    gs = []
    for f in FPS:
        if f.GetReference() == fp.GetReference(): continue
        for s in f.GraphicalItems():
            if s.GetLayer() != ly_silk or not isinstance(s, pcbnew.PCB_SHAPE): continue
            lines, fill, w = shape_geom(s)
            if lines: gs += [LineString(l).buffer(w / 2) for l in lines]
            if fill is not None: gs.append(fill)
    return unary_union(gs)
edge = []
for dr in B.GetDrawings():
    if dr.GetLayer() == pcbnew.Edge_Cuts and isinstance(dr, pcbnew.PCB_SHAPE):
        if dr.GetShape() == pcbnew.SHAPE_T_ARC:
            c = mm(dr.GetCenter()); r = pcbnew.ToMM(dr.GetRadius()); a0 = math.radians(dr.GetArcAngleStart().AsDegrees()); sp = math.radians(dr.GetArcAngle().AsDegrees())
            edge.append(LineString([(c[0] + r * math.cos(a0 + sp * i / 24), c[1] + r * math.sin(a0 + sp * i / 24)) for i in range(25)]))
        elif dr.GetShape() == pcbnew.SHAPE_T_SEGMENT: edge.append(LineString([mm(dr.GetStart()), mm(dr.GetEnd())]))
edge = unary_union(edge)
cu = {k: copper(v) for k, v in SILK.items()}

MARGE = 0.05   # opdruk tot koper en tot andere opdruk
changes = []; weg = []; nieuw = []   # weghalen/toevoegen pas aan het eind (anders raakt pcbnew in de war)
for ref in refs:
    fp = FPMAP[ref]
    for s in list(fp.GraphicalItems()):
        if not isinstance(s, pcbnew.PCB_SHAPE) or s.GetLayer() not in SILK: continue
        lines, fill, w = shape_geom(s)
        own = [n for n in noemd if n[0] == ref]
        # alleen de vormen die de DRC zelf noemt (positie van begin, eind, midden of hoekpunt)
        kp = []
        if lines: kp = [q for l in lines for q in l]
        if s.GetShape() == pcbnew.SHAPE_T_CIRCLE: kp = [mm(s.GetCenter())]
        if not any(math.dist(q, n[2]) < 0.03 for n in own for q in kp): continue
        # alleen vormen die echt in de weg liggen
        keep = cu[s.GetLayer()].buffer(MARGE + w / 2).union(edge.buffer(0.3 + w / 2)).union(silk_of_others(s.GetLayer(), fp).buffer(MARGE + w / 2))
        geom = unary_union([LineString(l).buffer(w / 2) for l in lines]) if lines else fill
        if geom is None or not geom.intersects(keep): continue
        if ref.startswith('TP') and s.GetShape() == pcbnew.SHAPE_T_CIRCLE:
            weg.append((fp, s)); changes.append((ref, 'cirkel weg')); continue
        if fill is not None and (lines is None or s.IsSolidFill()):
            # klein gevuld merk: verschuiven
            done = False
            for dd in [i * 0.05 for i in range(1, 21)]:   # tot 1,0 mm
                for k in range(16):
                    dx, dy = dd * math.cos(k * math.pi / 8), dd * math.sin(k * math.pi / 8)
                    if not affinity.translate(fill, dx, dy).intersects(keep):
                        s.Move(V((dx, dy))); changes.append((ref, 'merk %.2f mm verschoven' % dd)); done = True; break
                if done: break
            if not done: weg.append((fp, s)); changes.append((ref, 'merk weg'))
            continue
        if lines is None:      # open cirkel die niet van een testpunt is
            weg.append((fp, s)); changes.append((ref, 'cirkel weg')); continue
        pieces = []
        for l in lines:
            rest = LineString(l).difference(keep)
            for g in getattr(rest, 'geoms', [rest]):
                if g.is_empty or g.geom_type != 'LineString': continue
                cs = list(g.coords)
                for a, e in zip(cs, cs[1:]):
                    if math.dist(a, e) >= 0.2: pieces.append((a, e))
        weg.append((fp, s)); lay = s.GetLayer()
        for a, e in pieces: nieuw.append((fp, a, e, w, lay))
        changes.append((ref, '%s -> %d lijnstukken' % ({pcbnew.SHAPE_T_SEGMENT: 'lijn', pcbnew.SHAPE_T_RECTANGLE: 'rechthoek', pcbnew.SHAPE_T_POLY: 'omtrek'}.get(s.GetShape(), '?'), len(pieces))))
for fp, s in weg: fp.Remove(s)
for fp, a, e, w, lay in nieuw:
    ns = pcbnew.PCB_SHAPE(fp); ns.SetShape(pcbnew.SHAPE_T_SEGMENT); ns.SetStart(V(a)); ns.SetEnd(V(e))
    ns.SetWidth(pcbnew.FromMM(w)); ns.SetLayer(lay); fp.Add(ns)
for c in changes: print(*c)
pcbnew.SaveBoard(sys.argv[1], B)
