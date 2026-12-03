"""Eenmalig (03-12-2026): vier sporen die net over een padmidden heen schoten (R55, C88, C82, C29) recht door het midden."""
import sys, math, pcbnew
B = pcbnew.LoadBoard(sys.argv[1])
mm = lambda p: (round(pcbnew.ToMM(p.x), 3), round(pcbnew.ToMM(p.y), 3))
V = lambda q: pcbnew.VECTOR2I(pcbnew.FromMM(q[0]), pcbnew.FromMM(q[1]))
def find(n, a, e):
    for t in B.GetTracks():
        if t.Type() == pcbnew.PCB_TRACE_T and t.GetNetname() == n and t.GetLayerName() == 'F.Cu':
            s, f = mm(t.GetStart()), mm(t.GetEnd())
            if (math.dist(s, a) < 2e-3 and math.dist(f, e) < 2e-3) or (math.dist(s, e) < 2e-3 and math.dist(f, a) < 2e-3): return t
    raise SystemExit('niet gevonden %s %s %s' % (n, a, e))
weg = []   # pas aan het eind weghalen: Remove tijdens het zoeken laat pcbnew crashen
def setpts(t, a, e): t.SetStart(V(a)); t.SetEnd(V(e))
# R55.2 (SWDCLK): 45°-stuk iets korter, dan horizontaal precies door het padmidden (157,528/78,24)
setpts(find('/SWDCLK', (156.55, 78.26), (156.228, 77.938)), (156.228, 77.938), (156.53, 78.24))
setpts(find('/SWDCLK', (157.503, 78.26), (156.55, 78.26)), (156.53, 78.24), (157.528, 78.24))
weg.append(find('/SWDCLK', (157.559, 78.204), (157.503, 78.26)))
# C88.1 (ANT1-FEED): drie stukjes -> één recht stuk ANT1.1 -> L19.2 (x 131,955, door C88.1)
setpts(find('Net-(ANT1-FEED)', (131.95, 49.953), (131.95, 52.02)), (131.955, 49.953), (131.955, 52.86))
weg.append(find('Net-(ANT1-FEED)', (131.95, 52.02), (131.955, 52.085))); weg.append(find('Net-(ANT1-FEED)', (131.955, 52.86), (131.955, 52.085)))
# C82.1 (LoRa-match): drie collineaire stukjes -> één stuk
setpts(find('Net-(C81-Pad2)', (146.105, 56.93), (145.36, 56.93)), (146.105, 56.93), (144.55, 56.93))
weg.append(find('Net-(C81-Pad2)', (145.36, 56.93), (145.28, 56.93))); weg.append(find('Net-(C81-Pad2)', (145.28, 56.93), (144.55, 56.93)))
# C29.1 (XC2): overbodig stukje dat binnen het doorlopende spoor ligt
weg.append(find('XC2', (156.706, 70.32), (156.706, 70.554)))
for t in weg: B.Remove(t)
pcbnew.SaveBoard(sys.argv[1], B); print('klaar')
