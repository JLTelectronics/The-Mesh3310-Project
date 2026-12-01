import re,sys,math
from PIL import Image,ImageDraw,ImageFont
pcb,layer,x0,y0,x1,y1,out=sys.argv[1],sys.argv[2],*map(float,sys.argv[3:7]),sys.argv[7]
hl=sys.argv[8].split(',') if len(sys.argv)>8 else []
import os; S=int(os.environ.get("SCALE","80"))
s=open(pcb,encoding='utf-8').read()
nets={m.group(1):m.group(2) for m in re.finditer(r'^\t\(net (\d+) "([^"]*)"\)',s,re.M)}
def nn(b):
    m=re.search(r'\(net \d+ "([^"]*)"\)',b)
    if m: return m.group(1)
    m=re.search(r'\(net (\d+)\)',b); return nets.get(m.group(1)) if m else ''
W,H=int((x1-x0)*S),int((y1-y0)*S)
im=Image.new('RGB',(W,H),'white'); d=ImageDraw.Draw(im)
P=lambda x,y:((x-x0)*S,(y-y0)*S)
def col(n,base):
    if n in hl: return (220,0,0)
    if n=='GND': return (180,200,230)
    return base
# zones filled
for m in re.finditer(r'\n\t\(zone\b(.*?)\n\t\)',s,re.S):
    b=m.group(1); n=nn(b)
    for fp in re.finditer(r'\(filled_polygon\s*\(layer "%s"\)\s*\(pts(.*?)\)\s*\)'%re.escape(layer),b,re.S):
        pts=[P(float(x),float(y)) for x,y in re.findall(r'\(xy ([-\d.]+) ([-\d.]+)\)',fp.group(1))]
        if len(pts)>2: d.polygon(pts,fill=(205,220,240) if n=='GND' else (230,210,170))
for m in re.finditer(r'\n\t\(segment\b(.*?)\n\t\)',s,re.S):
    b=m.group(1)
    if f'(layer "{layer}")' not in b: continue
    a=re.search(r'\(start ([-\d.]+) ([-\d.]+)\)',b); e=re.search(r'\(end ([-\d.]+) ([-\d.]+)\)',b); w=float(re.search(r'\(width ([\d.]+)\)',b).group(1))
    d.line([P(float(a[1]),float(a[2])),P(float(e[1]),float(e[2]))],fill=col(nn(b),(200,120,40)),width=max(1,int(w*S)))
labels=[]
for fm in re.finditer(r'\n\t\(footprint "([^"]+)"(.*?)\n\t\)',s,re.S):
    b=fm.group(2); at=re.search(r'\n\t\t\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?\)',b)
    ref=re.search(r'\(property "Reference" "([^"]+)"',b).group(1); fx,fy=float(at[1]),float(at[2]); rot=math.radians(float(at[3] or 0))
    if not (x0-3<fx<x1+3 and y0-3<fy<y1+3): continue
    for pm in re.finditer(r'\(pad "([^"]*)" (\w+) (\w+)(.*?)\n\t\t\)',b,re.S):
        pb=pm.group(4); lys=re.search(r'\(layers ([^)]*)\)',pb).group(1)
        if layer not in lys and '*.Cu' not in lys: continue
        pa=re.search(r'\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?',pb); sz=re.search(r'\(size ([\d.]+) ([\d.]+)\)',pb)
        px,py=float(pa[1]),float(pa[2]); x=fx+px*math.cos(rot)+py*math.sin(rot); y=fy-px*math.sin(rot)+py*math.cos(rot)
        prot=math.radians(float(pa[3] or 0)); sw,sh=float(sz[1]),float(sz[2])
        if abs(math.sin(prot))>0.7: sw,sh=sh,sw
        n=nn(pb); c=col(n,(60,160,60))
        if pm.group(3)=='circle': d.ellipse([P(x-sw/2,y-sh/2),P(x+sw/2,y+sh/2)],fill=c,outline='black')
        else: d.rectangle([P(x-sw/2,y-sh/2),P(x+sw/2,y+sh/2)],fill=c,outline='black')
    labels.append((ref,fx,fy))
for m in re.finditer(r'\n\t\(via\b(.*?)\n\t\)',s,re.S):
    b=m.group(1); a=re.search(r'\(at ([-\d.]+) ([-\d.]+)\)',b); sz=float(re.search(r'\(size ([\d.]+)\)',b).group(1)); x,y=float(a[1]),float(a[2])
    if x0<x<x1 and y0<y<y1: d.ellipse([P(x-sz/2,y-sz/2),P(x+sz/2,y+sz/2)],fill=col(nn(b),(120,120,120)),outline='black')
try: f=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',18)
except: f=None
for r,x,y in labels: d.text(P(x,y),r,fill=(0,0,0),font=f)
for i in range(int(x0),int(x1)+1):
    d.line([P(i,y0),P(i,y0+0.3)],fill='black'); d.text(P(i,y0+0.3),str(i),fill='black',font=f)
for j in range(int(y0),int(y1)+1):
    d.line([P(x0,j),P(x0+0.3,j)],fill='black'); d.text(P(x0+0.3,j),str(j),fill='black',font=f)
im.save(out)
