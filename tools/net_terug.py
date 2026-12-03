"""Eén net terugzetten naar de routing uit een ander bord (bv. main). gebruik: /usr/bin/python3 net_terug.py bron.kicad_pcb doel.kicad_pcb netnaam [laag]"""
import sys, pcbnew
src, dst, net = sys.argv[1], sys.argv[2], sys.argv[3]
LAAG = sys.argv[4] if len(sys.argv) > 4 else None   # optioneel: alleen sporen op deze laag (bv. In2.Cu), geen via's
S = pcbnew.LoadBoard(src)
# eerst als gewone getallen bewaren: met twee borden tegelijk open raakt pcbnew in de war
items = []
for t in S.GetTracks():
    if t.GetNetname() != net: continue
    if LAAG and (t.Type() != pcbnew.PCB_TRACE_T or S.GetLayerName(t.GetLayer()) != LAAG): continue
    if t.Type() == pcbnew.PCB_VIA_T: items.append(('via', t.GetPosition().x, t.GetPosition().y, t.GetWidth(pcbnew.F_Cu), t.GetDrill()))
    elif t.Type() == pcbnew.PCB_TRACE_T: items.append(('trk', t.GetStart().x, t.GetStart().y, t.GetEnd().x, t.GetEnd().y, t.GetWidth(), S.GetLayerName(t.GetLayer())))
    else: raise SystemExit('boog in %s: niet ondersteund' % net)
del S
B = pcbnew.LoadBoard(dst)
uid = lambda o: o.m_Uuid.AsString()
weg = [uid(t) for t in B.GetTracks() if t.GetNetname() == net]
for t in list(B.GetTracks()):
    if uid(t) in weg: B.Remove(t)
N = B.FindNet(net); k = 0
V = pcbnew.VECTOR2I
for it in items:
    if it[0] == 'via':
        v = pcbnew.PCB_VIA(B); v.SetPosition(V(it[1], it[2])); v.SetWidth(it[3]); v.SetDrill(it[4])
        v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu); v.SetNet(N); B.Add(v)
    else:
        n = pcbnew.PCB_TRACK(B); n.SetStart(V(it[1], it[2])); n.SetEnd(V(it[3], it[4])); n.SetWidth(it[5]); n.SetLayer(B.GetLayerID(it[6])); n.SetNet(N); B.Add(n)
    k += 1
pcbnew.SaveBoard(dst, B); print(net, len(weg), 'weg,', k, 'terug')
