"""Eenmalig (03-12-2026): vier lelijke plekken op B.Cu netjes (VSYS bij U9 en bij FB1/U3, VBUS-knikje onder BT2, CHG bij X4)."""
import sys, math, pcbnew
B = pcbnew.LoadBoard(sys.argv[1])
mm = lambda p: (round(pcbnew.ToMM(p.x), 3), round(pcbnew.ToMM(p.y), 3))
V = lambda q: pcbnew.VECTOR2I(pcbnew.FromMM(q[0]), pcbnew.FromMM(q[1]))
uid = lambda o: o.m_Uuid.AsString()
weg = set(); nieuw = []
def find(n, a, e, ly='B.Cu'):
    for t in B.GetTracks():
        if t.Type() == pcbnew.PCB_TRACE_T and t.GetNetname() == n and t.GetLayerName() == ly:
            s, f = mm(t.GetStart()), mm(t.GetEnd())
            if (math.dist(s, a) < 2e-3 and math.dist(f, e) < 2e-3) or (math.dist(s, e) < 2e-3 and math.dist(f, a) < 2e-3): return t
    raise SystemExit('niet gevonden %s %s %s' % (n, a, e))
def rm(n, *pairs):
    for a, e in pairs: weg.add(uid(find(n, a, e)))
def add(n, pts, w, ly=pcbnew.B_Cu): nieuw.append((n, pts, w, ly))
# 1. VSYS bij U9: één knooppunt onder de via, geen dubbele stukjes en geen 0,1 mm-verspringing
rm('VSYS', ((127.885, 84.215), (127.885, 83.605)), ((127.4, 84.7), (127.885, 84.215)), ((127.3, 87.2), (127.3, 84.7)))
add('VSYS', [(127.885, 84.285), (127.3, 84.87), (127.3, 87.2)], 0.4)
# 2. VSYS bij FB1/U3: recht naar de verplaatste via van U3.11
rm('VSYS', ((123.221, 79.122), (124.065, 79.122)), ((124.248, 79.5), (124.065, 79.122)), ((124.248, 79.5), (124.248, 79.272)),
   ((124.1, 79.5), (124.248, 79.353)), ((124.248, 79.353), (124.248, 79.272)))
add('VSYS', [(123.221, 79.122), (124.098, 79.122), (124.248, 79.272)], 0.4)
# 3. VBUS onder BT2: knikje van 0,1 mm weg, via 0,1 mm naar rechts (spoor recht door)
for t in B.GetTracks():
    if t.Type() == pcbnew.PCB_VIA_T and t.GetNetname() == 'VBUS' and math.dist(mm(t.GetPosition()), (148.325, 95.175)) < 2e-3:
        t.SetPosition(V((148.425, 95.175)))
for t in B.GetTracks():
    if t.Type() == pcbnew.PCB_TRACE_T and t.GetNetname() == 'VBUS':
        if math.dist(mm(t.GetStart()), (148.325, 95.175)) < 2e-3: t.SetStart(V((148.425, 95.175)))
        if math.dist(mm(t.GetEnd()), (148.325, 95.175)) < 2e-3: t.SetEnd(V((148.425, 95.175)))
rm('VBUS', ((148.425, 86.275), (148.425, 93.775)), ((148.425, 93.775), (148.325, 93.875)), ((148.325, 93.875), (148.425, 95.175)))
add('VBUS', [(148.425, 86.275), (148.425, 95.175)], 0.3)
# 4. CHG bij X4: recht omlaag vanaf de via, horizontaal, onder het eind van LORA_RF_SW1 door, 45° de via in
rm('/P0.05_~{CHG}', ((144.675, 73.625), (144.425, 73.875)), ((144.425, 73.875), (144.425, 74.275)), ((144.425, 74.275), (144.725, 74.575)),
   ((144.675, 72.825), (144.675, 73.625)), ((144.8, 74.58), (148.75, 74.6)),
   ((149.15, 75.0), (149.5, 75.0)), ((149.5, 75.0), (149.6, 74.9)), ((149.6, 74.9), (149.65, 74.9)), ((149.65, 74.9), (149.8, 74.75)),
   ((149.849, 74.81), (149.8, 74.75)), ((149.849, 74.81), (149.84, 74.81)), ((149.84, 74.81), (149.701, 74.95)),
   ((148.75, 74.6), (149.15, 75.0)))
add('/P0.05_~{CHG}', [(144.675, 72.825), (144.675, 74.6)], 0.2)
add('/P0.05_~{CHG}', [(144.675, 74.6), (148.75, 74.6)], 0.15)
add('/P0.05_~{CHG}', [(148.75, 74.6), (149.15, 75.0), (149.55, 75.0), (149.74, 74.81), (149.849, 74.81)], 0.15)   # tussen de via's van LORA_RF_SW1 en DSP_D/C door, één 45°-knik
for t in list(B.GetTracks()):
    if uid(t) in weg: B.Remove(t)
for n, pts, w, ly in nieuw:
    for a, e in zip(pts, pts[1:]):
        t = pcbnew.PCB_TRACK(B); t.SetStart(V(a)); t.SetEnd(V(e)); t.SetWidth(pcbnew.FromMM(w)); t.SetLayer(ly); t.SetNet(B.FindNet(n)); B.Add(t)
pcbnew.SaveBoard(sys.argv[1], B); print('klaar', len(weg), 'weg', sum(len(p) - 1 for _, p, _, _ in nieuw), 'nieuw')
