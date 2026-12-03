"""Eenmalig (03-12-2026), tweede ronde: VSYS-knooppunt bij FB1 (B.Cu)."""
import sys, math, pcbnew
B = pcbnew.LoadBoard(sys.argv[1])
mm = lambda p: (round(pcbnew.ToMM(p.x), 3), round(pcbnew.ToMM(p.y), 3))
V = lambda q: pcbnew.VECTOR2I(pcbnew.FromMM(q[0]), pcbnew.FromMM(q[1]))
uid = lambda o: o.m_Uuid.AsString()
weg = set(); nieuw = []
def find(n, a, e, ly):
    for t in B.GetTracks():
        if t.Type() == pcbnew.PCB_TRACE_T and t.GetNetname() == n and t.GetLayerName() == ly:
            s, f = mm(t.GetStart()), mm(t.GetEnd())
            if (math.dist(s, a) < 2e-3 and math.dist(f, e) < 2e-3) or (math.dist(s, e) < 2e-3 and math.dist(f, a) < 2e-3): return t
    raise SystemExit('niet gevonden %s %s %s' % (n, a, e))
def rm(n, ly, *pairs):
    for a, e in pairs: weg.add(uid(find(n, a, e, ly)))
def add(n, pts, w, ly):
    nieuw.append((n, pts, w, ly))
# VSYS bij FB1: verticale tak, diagonale stam en het stuk naar de U3-via komen samen in één punt (123,08/79,263)
rm('VSYS', 'B.Cu', ((123.08, 77.688), (123.08, 78.981)), ((123.08, 78.981), (123.221, 79.122)), ((121.91, 80.433), (123.221, 79.122)),
   ((123.221, 79.122), (124.098, 79.122)), ((124.098, 79.122), (124.248, 79.272)))
add('VSYS', [(123.08, 77.688), (123.08, 79.263)], 0.3, pcbnew.B_Cu)
add('VSYS', [(121.91, 80.433), (123.08, 79.263), (124.248, 79.263)], 0.4, pcbnew.B_Cu)
# (VBAT op In2: de verspringing halverwege moet blijven, links ligt de PWR_EN-via en bij het begin de VDD_9151-via)
for t in list(B.GetTracks()):
    if uid(t) in weg: B.Remove(t)
for n, pts, w, ly in nieuw:
    for a, e in zip(pts, pts[1:]):
        t = pcbnew.PCB_TRACK(B); t.SetStart(V(a)); t.SetEnd(V(e)); t.SetWidth(pcbnew.FromMM(w)); t.SetLayer(ly); t.SetNet(B.FindNet(n)); B.Add(t)
pcbnew.SaveBoard(sys.argv[1], B); print('klaar', len(weg), 'weg')
