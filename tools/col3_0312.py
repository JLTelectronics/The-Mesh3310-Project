"""Eenmalig (03-12-2026): P0.19_COL_3 langs Q5/Q6 (F.Cu) recht in plaats van 4 zigzagjes; 0,127 mm breed (past tussen de
pads van Q5 en de +3V3-pad)."""
import sys, math, pcbnew
B = pcbnew.LoadBoard(sys.argv[1])
mm = lambda p: (round(pcbnew.ToMM(p.x), 3), round(pcbnew.ToMM(p.y), 3))
V = lambda q: pcbnew.VECTOR2I(pcbnew.FromMM(q[0]), pcbnew.FromMM(q[1]))
oud = [(126.49, 117.396), (127.495, 118.401), (127.495, 119.271), (127.378, 119.388), (127.378, 120.349), (127.52, 120.492),
       (127.52, 121.852), (127.423, 121.949), (127.423, 122.835), (127.77, 123.182), (127.77, 123.89)]
x = 127.455; d = x - 126.49
nieuw = [(126.49, 117.396), (x, round(117.396 + d, 3)), (x, round(123.89 - (127.77 - x), 3)), (127.77, 123.89)]
paren = set(frozenset((a, e)) for a, e in zip(oud, oud[1:]))
weg = [t.m_Uuid.AsString() for t in B.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T and t.GetNetname() == 'P0.19_COL_3'
       and t.GetLayerName() == 'F.Cu' and frozenset((mm(t.GetStart()), mm(t.GetEnd()))) in paren]
assert len(weg) == 10, weg
for t in list(B.GetTracks()):
    if t.m_Uuid.AsString() in weg: B.Remove(t)
for a, e in zip(nieuw, nieuw[1:]):
    t = pcbnew.PCB_TRACK(B); t.SetStart(V(a)); t.SetEnd(V(e)); t.SetWidth(pcbnew.FromMM(0.127)); t.SetLayer(pcbnew.F_Cu)
    t.SetNet(B.FindNet('P0.19_COL_3')); B.Add(t)
pcbnew.SaveBoard(sys.argv[1], B); print('COL_3: 10 stukken -> 3')
