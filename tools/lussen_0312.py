"""Eenmalig (03-12-2026): drie dubbele verbindingen pad->via weg (VDD_9151 bij C28, PWR_EN bij R12, VSYS bij U3)."""
import sys, math, pcbnew
B = pcbnew.LoadBoard(sys.argv[1])
mm = lambda p: (round(pcbnew.ToMM(p.x), 3), round(pcbnew.ToMM(p.y), 3))
V = lambda q: pcbnew.VECTOR2I(pcbnew.FromMM(q[0]), pcbnew.FromMM(q[1]))
def find(n, ly, a, e):
    for t in B.GetTracks():
        if t.Type() == pcbnew.PCB_TRACE_T and t.GetNetname() == n and t.GetLayerName() == ly:
            s, f = mm(t.GetStart()), mm(t.GetEnd())
            if (math.dist(s, a) < 2e-3 and math.dist(f, e) < 2e-3) or (math.dist(s, e) < 2e-3 and math.dist(f, a) < 2e-3): return t
    raise SystemExit('niet gevonden %s %s %s %s' % (n, ly, a, e))
weg = [('/GSM/VDD_9151', 'F.Cu', (131.9, 77.954), (131.2, 78.654)), ('/GSM/VDD_9151', 'F.Cu', (131.2, 78.654), (131.2, 78.75)),
       ('PWR_EN', 'F.Cu', (127.45, 77.75), (127.1, 77.4)), ('PWR_EN', 'F.Cu', (127.1, 77.4), (127.07, 77.4)),
       ('PWR_EN', 'In2.Cu', (127.376, 77.824), (127.494, 77.824)),
       ('VSYS', 'F.Cu', (124.397, 79.73), (124.5, 79.8)), ('VSYS', 'F.Cu', (124.397, 79.73), (124.397, 80.022))]
ts = [find(*w) for w in weg]
t = find('PWR_EN', 'B.Cu', (128.475, 78.825), (127.625, 77.975))   # B.Cu-spoor eindigde naast de via: op 45° doortrekken tot in het viamidden
(t.SetEnd if mm(t.GetEnd()) == (127.625, 77.975) else t.SetStart)(V((127.484, 77.834)))
for x in ts: B.Remove(x)
pcbnew.SaveBoard(sys.argv[1], B); print('klaar', len(ts), 'weg')
