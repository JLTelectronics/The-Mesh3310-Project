import re,sys,math,collections
s=open(sys.argv[1],encoding='utf-8').read()
nets={m.group(1):m.group(2) for m in re.finditer(r'^\t\(net (\d+) "([^"]*)"\)',s,re.M)}
def netname(b):
    m=re.search(r'\(net (\d+)\)',b)
    if m: return nets.get(m.group(1))
    m=re.search(r'\(net "([^"]*)"\)',b)
    return m.group(1) if m else None
segs=[]
for m in re.finditer(r'\n\t\(segment\n(.*?)\n\t\)',s,re.S):
    b=m.group(1)
    a=tuple(map(float,re.search(r'\(start ([-\d.]+) ([-\d.]+)\)',b).groups())); e=tuple(map(float,re.search(r'\(end ([-\d.]+) ([-\d.]+)\)',b).groups()))
    w=float(re.search(r'\(width ([\d.]+)\)',b).group(1)); ly=re.search(r'\(layer "([^"]+)"\)',b).group(1); n=netname(b)
    L=math.dist(a,e)
    if L>0.2: segs.append((a,e,w,ly,n,L))
pairs=collections.defaultdict(lambda:[0.0,9,None,set()])
hist=collections.Counter()
bylayer=collections.defaultdict(list)
for i,sg in enumerate(segs): bylayer[sg[3]].append(sg)
for ly,L in bylayer.items():
    for i in range(len(L)):
        a1,e1,w1,_,n1,l1=L[i]; d1=((e1[0]-a1[0])/l1,(e1[1]-a1[1])/l1)
        for j in range(i+1,len(L)):
            a2,e2,w2,_,n2,l2=L[j]
            if n1==n2: continue
            d2=((e2[0]-a2[0])/l2,(e2[1]-a2[1])/l2)
            if abs(d1[0]*d2[1]-d1[1]*d2[0])>0.017: continue
            # perpendicular distance from a2 to line1
            px=a2[0]-a1[0];py=a2[1]-a1[1]; dist=abs(px*d1[1]-py*d1[0])
            if dist>1.0: continue
            t=[ (q[0]-a1[0])*d1[0]+(q[1]-a1[1])*d1[1] for q in (a2,e2)]
            ov=min(l1,max(t))-max(0,min(t))
            if ov<0.3: continue
            gap=dist-w1/2-w2/2
            k=(ly,)+tuple(sorted((n1,n2)))
            P=pairs[k]; P[0]+=ov; P[1]=min(P[1],gap); P[2]=P[2] or a1; P[3].add(round(gap,3))
            hist[round(gap,2)]+=ov
print('parallelle lengte per spleet (mm spleet: mm samen):')
for g in sorted(hist):
    if g<0.5: print(f"  {g:.2f}: {hist[g]:.0f}")
print('\nlang samen (>=3 mm) met spleet < 0.25 mm:')
import os
PAT=os.environ.get("PAT")
sel=(lambda k,v:(re.search(PAT,k[1]+"|"+k[2]) and v[1]<0.5)) if PAT else (lambda k,v:(v[0]>=3 and v[1]<0.25))
rows=sorted([(k,v) for k,v in pairs.items() if sel(k,v)],key=lambda x:-x[1][0])
for k,v in rows: print(f"  {k[0]:<7} {k[1]:<26} | {k[2]:<26} samen {v[0]:5.1f} mm  min spleet {v[1]:.3f}  spleten {sorted(v[3])[:5]}  bij ({v[2][0]:.1f},{v[2][1]:.1f})")
