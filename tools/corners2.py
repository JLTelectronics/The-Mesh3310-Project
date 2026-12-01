import sys,math,collections
sys.path.insert(0,'tools')
from kicadlib import Board,CU
from shapely.geometry import Point
from shapely.strtree import STRtree
B=Board(sys.argv[1])
key=lambda p:(round(p[0],3),round(p[1],3))
pl={ly:[p for p in B.pads if ly in p['layers']] for ly in CU}; pt={ly:STRtree([p['g'] for p in pl[ly]]) for ly in CU}
vias=set(key((v['x'],v['y'])) for v in B.vias)
ends=collections.defaultdict(list)
for sg in B.segs:
    ends[(key(sg['a']),sg['ly'])].append((sg,'a')); ends[(key(sg['e']),sg['ly'])].append((sg,'e'))
res=collections.Counter(); lst=[]
for (p,ly),L in ends.items():
    if p in vias: continue
    inpad=any(pl[ly][k]['g'].buffer(0.01).contains(Point(p)) for k in pt[ly].query(Point(p)))
    for i in range(len(L)):
        for j in range(i+1,len(L)):
            (s1,k1),(s2,k2)=L[i],L[j]
            if s1['n']!=s2['n']: continue
            q1=s1['e'] if k1=='a' else s1['a']; q2=s2['e'] if k2=='a' else s2['a']
            v0=(q1[0]-p[0],q1[1]-p[1]); v1=(q2[0]-p[0],q2[1]-p[1]); n0,n1=math.hypot(*v0),math.hypot(*v1)
            if n0<1e-6 or n1<1e-6: continue
            ang=math.degrees(math.acos(max(-1,min(1,(v0[0]*v1[0]+v0[1]*v1[1])/(n0*n1)))))
            if ang<88: res[('scherp','in pad' if inpad else 'BUITEN pad')]+=1; lst.append((inpad,round(ang),s1['n'],ly,p))
            elif ang<92: res[('90','in pad' if inpad else 'BUITEN pad')]+=1; lst.append((inpad,90,s1['n'],ly,p))
print(dict(res))
for x in sorted(lst):
    if not x[0]: print(x)
