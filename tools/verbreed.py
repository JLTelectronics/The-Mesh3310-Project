"""Voedingssporen verbreden waar ruimte is.

Per spoorstuk van de gegeven netten: probeer de breedtes uit DOEL (aflopend) die groter zijn dan nu, met als
bovengrens de kleinste maat van een pad waar het stuk in eindigt (een spoor niet breder dan zijn pad). Elke breedte
moet de netklasse-afstand en 0,205 mm tot gaten houden.
gebruik: python verbreed.py bord.kicad_pcb dry|write NET[,NET...]|SIGNAAL [0.4,0.35,0.3,0.25] [uitsluiten.json]
"""
import sys, math
sys.path.insert(0, sys.path[0])
from kicadlib import Board, seg_geom, CU
from shapely.geometry import Point
from shapely.strtree import STRtree
PCB, MODE, NETS = sys.argv[1], sys.argv[2], sys.argv[3].split(',')
DOEL = [float(x) for x in (sys.argv[4] if len(sys.argv) > 4 else '0.4,0.35,0.3,0.25').split(',')]
B = Board(PCB)
import json
key3 = lambda p: (round(p[0], 3), round(p[1], 3))
UIT = set()          # optioneel 5e argument: json met stukken die niet aangeraakt mogen worden ([laag, net, [[x,y],[x,y]]])
if len(sys.argv) > 5:
    for u in json.load(open(sys.argv[5])):
        if u[0] != 'via': UIT.add((u[0], u[1], frozenset(key3(tuple(p)) for p in u[2])))
if NETS == ['SIGNAAL']:   # alle signaalnetten (geen voeding, RF, USB)
    VO = ('GND', 'VSYS', 'VBUS', 'VBAT', '+3V3', 'VDD', 'DEC', 'SIM_VCC', 'VREG', 'U14-L', 'DCC_SW')
    NETS = sorted(set(sg['n'] for sg in B.segs if sg['n'] and not any(k in sg['n'] for k in VO) and B.nclass(sg['n']) not in ('LORA-RF', 'LTE-RF', 'BT-RF', 'BT-ANT', 'USB DIFF') and sg['n'] != 'ANT'))
padlist = {ly: [p for p in B.pads if ly in p['layers']] for ly in CU}
padtree = {ly: STRtree([p['g'] for p in padlist[ly]]) for ly in CU}
report = []
for sg in B.segs:
    if sg['n'] not in NETS or ('seg', sg['id']) in B.removed: continue
    if (sg['ly'], sg['n'], frozenset((key3(sg['a']), key3(sg['e'])))) in UIT: continue
    ly, w = sg['ly'], sg['w']
    cap = 9.9
    for E in (sg['a'], sg['e']):
        for k in padtree[ly].query(Point(E)):
            p = padlist[ly][k]
            if p['g'].buffer(1e-3).contains(Point(E)): cap = min(cap, p['w'], p['h'])
    for wn in DOEL:
        if wn <= w + 1e-6 or wn > cap + 1e-6: continue
        B.removed.add(('seg', sg['id']))
        g = seg_geom(sg['a'], sg['e'], wn)
        bad = B.check(ly, g, sg['n']) or B.check_hole_seg(g, sg['n'])
        B.removed.discard(('seg', sg['id']))
        if bad: continue
        B.remove_seg(sg['id']); B.new_seg(sg['a'], sg['e'], wn, ly, sg['n'])
        report.append((sg['n'], ly, sg['a'], sg['e'], w, wn)); break
for n, ly, a, e, w, wn in report:
    print('%-16s %-6s (%.2f,%.2f)-(%.2f,%.2f) %.2f mm  %.3f -> %.3f' % (n, ly, a[0], a[1], e[0], e[1], math.dist(a, e), w, wn))
print('verbreed', len(report))
if MODE == 'write': print('zones', B.save())
