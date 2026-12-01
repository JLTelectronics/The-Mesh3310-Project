import re,sys,math,collections
from shapely.geometry import Point,box,LineString
from shapely import affinity
s=open(sys.argv[1],encoding='utf-8').read()
nets={m.group(1):m.group(2) for m in re.finditer(r'^\t\(net (\d+) "([^"]*)"\)',s,re.M)}
def netname(b):
    m=re.search(r'\(net (\d+)\)',b)
    if m: return nets.get(m.group(1))
    m=re.search(r'\(net "([^"]*)"\)',b)
    return m.group(1) if m else None
pads=[]
for fm in re.finditer(r'\n\t\(footprint "([^"]+)"(.*?)\n\t\)',s,re.S):
    lib=fm.group(1).split(':')[-1]; b=fm.group(2); at=re.search(r'\n\t\t\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?\)',b)
    ref=re.search(r'\(property "Reference" "([^"]+)"',b).group(1); fx,fy=float(at[1]),float(at[2]); frot=float(at[3] or 0)
    for pm in re.finditer(r'\(pad "([^"]*)" (\w+) (\w+)(.*?)\n\t\t\)',b,re.S):
        pb=pm.group(4); lys=re.search(r'\(layers ([^)]*)\)',pb).group(1)
        nm=re.search(r'\(net (?:\d+ )?"([^"]*)"\)',pb)
        if not nm: continue
        pa=re.search(r'\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?',pb); sz=re.search(r'\(size ([\d.]+) ([\d.]+)\)',pb)
        px,py=float(pa[1]),float(pa[2]); prot=float(pa[3] or 0); r=math.radians(frot)
        x=fx+px*math.cos(r)+py*math.sin(r); y=fy-px*math.sin(r)+py*math.cos(r)
        w,h=float(sz[1]),float(sz[2])
        g=Point(0,0).buffer(w/2) if pm.group(3)=='circle' else box(-w/2,-h/2,w/2,h/2)
        g=affinity.translate(affinity.rotate(g,-prot),x,y)
        layers=[l for l in ('F.Cu','B.Cu','In1.Cu','In2.Cu') if l in lys or '*.Cu' in lys]
        pads.append(dict(ref=ref,pn=pm.group(1),lib=lib,g=g,c=(x,y),w=w,h=h,rot=prot,net=nm.group(1),layers=layers))
res=[]
# punten waar twee stukken van hetzelfde net op dezelfde laag samenkomen zijn knikken, geen spooreinden
import collections
_cnt=collections.Counter()
for m in re.finditer(r'\n\t\(segment\n(.*?)\n\t\)',s,re.S):
    b=m.group(1); ly_=re.search(r'\(layer "([^"]+)"\)',b).group(1); n_=netname(b)
    for k_ in ('start','end'):
        _cnt[(tuple(round(float(v),3) for v in re.search(r'\(%s ([-\d.]+) ([-\d.]+)\)'%k_,b).groups()),ly_,n_)]+=1
for m in re.finditer(r'\n\t\(segment\n(.*?)\n\t\)',s,re.S):
    b=m.group(1)
    a=tuple(map(float,re.search(r'\(start ([-\d.]+) ([-\d.]+)\)',b).groups())); e=tuple(map(float,re.search(r'\(end ([-\d.]+) ([-\d.]+)\)',b).groups()))
    w=float(re.search(r'\(width ([\d.]+)\)',b).group(1)); ly=re.search(r'\(layer "([^"]+)"\)',b).group(1); n=netname(b)
    for p,q in ((a,e),(e,a)):
        if _cnt[((round(p[0],3),round(p[1],3)),ly,n)]>1: continue
        P=Point(p)
        for pd in pads:
            if pd['net']!=n or ly not in pd['layers']: continue
            if not pd['g'].buffer(1e-3).contains(P): continue
            if pd['g'].buffer(-1e-3).contains(Point(q)): continue  # segment entirely in pad
            off=math.dist(p,pd['c'])
            if off<0.02: continue
            # how far is end from center relative to pad size; endpoint on pad edge?
            res.append((pd['ref'],pd['pn'],pd['lib'],ly,n,round(off,3),round(min(pd['w'],pd['h']),3),p))
uniq={}
for r in res: uniq[(r[0],r[1],r[3],r[7])]=r
cnt=collections.Counter(r[2] for r in uniq.values())
print('sporen die niet in het padmidden eindigen:',len(uniq))
for k,v in cnt.most_common(40): print(f'  {v:3d} {k}')
big=[r for r in uniq.values() if r[5]>0.25*r[6]]
print('waarvan duidelijk uit het midden (>25% van padmaat):',len(big))
if len(sys.argv)>2:
    for r in sorted(big): print(r)
