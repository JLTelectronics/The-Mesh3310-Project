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
for k in b:
    g=b[k].difference(a.get(k,Polygon()))
    parts=[x for x in getattr(g,'geoms',[g]) if x.area>1e-4]
    print(k,'gegroeid mm2: %.5f'%g.area, [(round(x.centroid.x,1),round(x.centroid.y,1),round(x.area,4)) for x in parts][:5])
