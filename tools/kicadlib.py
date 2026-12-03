"""Kleine KiCad-9-bordbibliotheek: inlezen, afstand controleren, vulling bijsnijden, wegschrijven.
Alle wijzigingen gaan via Board.edit(...) en Board.save(); de opgeslagen zonevulling wordt alleen
ingekort (nooit gegroeid), zodat hij geldig blijft zonder hervullen."""
import re, math, json, uuid, fnmatch, collections
from shapely.geometry import Point, LineString, Polygon, box
from shapely.ops import unary_union
from shapely import affinity
from shapely.strtree import STRtree

CU = ['F.Cu', 'In1.Cu', 'In2.Cu', 'B.Cu']
RF = {'LORA-RF', 'LTE-RF', 'BT-RF', 'BT-ANT'}

def seg_geom(a, e, w):
    return (LineString([a, e]) if tuple(a) != tuple(e) else Point(a)).buffer(w / 2, 16)

def fracture(poly):
    outer = list(poly.exterior.coords)[:-1]
    hl = [list(h.coords)[:-1] for h in poly.interiors]
    hl.sort(key=lambda h: -max(p[0] for p in h))
    ring = outer[:]
    for h in hl:
        i = max(range(len(h)), key=lambda j: h[j][0]); P = h[i]
        best = None; n = len(ring)
        for j in range(n):
            a = ring[j]; b = ring[(j + 1) % n]
            if (a[1] > P[1]) == (b[1] > P[1]): continue
            x = a[0] + (P[1] - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
            if x >= P[0] - 1e-9 and (best is None or x < best[0]): best = (x, j)
        x, j = best; I = (x, P[1])
        ring = ring[:j + 1] + [I] + h[i:] + h[:i] + [h[i]] + [I] + ring[j + 1:]
    return ring

def poly_block(ly, ring):
    toks = ['(xy %.6f %.6f)' % (x, y) for x, y in ring]
    lines = ['\t\t\t\t' + ' '.join(toks[i:i + 4]) for i in range(0, len(toks), 4)]
    return '\n\t\t(filled_polygon\n\t\t\t(layer "%s")\n\t\t\t(pts\n%s\n\t\t\t)\n\t\t)' % (ly, '\n'.join(lines))


def _arcpts(a, m, e, n=12):
    (x1, y1), (x2, y2), (x3, y3) = a, m, e
    D = 2 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    if abs(D) < 1e-12: return [a, e]
    ux = ((x1*x1 + y1*y1) * (y2 - y3) + (x2*x2 + y2*y2) * (y3 - y1) + (x3*x3 + y3*y3) * (y1 - y2)) / D
    uy = ((x1*x1 + y1*y1) * (x3 - x2) + (x2*x2 + y2*y2) * (x1 - x3) + (x3*x3 + y3*y3) * (x2 - x1)) / D
    r = math.hypot(x1 - ux, y1 - uy)
    t1 = math.atan2(y1 - uy, x1 - ux); t2 = math.atan2(y2 - uy, x2 - ux); t3 = math.atan2(y3 - uy, x3 - ux)
    def norm(t): return (t - t1) % (2 * math.pi)
    ccw = norm(t2) < norm(t3)
    span = norm(t3) if ccw else -((t1 - t3) % (2 * math.pi))
    return [(ux + r * math.cos(t1 + span * i / n), uy + r * math.sin(t1 + span * i / n)) for i in range(n + 1)]

def shape_geom(kind, body, filled_default=False):
    """kind: gr_/fp_ + line|arc|circle|rect|poly ; body: tekst. Geeft (outline LineString-achtig, gevulde geometrie of None)"""
    g = lambda k: tuple(map(float, re.search(r'\(%s ([-\d.]+) ([-\d.]+)\)' % k, body).groups()))
    wm = re.search(r'\(width ([\d.]+)\)', body) or re.search(r'\(stroke\s*\(width ([\d.]+)\)', body)
    w = float(wm.group(1)) if wm else 0
    fill = bool(re.search(r'\(fill (yes|solid)\)', body)) or filled_default
    k = kind.split('_')[1]
    if k == 'line': line = LineString([g('start'), g('end')]); return line, line.buffer(max(w, 1e-4) / 2)
    if k == 'arc': line = LineString(_arcpts(g('start'), g('mid'), g('end'))); return line, line.buffer(max(w, 1e-4) / 2)
    if k == 'circle':
        c = g('center'); e = g('end'); r = math.dist(c, e); circ = Point(c).buffer(r, 64)
        return circ.exterior, (circ.buffer(w / 2) if fill else circ.exterior.buffer(max(w, 1e-4) / 2))
    if k == 'rect':
        a = g('start'); e = g('end'); bx = box(min(a[0], e[0]), min(a[1], e[1]), max(a[0], e[0]), max(a[1], e[1]))
        return bx.exterior, (bx.buffer(w / 2) if fill else bx.exterior.buffer(max(w, 1e-4) / 2))
    if k == 'poly':
        pts = []
        ptsb = re.search(r'\(pts(.*)', body, re.S).group(1)
        for m in re.finditer(r'\(xy ([-\d.]+) ([-\d.]+)\)|\(arc\s*\(start ([-\d.]+) ([-\d.]+)\)\s*\(mid ([-\d.]+) ([-\d.]+)\)\s*\(end ([-\d.]+) ([-\d.]+)\)\s*\)', ptsb):
            if m.group(1): pts.append((float(m.group(1)), float(m.group(2))))
            else: pts += _arcpts((float(m.group(3)), float(m.group(4))), (float(m.group(5)), float(m.group(6))), (float(m.group(7)), float(m.group(8))))
        if len(pts) < 3: return None, None
        pg = Polygon(pts).buffer(0)
        return pg.exterior if pg.geom_type == 'Polygon' else LineString(pts), (pg.buffer(w / 2) if fill else LineString(pts + [pts[0]]).buffer(max(w, 1e-4) / 2))
    return None, None

class Board:
    def __init__(self, path):
        self.path = path
        s = self.s = open(path, encoding='utf-8').read()
        pro = json.load(open(path.replace('.kicad_pcb', '.kicad_pro')))
        self.nets = {m.group(1): m.group(2) for m in re.finditer(r'^\t\(net (\d+) "([^"]*)"\)', s, re.M)}
        self.netid = {v: k for k, v in self.nets.items()}
        self.v10 = not self.nets     # KiCad 10: (net "naam") in plaats van (net nummer)
        self.ncl = {c['name']: c['clearance'] for c in pro['net_settings']['classes']}
        self.assign = pro['net_settings'].get('netclass_assignments', {})
        self.pats = pro['net_settings'].get('netclass_patterns', [])
        self._parse()
        self.repl = []          # (start, end, text)
        self.add = []           # texts to insert before first segment
        self.cuts = collections.defaultdict(list)
        self.removed = set()
        self.added = collections.defaultdict(list)

    # ---------- nets ----------
    def nclass(self, n):
        if n in self.assign: return self.assign[n][0]
        for p in self.pats:
            # KiCad-patronen zijn jokertekens of reguliere expressies (bv. '/.*(USB)_D[+-]')
            if fnmatch.fnmatch(n or '', p['pattern']): return p['netclass']
            try:
                if re.fullmatch(p['pattern'], n or ''): return p['netclass']
            except re.error: pass
        return 'Default'
    def clr(self, a, b):
        return max(self.ncl.get(self.nclass(a), 0.127), self.ncl.get(self.nclass(b), 0.127))
    def netof(self, b):
        m = re.search(r'\(net (?:\d+ )?"([^"]*)"\)', b)
        if m: return m.group(1)
        m = re.search(r'\(net (\d+)\)', b)
        return self.nets.get(m.group(1)) if m else None

    # ---------- parse ----------
    def _parse(self):
        s = self.s
        self.segs = []
        for m in re.finditer(r'\n\t\(segment\n(.*?)\n\t\)', s, re.S):
            b = m.group(1)
            self.segs.append(dict(id=len(self.segs), span=m.span(), txt=m.group(0),
                a=tuple(map(float, re.search(r'\(start ([-\d.]+) ([-\d.]+)\)', b).groups())),
                e=tuple(map(float, re.search(r'\(end ([-\d.]+) ([-\d.]+)\)', b).groups())),
                w=float(re.search(r'\(width ([\d.]+)\)', b).group(1)),
                ly=re.search(r'\(layer "([^"]+)"\)', b).group(1), n=self.netof(b)))
        self.arcs = []
        for m in re.finditer(r'\n\t\(arc\n(.*?)\n\t\)', s, re.S):
            b = m.group(1)
            pts = [tuple(map(float, re.search(r'\(%s ([-\d.]+) ([-\d.]+)\)' % k, b).groups())) for k in ('start', 'mid', 'end')]
            self.arcs.append(dict(pts=pts, w=float(re.search(r'\(width ([\d.]+)\)', b).group(1)),
                                  ly=re.search(r'\(layer "([^"]+)"\)', b).group(1), n=self.netof(b)))
        self.vias = []
        for m in re.finditer(r'\n\t\(via\n(.*?)\n\t\)', s, re.S):
            b = m.group(1); x, y = map(float, re.search(r'\(at ([-\d.]+) ([-\d.]+)\)', b).groups())
            self.vias.append(dict(id=len(self.vias), span=m.span(), txt=m.group(0), x=x, y=y,
                sz=float(re.search(r'\(size ([\d.]+)\)', b).group(1)), dr=float(re.search(r'\(drill ([\d.]+)\)', b).group(1)), n=self.netof(b)))
        self.pads = []; self.holes = []; edges = []; self.fps = {}
        for fm in re.finditer(r'\n\t\(footprint "([^"]+)"(.*?)\n\t\)', s, re.S):
            lib = fm.group(1).split(':')[-1]; b = fm.group(2)
            at = re.search(r'\n\t\t\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?\)', b)
            ref = re.search(r'\(property "Reference" "([^"]+)"', b).group(1)
            fx, fy = float(at[1]), float(at[2]); r = math.radians(float(at[3] or 0))
            self.fps[ref] = dict(span=fm.span(), x=fx, y=fy, rot=float(at[3] or 0), lib=lib)
            tr = lambda px, py: (fx + px * math.cos(r) + py * math.sin(r), fy - px * math.sin(r) + py * math.cos(r))
            for gm in re.finditer(r'\((fp_line|fp_arc|fp_circle|fp_rect|fp_poly)\b(.*?)\n\t\t\)', b, re.S):
                if '"Edge.Cuts"' in gm.group(2):
                    ol, _ = shape_geom(gm.group(1), gm.group(2))
                    if ol is not None: edges.append(affinity.translate(affinity.rotate(ol, -math.degrees(r), origin=(0, 0)), fx, fy))
            for pm in re.finditer(r'\(pad "([^"]*)" (\w+) (\w+)(.*?)\n\t\t\)', b, re.S):
                pb = pm.group(4); lys = re.search(r'\(layers ([^)]*)\)', pb).group(1)
                pa = re.search(r'\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?', pb); sz = re.search(r'\(size ([\d.]+) ([\d.]+)\)', pb)
                x, y = tr(float(pa[1]), float(pa[2])); prot = float(pa[3] or 0); w, h = float(sz[1]), float(sz[2])
                shape = pm.group(3)
                if shape == 'circle': g = Point(0, 0).buffer(w / 2, 32)
                elif shape == 'oval':
                    g = (LineString([(-(w - h) / 2, 0), ((w - h) / 2, 0)]).buffer(h / 2) if w >= h else LineString([(0, -(h - w) / 2), (0, (h - w) / 2)]).buffer(w / 2))
                else: g = box(-w / 2, -h / 2, w / 2, h / 2)
                if shape == 'custom':
                    pr = re.search(r'\(primitives(.*)', pb, re.S)
                    parts = [g]
                    if pr:
                        for prm in re.finditer(r'\((gr_(?:line|arc|circle|rect|poly))\b(.*?)\n\t\t\t\t\)', pr.group(1), re.S):
                            _, fg = shape_geom(prm.group(1), prm.group(2), filled_default=False)
                            if fg is not None: parts.append(fg)
                    g = unary_union(parts)
                g = affinity.translate(affinity.rotate(g, -prot, origin=(0, 0)), x, y)
                layers = [l for l in CU if l in lys or '*.Cu' in lys]
                n = self.netof(pb)
                self.pads.append(dict(ref=ref, pn=pm.group(1), lib=lib, g=g, c=(x, y), w=w, h=h, rot=prot, n=n, layers=layers,
                                      paste='Paste' in lys, kind=pm.group(2), fc=(fx, fy)))
                dm = re.search(r'\(drill ([\d.]+)', pb)
                if dm: self.holes.append((Point(x, y).buffer(float(dm.group(1)) / 2), n, ('pad', len(self.pads) - 1)))
        for m in re.finditer(r'\n\t\((gr_(?:line|arc|rect|poly|circle))\b(.*?)\n\t\)', s, re.S):
            if '"Edge.Cuts"' in m.group(2):
                ol, _ = shape_geom(m.group(1), m.group(2))
                if ol is not None: edges.append(ol)
        self.edge = unary_union(edges)
        for v in self.vias: self.holes.append((Point(v['x'], v['y']).buffer(v['dr'] / 2), v['n'], ('via', v['id'])))
        self.zones = []
        for m in re.finditer(r'\n\t\(zone\b(.*?)\n\t\)', s, re.S):
            b = m.group(1); n = self.netof(b)
            zc = re.search(r'\(connect_pads[^)]*?\(clearance ([\d.]+)\)', b); zc = float(zc.group(1)) if zc else 0.2
            fills = []
            for fp in re.finditer(r'\n\t\t\(filled_polygon\n\t\t\t\(layer "([^"]+)"\)\n\t\t\t\(pts(.*?)\n\t\t\t\)\n\t\t\)', b, re.S):
                pts = [(float(x), float(y)) for x, y in re.findall(r'\(xy ([-\d.]+) ([-\d.]+)\)', fp.group(2))]
                if len(pts) > 2:
                    fills.append(dict(ly=fp.group(1), span=(m.start(1) + fp.start(), m.start(1) + fp.end()), geom=Polygon(pts).buffer(0)))
            self.zones.append(dict(n=n, zc=zc, fills=fills))
        self.items = collections.defaultdict(list)
        for sg in self.segs: self.items[sg['ly']].append((seg_geom(sg['a'], sg['e'], sg['w']), sg['n'], ('seg', sg['id'])))
        for ac in self.arcs: self.items[ac['ly']].append((LineString(ac['pts']).buffer(ac['w'] / 2, 16), ac['n'], ('arc',)))
        for v in self.vias:
            for ly in CU: self.items[ly].append((Point(v['x'], v['y']).buffer(v['sz'] / 2, 16), v['n'], ('via', v['id'])))
        for i, p in enumerate(self.pads):
            for ly in p['layers']: self.items[ly].append((p['g'], p['n'], ('pad', i)))
        self.trees = {ly: STRtree([g for g, _, _ in self.items[ly]]) for ly in CU}
        self.holetree = STRtree([g for g, _, _ in self.holes])
        self.zfill = collections.defaultdict(list)
        for zi, z in enumerate(self.zones):
            for fi, f in enumerate(z['fills']): self.zfill[f['ly']].append((f['geom'], z['n'], z['zc'], zi, fi))

    # ---------- checks ----------
    def check(self, ly, g, n, ignore=(), padpad=0.1):
        for k in self.trees[ly].query(g.buffer(0.6)):
            og, on, tag = self.items[ly][k]
            if on == n or tag in self.removed or tag in ignore: continue
            need = self.clr(n, on)
            if tag[0] == 'pad': need = max(need, padpad)
            if g.distance(og) < need - 1e-4: return '%s te dicht bij %s %s (%.3f<%.3f)' % (ly, tag, on, g.distance(og), need)
        for og, on in self.added[ly]:
            if on != n and g.distance(og) < self.clr(n, on) - 1e-4: return '%s te dicht bij nieuw koper %s' % (ly, on)
        if g.distance(self.edge) < 0.3: return 'bordrand'
        return None
    def check_hole_seg(self, g, n, marge=0.205):
        """koper g (spoor) tot gaten van andere netten: minstens 0,2 mm (+ afronding)"""
        for k in self.holetree.query(g.buffer(0.3)):
            hg, hn, tag = self.holes[k]
            if hn != n and tag not in self.removed and g.distance(hg) < marge: return 'gat %s %s' % (tag, hn)
        return None
    def check_hole(self, x, y, dr, n, ignore=()):
        hole = Point(x, y).buffer(dr / 2, 16)
        for k in self.holetree.query(hole.buffer(0.5)):
            hg, hn, tag = self.holes[k]
            if tag in self.removed or tag in ignore: continue
            if hole.distance(hg) < 0.2: return 'gat-gat %s' % (tag,)
        for ly in CU:
            for k in self.trees[ly].query(hole.buffer(0.5)):
                og, on, tag = self.items[ly][k]
                if on == n or tag in self.removed or tag in ignore: continue
                if hole.distance(og) < 0.2: return 'gat-koper %s %s' % (ly, tag)
        return None

    # ---------- edits ----------
    def zone_cut(self, ly, g, n):
        for zg, zn, zc, zi, fi in self.zfill[ly]:
            if zn == n: continue
            need = max(zc, self.clr(n, zn))
            if self.nclass(n) in RF: need = max(need, 0.3)
            if zg.distance(g) < need - 1e-4: self.cuts[(zi, fi)].append(g.buffer(need + 0.002, 16))
    def add_copper(self, ly, g, n):
        self.added[ly].append((g, n)); self.zone_cut(ly, g, n)
    def remove_seg(self, sid):
        sg = self.segs[sid]; self.removed.add(('seg', sid)); self.repl.append((sg['span'][0], sg['span'][1], ''))
    def remove_via(self, vid):
        v = self.vias[vid]; self.removed.add(('via', vid)); self.repl.append((v['span'][0], v['span'][1], ''))
    def netref(self, n): return '"%s"' % n if self.v10 else self.netid[n]
    def new_seg(self, a, e, w, ly, n):
        self.add.append('\n\t(segment\n\t\t(start %g %g)\n\t\t(end %g %g)\n\t\t(width %g)\n\t\t(layer "%s")\n\t\t(net %s)\n\t\t(uuid "%s")\n\t)' % (
            round(a[0], 4), round(a[1], 4), round(e[0], 4), round(e[1], 4), w, ly, self.netref(n), uuid.uuid4()))
        self.add_copper(ly, seg_geom(a, e, w), n)
    def new_via(self, x, y, sz, dr, n):
        self.add.append('\n\t(via\n\t\t(at %g %g)\n\t\t(size %g)\n\t\t(drill %g)\n\t\t(layers "F.Cu" "B.Cu")\n\t\t(net %s)\n\t\t(uuid "%s")\n\t)' % (
            round(x, 4), round(y, 4), sz, dr, self.netref(n), uuid.uuid4()))
        for ly in CU: self.add_copper(ly, Point(x, y).buffer(sz / 2, 16), n)
    def replace_text(self, start, end, text): self.repl.append((start, end, text))

    def save(self, path=None):
        repl = list(self.repl)
        for (zi, fi), cuts in self.cuts.items():
            f = self.zones[zi]['fills'][fi]
            cut = unary_union(cuts); new = f['geom'].difference(cut)
            local = new.intersection(cut.buffer(0.8))
            clean = local.buffer(-0.105, 16).buffer(0.105, 16).intersection(local)
            new = new.difference(local.difference(clean)).buffer(0)
            new = new.buffer(0.0005, join_style=2, mitre_limit=10).buffer(-0.001, join_style=2, mitre_limit=10).buffer(0.0005, join_style=2, mitre_limit=10).simplify(0.0003)
            new = new.intersection(f['geom'].difference(cut)).buffer(0)
            geoms = [g for g in getattr(new, 'geoms', [new]) if g.geom_type == 'Polygon' and g.area > 0.02]
            zn = self.zones[zi]['n']; ly = f['ly']
            def connected(g):
                for kk in self.trees[ly].query(g):
                    og, on, tag = self.items[ly][kk]
                    if on == zn and tag not in self.removed and g.intersects(og): return True
                return any(on == zn and g.intersects(og) for og, on in self.added[ly])
            dropped = [g for g in geoms if not connected(g)]
            geoms = [g for g in geoms if connected(g)]
            self.dropped = getattr(self, 'dropped', 0) + len(dropped)
            repl.append((f['span'][0], f['span'][1], ''.join(poly_block(f['ly'], fracture(g)) for g in geoms)))
        repl.sort(key=lambda r: -r[0])
        out = self.s
        for a, b, t in repl: out = out[:a] + t + out[b:]
        k = out.find('\n\t(segment\n'); out = out[:k] + ''.join(self.add) + out[k:]
        open(path or self.path, 'w', encoding='utf-8').write(out)
        return len(self.cuts)
