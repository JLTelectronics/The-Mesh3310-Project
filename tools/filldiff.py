import re,sys
from shapely.geometry import Polygon
from shapely.ops import unary_union
def fills(p):
    s=open(p,encoding='utf-8').read(); out={}
    for m in re.finditer(r'\n\t\(zone\b(.*?)\n\t\)',s,re.S):
        b=m.group(1); u=re.search(r'\(uuid "([^"]+)"\)',b).group(1)
        for fp in re.finditer(r'\(filled_polygon\s*\(layer "([^"]+)"\)(?:\s*\(island\))?\s*\(pts(.*?)\)\s*\)',b,re.S):
            pts=[(float(x),float(y)) for x,y in re.findall(r'\(xy ([-\d.]+) ([-\d.]+)\)',fp.group(2))]
            if len(pts)>2: out.setdefault((u[:8],fp.group(1)),[]).append(Polygon(pts).buffer(0))
    return {k:unary_union(v) for k,v in out.items()}
a=fills(sys.argv[1]); b=fills(sys.argv[2])
for k in sorted(set(a)|set(b)):
    A=a.get(k,Polygon()); B=b.get(k,Polygon())
    x=A.symmetric_difference(B)
    big=[g for g in getattr(x,'geoms',[x]) if g.area>0.01]
    print(k, f"oud {A.area:8.2f} nieuw {B.area:8.2f} xor {x.area:6.3f} mm2  stukken>0.01: {len(big)}", [ (round(g.centroid.x,1),round(g.centroid.y,1),round(g.area,3)) for g in sorted(big,key=lambda g:-g.area)[:6]])
