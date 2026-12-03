"""Eenmalig (03-12-2026): +3V3 van U13-AD23 naar C34/C40 en P1.00_SWO onder U13 netjes leggen."""
import sys, math, uuid, pcbnew
B = pcbnew.LoadBoard(sys.argv[1])
mm = lambda p: (round(pcbnew.ToMM(p.x), 3), round(pcbnew.ToMM(p.y), 3))
V = lambda q: pcbnew.VECTOR2I(pcbnew.FromMM(q[0]), pcbnew.FromMM(q[1]))
def find(n, a, e):
    for t in B.GetTracks():
        if t.Type() == pcbnew.PCB_TRACE_T and t.GetNetname() == n and t.GetLayerName() == 'F.Cu':
            s, f = mm(t.GetStart()), mm(t.GetEnd())
            if (math.dist(s, a) < 2e-3 and math.dist(f, e) < 2e-3) or (math.dist(s, e) < 2e-3 and math.dist(f, a) < 2e-3): return t
    raise SystemExit('niet gevonden %s %s %s' % (n, a, e))
net = lambda n: B.FindNet(n)
def add(n, pts, w):
    for a, e in zip(pts, pts[1:]):
        t = pcbnew.PCB_TRACK(B); t.SetStart(V(a)); t.SetEnd(V(e)); t.SetWidth(pcbnew.FromMM(w))
        t.SetLayer(pcbnew.F_Cu); t.SetNet(net(n)); B.Add(t)
weg = [('+3V3', (155.359, 78.574), (155.35, 78.56)), ('+3V3', (155.359, 78.86), (155.359, 78.574)),
       ('+3V3', (155.359, 78.86), (155.26, 78.99)), ('+3V3', (155.26, 78.99), (155.609, 79.339)),
       ('+3V3', (155.609, 79.339), (155.609, 80.24)),
       ('+3V3', (155.74, 80.24), (155.609, 80.24)), ('+3V3', (155.9, 80.4), (155.74, 80.24)),
       ('+3V3', (155.9, 80.4), (156.21, 80.4)), ('+3V3', (156.21, 80.4), (156.42, 80.61)),
       ('/MCU/P1.00_SWO', (154.8, 80.9), (155.3, 81.4)), ('/MCU/P1.00_SWO', (155.419, 81.354), (155.349, 81.424))]
ts = [find(*w) for w in weg]
for t in ts: B.Remove(t)
add('+3V3', [(155.35, 78.56), (155.35, 79.981), (155.609, 80.24)], 0.25)   # AD23 recht omlaag, 45° naar C34.1 (via 155.26/78.99 ligt eronder)
add('+3V3', [(155.609, 80.24), (156.05, 80.24), (156.42, 80.61)], 0.2)    # C34.1 -> C40.1
t = find('/MCU/P1.00_SWO', (155.419, 81.354), (156.355, 81.354)); (t.SetStart if mm(t.GetStart()) == (155.419, 81.354) else t.SetEnd)(V((155.254, 81.354)))
add('/MCU/P1.00_SWO', [(154.8, 80.9), (155.254, 81.354)], 0.1)   # 0,1 zoals de fanout: langs de GND-via van C34
pcbnew.SaveBoard(sys.argv[1], B); print('klaar')
