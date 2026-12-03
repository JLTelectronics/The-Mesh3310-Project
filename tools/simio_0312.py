"""Eenmalig (03-12-2026): SIM_IO bij U6 (eSIM, F.Cu) en de B.Cu-aansluiting bij de via op 135,425/71,425 netjes:
- B.Cu: recht naar de via in plaats van twee stukken die elkaar alleen overlappen;
- F.Cu: via -> 45° naar een knooppunt 0,9 mm boven pad 3 -> recht de pad in; vanaf het knooppunt horizontaal (0,55 mm
  boven de pads 2 en 1 in plaats van er vlak langs) en met een 45°-hoek omlaag naar de bestaande route."""
import sys, math, pcbnew
B = pcbnew.LoadBoard(sys.argv[1])
mm = lambda p: (round(pcbnew.ToMM(p.x), 3), round(pcbnew.ToMM(p.y), 3))
V = lambda q: pcbnew.VECTOR2I(pcbnew.FromMM(q[0]), pcbnew.FromMM(q[1]))
N = '/GSM/SIM_IO'
weg_paren = {('B.Cu', (134.708, 71.833), (131.201, 71.833)), ('B.Cu', (134.925, 72.05), (134.708, 71.833)), ('B.Cu', (135.425, 71.425), (134.862, 71.988)),
             ('F.Cu', (137.875, 72.975), (136.325, 71.425)), ('F.Cu', (140.425, 72.775), (138.075, 72.775)), ('F.Cu', (138.075, 72.775), (137.485, 73.365)),
             ('F.Cu', (137.485, 73.365), (137.485, 73.488)), ('F.Cu', (140.625, 72.975), (140.425, 72.775)), ('F.Cu', (140.625, 74.225), (140.625, 72.975))}
key = lambda ly, a, e: (ly, frozenset((a, e)))
want = {key(ly, a, e) for ly, a, e in weg_paren}
weg = [t.m_Uuid.AsString() for t in B.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T and t.GetNetname() == N and key(t.GetLayerName(), mm(t.GetStart()), mm(t.GetEnd())) in want]
assert len(weg) == len(weg_paren), (len(weg), len(weg_paren))
for t in list(B.GetTracks()):
    if t.m_Uuid.AsString() in weg: B.Remove(t)
J = (137.485, 72.585)
nieuw = [(pcbnew.B_Cu, [(131.201, 71.833), (135.017, 71.833), (135.425, 71.425)]),
         (pcbnew.F_Cu, [(136.325, 71.425), J, (137.485, 73.488)]),
         (pcbnew.F_Cu, [J, (140.425, 72.585), (140.625, 72.785), (140.625, 74.225)])]
for ly, pts in nieuw:
    for a, e in zip(pts, pts[1:]):
        t = pcbnew.PCB_TRACK(B); t.SetStart(V(a)); t.SetEnd(V(e)); t.SetWidth(pcbnew.FromMM(0.2)); t.SetLayer(ly); t.SetNet(B.FindNet(N)); B.Add(t)
pcbnew.SaveBoard(sys.argv[1], B); print('SIM_IO: %d weg, nieuw %d' % (len(weg), sum(len(p) - 1 for _, p in nieuw)))
