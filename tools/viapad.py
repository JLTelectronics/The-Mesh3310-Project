import re,sys,math,collections
from shapely.geometry import Point,box
from shapely import affinity
s=open(sys.argv[1],encoding='utf-8').read()
nets={m.group(1):m.group(2) for m in re.finditer(r'^\t\(net (\d+) "([^"]*)"\)',s,re.M)}
def netname(b):
    m=re.search(r'\(net (\d+)\)',b)
    if m: return nets.get(m.group(1))
    m=re.search(r'\(net "([^"]*)"\)',b)
    return m.group(1) if m else None
vias=[]
for m in re.finditer(r'\n\t\(via\n(.*?)\n\t\)',s,re.S):
    b=m.group(1); x,y=map(float,re.search(r'\(at ([-\d.]+) ([-\d.]+)\)',b).groups()); sz=float(re.search(r'\(size ([\d.]+)\)',b).group(1)); dr=float(re.search(r'\(drill ([\d.]+)\)',b).group(1))
    vias.append((x,y,sz,dr,netname(b)))
pads=[]
dnp=set()
for fm in re.finditer(r'\n\t\(footprint "([^"]+)"(.*?)\n\t\)',s,re.S):
    lib=fm.group(1).split(':')[-1]; b=fm.group(2); at=re.search(r'\n\t\t\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?\)',b)
    ref=re.search(r'\(property "Reference" "([^"]+)"',b).group(1)
    if re.search(r'\(attr [^)]*\bdnp\b',b): dnp.add(ref)
    fx,fy=float(at[1]),float(at[2]); frot=float(at[3] or 0)
    for pm in re.finditer(r'\(pad "([^"]*)" (\w+) (\w+)(.*?)\n\t\t\)',b,re.S):
        if pm.group(2)!='smd': continue
        pb=pm.group(4); lys=re.search(r'\(layers ([^)]*)\)',pb).group(1)
        pa=re.search(r'\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?',pb); sz=re.search(r'\(size ([\d.]+) ([\d.]+)\)',pb)
        px,py=float(pa[1]),float(pa[2]); prot=float(pa[3] or 0); r=math.radians(frot)
        x=fx+px*math.cos(r)+py*math.sin(r); y=fy-px*math.sin(r)+py*math.cos(r)
        w,h=float(sz[1]),float(sz[2])
        g=Point(0,0).buffer(w/2) if pm.group(3)=='circle' else box(-w/2,-h/2,w/2,h/2)
        g=affinity.translate(affinity.rotate(g,-prot),x,y)
        paste='Paste' in lys
        nm=re.search(r'\(net (?:\d+ )?"([^"]*)"\)',pb)
        pads.append((ref,pm.group(1),lib,g,paste,nm.group(1) if nm else None,('F' if 'F.Cu' in lys else 'B'),w*h))
cat=collections.defaultdict(list)
for x,y,sz,dr,n in vias:
    hole=Point(x,y).buffer(dr/2); ring=Point(x,y).buffer(sz/2)
    for ref,pn,lib,g,paste,pnet,side,area in pads:
        if g.intersects(hole):
            kind='gat in pad'
        elif g.intersects(ring): kind='ring raakt pad'
        else: continue
        cat[(lib,paste,kind)].append((ref,pn,round(x,3),round(y,3),dr,n,pnet))
tot=0
for k,v in sorted(cat.items(),key=lambda kv:-len(kv[1])):
    tot+=len(v); refs=sorted(set(r for r,*_ in v))
    print(f"{len(v):4d}  {k[0][:38]:<38} pasta={'ja ' if k[1] else 'nee'} {k[2]:<14} {', '.join(refs[:10])}{' …' if len(refs)>10 else ''}")
print('totaal',tot)
print('\n=== uniek per via, alleen pads met pasta (soldeer) ===')
OK_LIBS=('XCVR_NRF52840','QFN','VQFN','TQFN','WSON','USON','SON127','PSON')
seen={}
for (lib,paste,kind),v in cat.items():
    for ref,pn,x,y,dr,n,pnet in v:
        k=(x,y); seen.setdefault(k,[]).append((lib,paste,kind,ref,pn,dr,n,pnet))
grp=collections.Counter(); rows=[]
for k,lst in seen.items():
    pasted=[l for l in lst if l[1]]
    if not pasted: grp['geen soldeer (contact/DNP-pad)']+=1; continue
    lib,_,kind,ref,pn,dr,n,pnet=pasted[0]
    if all(l[3] in dnp for l in pasted): grp['DNP (niet geplaatst)']+=1; continue
    if lib.startswith(OK_LIBS) and pn=='' : grp['thermische pad (gebruikelijk)']+=1; continue
    big = any(l[0].startswith(OK_LIBS) for l in pasted) and (pn in ('74','25','17','11','9','33','EP','') or len(pn)>2 or lib.startswith('XCVR'))
    if lib.startswith('XCVR_NRF52840'): grp['nRF52840 aQFN (nodig)']+=1; continue
    if lib.startswith(OK_LIBS) and pn in ('74','25','17','11','9'): grp['thermische pad (gebruikelijk)']+=1; continue
    rows.append((ref,pn,lib,kind,k,dr,n))
for r in sorted(rows): print(r)
print(grp,'probleem-kandidaten',len(rows))
