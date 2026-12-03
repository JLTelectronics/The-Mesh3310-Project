"""Eenmalig (03-12-2026): twee DRC-meldingen na de handmatige wijzigingen.
- VSYS (B.Cu) 0,025 mm omhoog langs de GND-via op 131,87/85,93 (was 0,105 mm afstand, moet 0,127);
- los eindje COL_2 op F.Cu (143,30/125,33 -> 126,11) weg."""
import sys, math, pcbnew
B = pcbnew.LoadBoard(sys.argv[1])
mm = lambda p: (round(pcbnew.ToMM(p.x), 4), round(pcbnew.ToMM(p.y), 4))
V = lambda q: pcbnew.VECTOR2I(pcbnew.FromMM(q[0]), pcbnew.FromMM(q[1]))
T = list(B.GetTracks()); weg = []
def at(t, p): return math.dist(mm(t.GetStart()), p) < 2e-3, math.dist(mm(t.GetEnd()), p) < 2e-3
for t in T:
    if t.Type() != pcbnew.PCB_TRACE_T: continue
    n, ly = t.GetNetname(), t.GetLayerName()
    if n == 'VSYS' and ly == 'B.Cu':
        for p, q in (((129.0, 85.4), (128.975, 85.375)), ((132.8, 85.4), (132.8, 85.375))):
            s_, e_ = at(t, p)
            if s_: t.SetStart(V(q))
            if e_: t.SetEnd(V(q))
    if n == 'P0.17_COL_2' and ly == 'F.Cu' and {mm(t.GetStart()), mm(t.GetEnd())} == {(143.3009, 125.3269), (143.3009, 126.11)}:
        weg.append(t.m_Uuid.AsString())
for t in list(B.GetTracks()):
    if t.m_Uuid.AsString() in weg: B.Remove(t)
pcbnew.SaveBoard(sys.argv[1], B); print('COL_2-eindje weg:', len(weg))
