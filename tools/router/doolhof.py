"""Doolhofrouter voor wat Freerouting laat liggen: A* op een raster over F.Cu, In2 en B.Cu, met per klassenpaar de
afstand uit tools/route.py (paar(), = de DRU-regels) via afstandstransformaties.

  python tools/doolhof.py build/doolhof_in.json build/doolhof_uit.json [res_mm=0.125]

Draaien met een Python met numpy, scipy en pillow (niet de KiCad-python). Invoer/uitvoer via
tools/doolhof_kicad.py (export/import); de DRC keurt daar alles nog een keer.
"""
import heapq, json, math, os, sys, time
import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import distance_transform_edt

sys.path.insert(0, os.path.dirname(__file__))
from regels import paar, EIGEN, HV_FAM, FASE_PAAR_AFSTAND, fase_partner

LAGEN = ["F", "I2", "B", "I1"]     # I1 (In1): alleen LV, alleen waar geen vlak ligt (relaisveld)
REL_CEL = None                     # x-cel vanaf waar het relaisveld begint (LV daar liefst op In1)
HV_VERBODEN = None                 # cellen waar HV niet mag (LV-doorgangen), uit DOOLHOF_HV_VERBODEN
LV_IN1_VRIJ = None                 # waar LV door het GND-vlak op In1 mag (DOOLHOF_LV_IN1_VRIJ, rechthoeken)
BASIS_EIGEN = {}                   # (net, laag) -> cellen van de eigen pads (zonder gerouteerd koper)


def basis_eigen(net, L):
    m = np.zeros(1, dtype=bool)
    c = BASIS_EIGEN.get((net, L))
    if c is None or REL_N is None:
        return np.zeros(REL_N or 1, dtype=bool)
    m = np.zeros(REL_N, dtype=bool); m[c] = True
    return m


REL_N = None
HV_PAD_D = None                    # afstand (mm) tot de dichtstbijzijnde HV-pad (alle lagen samen)
LV_PAD_D = None                    # idem tot de dichtstbijzijnde niet-HV-pad
IN1_VLAK = None                    # cellen binnen een vlak op In1
VIA_KOST = float(os.environ.get("DOOLHOF_VIA_KOST", "40"))   # in cellen (0,05 mm); hoger = minder via's
MAX_STAP = int(os.environ.get("DOOLHOF_MAX_STAP", "8000000"))   # A*-zoeklimiet (zachte kosten verkennen meer)
RAND = 0.5                            # koper tot printrand/sleuf (mm)
EXTRA_MARGE = float(os.environ.get("DOOLHOF_EXTRA_MARGE", "0"))
LV_MARGE = float(os.environ.get("DOOLHOF_LV_MARGE", "0.06"))     # fijne steek (0,5 mm) op een fijn raster: lager
MARGE = 0.08                          # extra marge (mm) bovenop de halve cel (rasterafronding)


class Raster:
    def __init__(self, bbox, res):
        self.x0, self.y0 = bbox[0] - 1, bbox[1] - 1
        self.res = res
        self.nx = int(math.ceil((bbox[2] - bbox[0] + 2) / res))
        self.ny = int(math.ceil((bbox[3] - bbox[1] + 2) / res))

    def cel(self, x, y):
        return (int(round((x - self.x0) / self.res)), int(round((y - self.y0) / self.res)))

    def mm(self, cx, cy):
        return (round(self.x0 + cx * self.res, 4), round(self.y0 + cy * self.res, 4))

    def teken(self, tekenaar, bbox_mm):
        """Rastert lokaal (snel) en geeft vlakke indexen terug."""
        x0, y0, x1, y1 = bbox_mm
        cx0, cy0 = self.cel(x0, y0)
        cx1, cy1 = self.cel(x1, y1)
        cx0, cy0 = max(cx0 - 2, 0), max(cy0 - 2, 0)
        cx1, cy1 = min(cx1 + 3, self.nx), min(cy1 + 3, self.ny)
        if cx1 <= cx0 or cy1 <= cy0:
            return np.zeros(0, dtype=np.int64)
        im = Image.new("1", (cx1 - cx0, cy1 - cy0), 0)
        dr = ImageDraw.Draw(im)
        # PIL legt het midden van pixel i op tekencoördinaat i + 0,5; cel i heeft zijn midden op x0 + i * res
        # (cel()/mm()). Zonder die halve pixel ligt al het gerasterde koper 0,05 mm scheef t.o.v. de padcellen.
        tekenaar(dr, lambda x, y: ((x - self.x0) / self.res - cx0 + 0.5, (y - self.y0) / self.res - cy0 + 0.5))
        a = np.array(im, dtype=bool)
        ys, xs = np.nonzero(a)
        return (ys + cy0) * self.nx + (xs + cx0)


def item_cellen(R, it):
    if it["t"] == "pad":
        alle = []
        for poly in it["poly"]:
            xs = [p[0] for p in poly]; ys = [p[1] for p in poly]
            alle.append(R.teken(lambda dr, f, poly=poly: dr.polygon([f(*p) for p in poly], fill=1, outline=1),
                                (min(xs), min(ys), max(xs), max(ys))))
        return np.concatenate(alle) if alle else np.zeros(0, dtype=np.int64)
    if it["t"] == "via":
        x, y = it["p"]; r = it["d"] / 2 + R.res / 2      # PIL tekent een cirkel iets te klein: halve cel ruimer
        return R.teken(lambda dr, f: dr.ellipse([f(x - r, y - r), f(x + r, y + r)], fill=1), (x - r, y - r, x + r, y + r))
    (ax, ay), (bx, by), w = it["a"], it["b"], it["w"]
    r = w / 2
    def t(dr, f):
        dr.line([f(ax, ay), f(bx, by)], fill=1, width=max(1, int(round(w / R.res)) + 1))   # ruim gerasterd
        for (x, y) in ((ax, ay), (bx, by)):
            dr.ellipse([f(x - r, y - r), f(x + r, y + r)], fill=1)
    return R.teken(t, (min(ax, bx) - r, min(ay, by) - r, max(ax, bx) + r, max(ay, by) + r))


def main():
    d = json.load(open(sys.argv[1]))
    res = float(sys.argv[3]) if len(sys.argv) > 3 else 0.125
    R = Raster(d["bbox"], res)
    N = R.nx * R.ny
    print(f"raster {R.nx} x {R.ny} ({res} mm), {len(d['items'])} items", flush=True)
    t0 = time.time()
    klassen = sorted(set(EIGEN))
    # per (klasse, laag) een teller van bezette cellen; per net per laag de eigen cellen
    teller = {(k, L): np.zeros(N, dtype=np.uint16) for k in klassen for L in LAGEN}
    eigen = {}
    via_lagen = {}
    for it in d["items"]:
        c = item_cellen(R, it)
        lays = LAGEN if it["t"] == "via" else [it["lay"]]
        k = it["k"] if it["k"] in EIGEN else "NC"
        for L in lays:
            np.add.at(teller[(k, L)], c, 1)
            eigen.setdefault((it["net"], L), []).append(c)
    eigen = {key: np.unique(np.concatenate(v)) for key, v in eigen.items()}
    # printrand en sleuven
    rand = np.zeros(N, dtype=bool)
    for pts in d["randen"]:
        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
        c = R.teken(lambda dr, f, pts=pts: dr.line([f(*p) for p in pts], fill=1, width=1),
                    (min(xs), min(ys), max(xs), max(ys)))
        rand[c] = True
    d_rand = distance_transform_edt(~rand.reshape(R.ny, R.nx)).ravel() * res
    # buiten de printomtrek: vul vanaf de rand van het raster (alles wat niet binnen de rand ligt)
    from scipy.ndimage import binary_fill_holes
    binnen = binary_fill_holes(rand.reshape(R.ny, R.nx)).ravel()
    keep = {L: np.zeros(N, dtype=bool) for L in LAGEN}
    for z in d["keepouts"]:
        for poly in z["poly"]:
            xs = [p[0] for p in poly]; ys = [p[1] for p in poly]
            c = R.teken(lambda dr, f, poly=poly: dr.polygon([f(*p) for p in poly], fill=1, outline=1),
                        (min(xs), min(ys), max(xs), max(ys)))
            for L in z["lay"]:
                keep[L][c] = True
    gnd_vlak = np.zeros(N, dtype=bool)
    for poly in d["gnd_vlak_in1"]:
        xs = [p[0] for p in poly]; ys = [p[1] for p in poly]
        gnd_vlak[R.teken(lambda dr, f, poly=poly: dr.polygon([f(*p) for p in poly], fill=1),
                         (min(xs), min(ys), max(xs), max(ys)))] = True

    global REL_CEL, IN1_VLAK, BASIS_EIGEN, REL_N, HV_PAD_D, LV_PAD_D, HV_VERBODEN
    REL_N = N
    BASIS_EIGEN = dict(eigen)
    hvp = np.zeros(N, dtype=bool)
    for it in d["items"]:
        if it["t"] == "pad" and it["k"] in HV_FAM:
            hvp[item_cellen(R, it)] = True
    HV_PAD_D = distance_transform_edt(~hvp.reshape(R.ny, R.nx)).ravel() * res
    lvp = np.zeros(N, dtype=bool)
    for it in d["items"]:
        if it["t"] == "pad" and it["k"] not in HV_FAM and it["k"] != "NC":
            lvp[item_cellen(R, it)] = True
    LV_PAD_D = distance_transform_edt(~lvp.reshape(R.ny, R.nx)).ravel() * res
    REL_CEL = R.cel(d["bbox"][0] + float(os.environ.get("DOOLHOF_XRELAIS", "112")), 0)[0]
    if os.environ.get("DOOLHOF_HV_VERBODEN"):
        # "x0,y0,x1,y1;..." in bordcoördinaten (mm): LV-doorgangen, bv. om het einde van de eilandsleuf heen
        xs = R.x0 + (np.arange(N) % R.nx) * res
        ys = R.y0 + (np.arange(N) // R.nx) * res
        # optioneel per rechthoek de lagen: "x0,y0,x1,y1,F" (alleen F; via's blijven er dan wel buiten)
        HV_VERBODEN = {L: np.zeros(N, dtype=bool) for L in LAGEN}
        HV_VERBODEN["via"] = np.zeros(N, dtype=bool)
        for r in os.environ["DOOLHOF_HV_VERBODEN"].split(";"):
            delen = r.split(",")
            x0_, y0_, x1_, y1_ = map(float, delen[:4])
            m = (xs >= x0_) & (xs <= x1_) & (ys >= y0_) & (ys <= y1_)
            for L in (delen[4:] or LAGEN):
                HV_VERBODEN[L] |= m
            HV_VERBODEN["via"] |= m
    if os.environ.get("DOOLHOF_LV_IN1_VRIJ"):
        global LV_IN1_VRIJ
        xs_ = R.x0 + (np.arange(N) % R.nx) * res
        ys_ = R.y0 + (np.arange(N) // R.nx) * res
        LV_IN1_VRIJ = np.zeros(N, dtype=bool)
        for r_ in os.environ["DOOLHOF_LV_IN1_VRIJ"].split(";"):
            x0_, y0_, x1_, y1_ = map(float, r_.split(","))
            LV_IN1_VRIJ |= (xs_ >= x0_) & (xs_ <= x1_) & (ys_ >= y0_) & (ys_ <= y1_)
    IN1_VLAK = np.zeros(N, dtype=bool)
    for poly in d.get("in1_vlak", []):
        xs = [p[0] for p in poly]; ys = [p[1] for p in poly]
        IN1_VLAK[R.teken(lambda dr, f, poly=poly: dr.polygon([f(*p) for p in poly], fill=1, outline=1),
                         (min(xs), min(ys), max(xs), max(ys)))] = True

    def edt(mask):
        return distance_transform_edt(~mask.reshape(R.ny, R.nx)).ravel() * res
    D = {key: edt(v > 0) for key, v in teller.items()}
    print(f"voorbereid in {time.time() - t0:.0f} s", flush=True)

    soort = os.environ.get("DOOLHOF_SOORT", "alles")          # "hv", "lv", "relais" of "alles"
    # "relais": LV-netten met een pin in het relaisveld (rechts van x_relais): die eerst, vóór HV, zodat ze bij
    # hun pin weg kunnen (een via naast de LED-pin moet op alle lagen 5 mm van HV)
    x_relais = d["bbox"][0] + float(os.environ.get("DOOLHOF_XRELAIS", "112"))
    def in_relais(e):
        return any(a["p"][0] > x_relais for x in e for a in x)
    taken = {n: e for n, e in d["ankers"].items()
             if soort == "alles"
             or (soort == "hv" and d["klasse"].get(n) in HV_FAM)
             or (soort == "lv" and d["klasse"].get(n) not in HV_FAM)
             or (soort in ("relais", "hvrel") and d["klasse"].get(n) not in HV_FAM and in_relais(e))
             or (soort == "hvrel" and d["klasse"].get(n) in HV_FAM)}
    if os.environ.get("DOOLHOF_NETTEN"):
        # alleen deze netten (bv. een vastgelopen net plus de netten die losgemaakt zijn)
        alleen = set(os.environ["DOOLHOF_NETTEN"].split(","))
        taken = {n: e for n, e in d["ankers"].items() if n in alleen}
    print(f"{len(taken)} netten ({soort})", flush=True)
    def lengte(e):
        return max(math.dist(a["p"], b["p"]) for x in e for y in e if x is not y for a in x[:3] for b in y[:3])
    if os.environ.get("DOOLHOF_WIE"):
        wie(R, d, taken, klassen, d_rand, binnen, keep, gnd_vlak, edt)
        return
    if os.environ.get("DOOLHOF_GLAD"):
        glad(R, d, teller, eigen, D, d_rand, binnen, keep, edt)
        return
    if os.environ.get("DOOLHOF_NETJES"):
        import netjes
        netjes.netjes(R, d, teller, eigen, D, d_rand, binnen, keep, gnd_vlak, edt)
        return
    st = Staat(R, d, teller, eigen, D, d_rand, binnen, keep, gnd_vlak, edt)
    # DOOLHOF_EERST="net,net": die netten vooraan binnen hun groep (HV blijft voor LV)
    eerst_ = [n for n in os.environ.get("DOOLHOF_EERST", "").split(",") if n]
    voor_alles = bool(os.environ.get("DOOLHOF_EERST_VOOR_HV"))   # eerst-netten ook vóór HV
    volgorde = sorted(taken, key=lambda n: (-1 if (voor_alles and n in eerst_) else
                                            0 if d["klasse"].get(n) in HV_FAM else 1,
                                            eerst_.index(n) if n in eerst_ else len(eerst_), lengte(taken[n])))
    if os.environ.get("DOOLHOF_PF"):
        pathfinder(st, taken, volgorde, t0)
        return
    beste = None
    eerst = []
    for poging in range(int(os.environ.get("DOOLHOF_POGINGEN", "4"))):
        st.herstel()
        orde = sorted(volgorde, key=lambda n: n not in eerst)
        if os.environ.get("DOOLHOF_SCHUD") and poging > 0:
            import random
            rnd = random.Random(poging)
            # mislukte netten vooraan, de rest in willekeurige volgorde (HV voor LV blijft)
            kop = [n for n in orde if n in eerst]
            rest = [n for n in orde if n not in eerst]
            rnd.shuffle(rest)
            orde = kop + sorted(rest, key=lambda n: 0 if d["klasse"].get(n) in HV_FAM else 1)
        mislukt = [n for n in orde if not st.leg(n, taken[n], set(orde))]
        print(f"poging {poging + 1}: mislukt {len(mislukt)}: {mislukt}", flush=True)
        if beste is None or len(mislukt) < len(beste[1]):
            beste = (st.momentopname(), mislukt)
            bewaar(st, mislukt)
        if not mislukt:
            break
        eerst = mislukt + [n for n in eerst if n not in mislukt]
    # rip-up and reroute vanuit de beste poging
    st.terug(beste[0])
    mislukt = list(beste[1])
    for ronde in range(int(os.environ.get("DOOLHOF_RIPUP", "6"))):
        if not mislukt:
            break
        nog_mislukt = []
        for f in mislukt:
            if f in st.gelegd and st.gelegd[f]["compleet"]:
                continue
            blok = st.blokkeerders(f, taken[f])
            if blok is None:
                nog_mislukt.append(f)       # ook zonder andere sporen geen pad: plaatsing
                continue
            for b in blok:
                st.verwijder(b)
            st.verwijder(f)
            ok = st.leg(f, taken[f], set())
            herleg = [b for b in blok if not st.leg(b, taken[b], set())]
            if not ok:
                nog_mislukt.append(f)
            nog_mislukt += [b for b in herleg if b not in nog_mislukt]
        mislukt = [n for n in dict.fromkeys(nog_mislukt)]
        print(f"rip-up {ronde + 1}: mislukt {len(mislukt)}: {mislukt}", flush=True)
        if len(mislukt) < len(beste[1]):
            beste = (st.momentopname(), list(mislukt))
            bewaar(st, mislukt)
    st.terug(beste[0])
    sporen, vias = st.uitvoer()
    mislukt = beste[1]
    json.dump({"sporen": sporen, "vias": vias, "mislukt": mislukt}, open(sys.argv[2], "w"))
    print(f"klaar in {time.time() - t0:.0f} s: {len(sporen)} sporen, {len(vias)} via's, mislukt: {len(mislukt)}")


def wie(R, d, taken, klassen, d_rand, binnen, keep, gnd_vlak, edt):
    """Per open net: pad zoeken alsof alle sporen/via's van andere netten weg zijn (pads, randen en keepouts
    blijven), en melden welke netten met hun sporen/via's te dicht bij dat pad liggen."""
    N = R.nx * R.ny
    teller = {(k, L): np.zeros(N, dtype=np.uint16) for k in klassen for L in LAGEN}
    eigen = {}
    sporen = []
    for it in d["items"]:
        c = item_cellen(R, it)
        lays = LAGEN if it["t"] == "via" else [it["lay"]]
        k = it["k"] if it["k"] in EIGEN else "NC"
        if it["t"] != "pad":
            sporen.append((it, k, lays, c))
        for L in lays:
            eigen.setdefault((it["net"], L), []).append(c)
            if it["t"] == "pad" or it["net"] in taken:
                np.add.at(teller[(k, L)], c, 1)
    eigen = {key: np.unique(np.concatenate(v)) for key, v in eigen.items()}
    D = {key: edt(v > 0) for key, v in teller.items()}
    st = Staat(R, d, teller, eigen, D, d_rand, binnen, keep, gnd_vlak, edt)
    for net, e in taken.items():
        paden = st.leg(net, e, set(), zacht=True)
        if not paden:
            print(f"wie {net}: ook zonder andere sporen geen pad (pads/plaatsing)", flush=True)
            continue
        c = st.klasse(net)
        mask = {L: np.zeros(N, dtype=bool) for L in LAGEN}
        for segs, vs, w in paden:
            for s_ in segs:
                mask[s_["lay"]][item_cellen(R, {"t": "spoor", "a": s_["a"], "b": s_["b"], "w": w})] = True
            for v in vs:
                for L in LAGEN:
                    mask[L][item_cellen(R, {"t": "via", "p": v["p"], "d": 0.8 if c in HV_FAM else float(os.environ.get("NETJES_VIA_D", "0.45"))})] = True
        afst = {L: edt(mask[L]) if mask[L].any() else None for L in LAGEN}
        hits = {}
        for it, k, lays, cc in sporen:
            if it["net"] == net or it["net"] in taken:
                continue
            for L in lays:
                if afst[L] is not None and cc.size and afst[L][cc].min() < paar(c, k) + 0.1:
                    hits[it["net"]] = hits.get(it["net"], 0) + 1
                    if os.environ.get("DOOLHOF_WIE") == "2":
                        print(f"  {net} <- {it['net']} {it['t']} {it.get('lay', '')} "
                              f"{it.get('a', it.get('p'))} {it.get('b', '')}", flush=True)
                    break
        print(f"wie {net}: {sorted(hits.items(), key=lambda x: -x[1])}", flush=True)


def glad(R, d, teller, eigen, D, d_rand, binnen, keep, edt):
    """Nabewerking: de bestaande sporen per net als zo min mogelijk rechte stukken (0/45/90 graden) herleggen.
    Per net worden de ketens (spoorstukken tussen pads, via's en vertakkingen) vereenvoudigd: vanaf elk punt het
    verste punt van de keten dat met één recht of één knikpad (schuin + recht) bereikbaar is zonder ander koper te
    dicht te naderen (zelfde blokkaart als de router). Uitvoer: {"netten": [...], "sporen": [...]}; de via's blijven.
    DOOLHOF_NETTEN beperkt de netten; standaard alle netten met sporen."""
    stap = R.res / 2
    alleen = set(os.environ["DOOLHOF_NETTEN"].split(",")) if os.environ.get("DOOLHOF_NETTEN") else None
    per_net = {}
    for it in d["items"]:
        if it["t"] == "spoor" and (alleen is None or it["net"] in alleen):
            per_net.setdefault(it["net"], []).append(it)
    vias = {}
    for it in d["items"]:
        if it["t"] == "via":
            vias.setdefault(it["net"], set()).add((round(it["p"][0], 3), round(it["p"][1], 3)))
    pads = {}
    for it in d["items"]:
        if it["t"] == "pad":
            for L in ([it["lay"]] if isinstance(it["lay"], str) else it["lay"]):
                pads.setdefault((it["net"], L), []).append(item_cellen(R, it))
    uit, netten, voor_n, na_n = [], [], 0, 0
    sleutel = lambda p: (round(p[0], 3), round(p[1], 3))
    for net, sp in per_net.items():
        k = d["klasse"].get(net, "LV"); c = k if k in EIGEN else "LV"
        pnaam = fase_partner(net)
        partner = next((n for n in d["klasse"] if pnaam and n.split("/")[-1] == pnaam), None)
        pk = d["klasse"].get(partner) if partner else None
        nieuw_net = []
        for L in LAGEN:
            segs = {}
            for it in sp:
                if it["lay"] != L:
                    continue
                a, b = sleutel(it["a"]), sleutel(it["b"])
                if a != b:
                    segs[tuple(sorted((a, b)))] = float(it["w"])
            if not segs:
                continue
            # T-aansluitingen: een eindpunt midden op een ander stuk -> dat stuk daar splitsen
            punten = {p for ab in segs for p in ab}
            veranderd = True
            while veranderd:
                veranderd = False
                for (a, b), w in list(segs.items()):
                    for p in punten:
                        if p in (a, b):
                            continue
                        ax, ay = a; bx, by = b; dx, dy = bx - ax, by - ay
                        ll = dx * dx + dy * dy
                        t = ((p[0] - ax) * dx + (p[1] - ay) * dy) / ll
                        if 0 < t < 1 and math.hypot(ax + t * dx - p[0], ay + t * dy - p[1]) < 0.002:
                            del segs[(a, b)]
                            segs[tuple(sorted((a, p)))] = w; segs[tuple(sorted((p, b)))] = w
                            veranderd = True
                            break
                    if veranderd:
                        break
            buren = {}
            for (a, b) in segs:
                buren.setdefault(a, []).append(b); buren.setdefault(b, []).append(a)
            padcel = set(np.concatenate(pads[(net, L)]).tolist()) if (net, L) in pads else set()
            def eind(p):
                return (len(buren[p]) != 2 or p in vias.get(net, ()) or
                        (R.cel(*p)[1] * R.nx + R.cel(*p)[0]) in padcel)
            gezien = set()
            ketens = []
            for p in buren:
                if not eind(p):
                    continue
                for q in buren[p]:
                    if tuple(sorted((p, q))) in gezien:
                        continue
                    keten = [p, q]; gezien.add(tuple(sorted((p, q))))
                    while not eind(keten[-1]):
                        nxt = [r for r in buren[keten[-1]] if tuple(sorted((keten[-1], r))) not in gezien]
                        if not nxt:
                            break
                        gezien.add(tuple(sorted((keten[-1], nxt[0])))); keten.append(nxt[0])
                    ketens.append(keten)
            rest = [ab for ab in segs if ab not in gezien]          # lussen e.d.: ongemoeid laten
            vrij_cache = {}
            for keten in ketens:
                w = min(segs[tuple(sorted((keten[i], keten[i + 1])))] for i in range(len(keten) - 1))
                if w not in vrij_cache:
                    vd = 0.8 if (c in HV_FAM or c in ("P24", "P5")) else 0.6
                    # vrij voor de hartlijn: de eigen pads, via's en de knooppunten van de ketens (niet de oude
                    # sporen: daarop zou een nieuwe hartlijn met halve breedte te dicht bij buren komen)
                    ve = []
                    if (net, L) in pads:
                        ve += [np.concatenate(pads[(net, L)])]
                    for (vx, vy) in vias.get(net, ()):
                        cx_, cy_ = R.cel(vx, vy); ve.append(np.array([cy_ * R.nx + cx_]))
                    for p_ in buren:
                        if eind(p_):
                            cx_, cy_ = R.cel(*p_); ve.append(np.array([cy_ * R.nx + cx_]))
                    vrij_cache[w] = blokkaart(R, D, teller, eigen, net, c, w, vd, d_rand, binnen, keep, edt,
                                              partner, pk, vrij_eigen={L: np.concatenate(ve) if ve else
                                                                       np.zeros(0, dtype=np.int64)})[0][L]
                vrij = vrij_cache[w]
                def lijn_vrij(p, q):
                    n_ = max(2, int(math.dist(p, q) / stap) + 1)
                    xs = np.linspace(p[0], q[0], n_); ys = np.linspace(p[1], q[1], n_)
                    cx = np.rint((xs - R.x0) / R.res).astype(np.int64); cy = np.rint((ys - R.y0) / R.res).astype(np.int64)
                    return bool(vrij[cy * R.nx + cx].all())
                def knik(p, q):
                    dx, dy = q[0] - p[0], q[1] - p[1]
                    if abs(dx) < 1e-6 or abs(dy) < 1e-6 or abs(abs(dx) - abs(dy)) < 1e-6:
                        return [[p, q]]
                    m = min(abs(dx), abs(dy))
                    sx, sy = math.copysign(m, dx), math.copysign(m, dy)
                    k1 = (round(p[0] + sx, 4), round(p[1] + sy, 4))          # eerst schuin
                    k2 = (round(q[0] - sx, 4), round(q[1] - sy, 4))          # eerst recht
                    return [[p, k1, q], [p, k2, q]]
                res = [keten[0]]; i = 0; n = len(keten)
                while i < n - 1:
                    gevonden = None
                    for j in range(n - 1, i, -1):
                        if j > i + 1 and j - i > 60 and (j - i) % 4:      # lange ketens: grover zoeken
                            continue
                        for pad in knik(keten[i], keten[j]):
                            if all(lijn_vrij(pad[t], pad[t + 1]) for t in range(len(pad) - 1)):
                                gevonden = (j, pad); break
                        if gevonden:
                            break
                    if not gevonden:
                        gevonden = (i + 1, [keten[i], keten[i + 1]])        # origineel stuk houden
                    j, pad = gevonden
                    res.extend(pad[1:]); i = j
                voor_n += len(keten) - 1; na_n += len(res) - 1
                for t in range(len(res) - 1):
                    if res[t] != res[t + 1]:
                        nieuw_net.append({"lay": L, "a": list(res[t]), "b": list(res[t + 1]), "net": net, "w": w})
            for (a, b) in rest:
                nieuw_net.append({"lay": L, "a": list(a), "b": list(b), "net": net, "w": segs[(a, b)]})
        netten.append(net); uit += nieuw_net
    json.dump({"netten": netten, "sporen": uit, "vias": []}, open(sys.argv[2], "w"))
    print(f"glad: {len(netten)} netten, spoorstukken {voor_n} -> {na_n}", flush=True)


def bewaar(st, mislukt):
    """Tussenstand wegschrijven bij elke verbetering: een run die je afbreekt houdt zo zijn beste resultaat."""
    sporen, vias = st.uitvoer()
    json.dump({"sporen": sporen, "vias": vias, "mislukt": list(mislukt)}, open(sys.argv[2], "w"))


def pathfinder(st, taken, volgorde, t0):
    """Onderhandelend routeren: alle netten elke ronde opnieuw, ander koper kost pfac (stijgend) + geschiedenis."""
    R = st.R
    N = R.nx * R.ny
    hist = {L: np.zeros(N, dtype=np.float32) for L in LAGEN}
    ruw = {L: np.zeros(N, dtype=np.float32) for L in LAGEN}
    pfac = float(os.environ.get("DOOLHOF_PF_START", "4"))
    beste, beste_n = None, None
    for ronde in range(int(os.environ.get("DOOLHOF_PF_RONDES", "20"))):
        mislukt = []
        for n in volgorde:
            st.verwijder(n)
            if not st.leg(n, taken[n], set(), pf=(pfac, hist)):
                mislukt.append(n)          # ook met zachte kosten geen pad: vaste obstakels
        conf = st.conflicten()
        print(f"PF ronde {ronde + 1} (p {pfac:.0f}): conflict {len(conf)} {sorted(conf)[:12]}, hard mislukt {mislukt}",
              flush=True)
        n_slecht = len(conf) + len(mislukt)
        if beste is None or n_slecht < beste_n:
            beste, beste_n = (st.momentopname(), sorted(set(conf) | set(mislukt))), n_slecht
        if not conf:
            break
        for net, per in conf.items():
            for L, cellen_ in per.items():
                ruw[L][np.array(cellen_)] += 1.0
        # geschiedenis een beetje uitsmeren (de omgeving van een knelpunt wordt duurder)
        from scipy.ndimage import uniform_filter
        for L in LAGEN:
            hist[L] = (uniform_filter(ruw[L].reshape(R.ny, R.nx), size=9).ravel() * 9.0).astype(np.float32)
        pfac *= 1.5
    st.terug(beste[0])
    for n in beste[1]:
        st.verwijder(n)                     # wat nog botst eruit: dat routeert de gewone stap daarna
    sporen, vias = st.uitvoer()
    json.dump({"sporen": sporen, "vias": vias, "mislukt": beste[1]}, open(sys.argv[2], "w"))
    print(f"klaar in {time.time() - t0:.0f} s: {len(sporen)} sporen, {len(vias)} via's, mislukt: {len(beste[1])} "
          f"{beste[1]}")


def toegang_straf(R, d, nog, net, edt):
    """Kostenkaart per laag: cellen dicht bij pads van HV-netten die nog gerouteerd moeten worden."""
    uit = {}
    for L in LAGEN:
        m = np.zeros(R.nx * R.ny, dtype=bool)
        for it in d["items"]:
            if it["t"] == "pad" and it["lay"] == L and it["net"] in nog and it["net"] != net:
                m[item_cellen(R, it)] = True
        dist = edt(m)
        uit[L] = np.where(dist < 2.5, 3.0 * (2.5 - dist), 0.0).astype(np.float32)
    return uit


class Staat:
    """Koper per klasse/laag (tellers + afstandskaarten) en per net wat de router gelegd heeft."""

    def __init__(self, R, d, teller, eigen, D, d_rand, binnen, keep, gnd_vlak, edt):
        self.R, self.d, self.edt = R, d, edt
        self.extra = (d_rand, binnen, keep, gnd_vlak)
        self.basis = ({k: v.copy() for k, v in teller.items()}, dict(eigen), dict(D))
        self.herstel()

    def herstel(self):
        t, e, D = self.basis
        self.teller = {k: v.copy() for k, v in t.items()}
        self.eigen = dict(e)
        self.D = dict(D)
        self.gelegd = {}             # net -> {"segs", "vias", "cellen": [(klasse, laag, cellen)], "compleet"}

    @staticmethod
    def _kopie_gelegd(g):
        # de lijsten per net ook kopiëren: anders groeien sporen die ná de momentopname gelegd worden (rip-up,
        # volgende poging) mee in de opname, en komen ze in de uitvoer naast de sporen waar de tellers van uitgaan
        return {n: {k: (list(v) if isinstance(v, list) else v) for k, v in rec.items()} for n, rec in g.items()}

    def momentopname(self):
        return ({k: v.copy() for k, v in self.teller.items()}, dict(self.eigen), dict(self.D),
                self._kopie_gelegd(self.gelegd))

    def terug(self, m):
        self.teller = {k: v.copy() for k, v in m[0].items()}
        self.eigen, self.D, self.gelegd = dict(m[1]), dict(m[2]), self._kopie_gelegd(m[3])

    def klasse(self, net):
        c = self.d["klasse"].get(net, "LV")
        return c if c in EIGEN else "LV"

    def _partner(self, net):
        pnaam = fase_partner(net)
        partner = next((n for n in self.d["klasse"] if pnaam and n.split("/")[-1] == pnaam), None)
        return partner, (self.d["klasse"].get(partner) if partner else None)

    def leg(self, net, eilanden, nog, zacht=False, pf=None):
        """Routeert alle eilanden van net; True als het net compleet is. zacht: andere gelegde sporen negeren.
        pf = (pfac, hist): PathFinder - andere gelegde sporen kosten i.p.v. te blokkeren."""
        R, d, edt = self.R, self.d, self.edt
        d_rand, binnen, keep, gnd_vlak = self.extra
        c = self.klasse(net)
        straf = toegang_straf(R, d, nog, net, edt) if c in HV_FAM and nog else None
        breedtes = [EIGEN[c][1]] + [w for w in (0.4, 0.3, 0.25, 0.2) if w < EIGEN[c][1]]
        if c in HV_FAM:
            breedtes = [0.3, 0.25]           # mA-stromen: smal houdt de HV-gangen vrij
        vd, vb = (0.8, 0.4) if (c in HV_FAM or c in ("P24", "P5")) else (float(os.environ.get("NETJES_VIA_D", "0.45")), float(os.environ.get("NETJES_VIA_DRILL", "0.25")))
        partner, pk = self._partner(net)
        D, teller = (self.basis[2], self.basis[0]) if (zacht or pf) else (self.D, self.teller)
        zk = (self.D, self.teller, pf[0], pf[1]) if pf else None
        eil = [list(e) for e in eilanden]
        rec = self.gelegd.setdefault(net, {"segs": [], "vias": [], "cellen": [], "compleet": False, "pad": [],
                                           "w": []})
        paden = []
        gedraaid = 0                 # hoeveel bronnen achter elkaar geen pad gaven
        while len(eil) > 1:
            pad = None
            kaders = [float(os.environ["DOOLHOF_KADER"]), None] if os.environ.get("DOOLHOF_KADER") else [None]
            for kd in kaders:
                # zonder kader (hele print, duur) alleen nog de smalste breedte proberen
                for w in (breedtes if (kd is not None or len(kaders) == 1) else breedtes[-1:]):
                    pad = zoek(R, D, teller, self.eigen, net, c, w, vd, eil, d_rand, binnen, keep, gnd_vlak, edt,
                               partner, pk, kd, straf, zk)
                    if pad:
                        break
                if pad:
                    break
            if not pad:
                if zacht:
                    return paden or None
                if gedraaid + 1 < len(eil):
                    # dit eiland zit vast: met een ander eiland als bron verder, zodat de rest wel verbonden raakt
                    eil = eil[1:] + eil[:1]
                    gedraaid += 1
                    continue
                rec["compleet"] = False
                return False
            gedraaid = 0
            segs, vs, doel, cellen_ = pad
            if zacht:
                paden.append((segs, vs, w))
            else:
                rec["pad"].append(cellen_); rec["w"].append(w)
                for s_ in segs:
                    s_.update({"net": net, "w": w}); rec["segs"].append(s_)
                for v in vs:
                    v.update({"net": net, "d": vd, "drill": vb}); rec["vias"].append(v)
                nieuw = [{"t": "spoor", "lay": s_["lay"], "a": s_["a"], "b": s_["b"], "w": w} for s_ in segs] + \
                        [{"t": "via", "p": v["p"], "d": vd} for v in vs]
                for it in nieuw:
                    cc = item_cellen(R, it)
                    for L in (LAGEN if it["t"] == "via" else [it["lay"]]):
                        np.add.at(self.teller[(c, L)], cc, 1)
                        self.eigen[(net, L)] = np.union1d(self.eigen.get((net, L), np.zeros(0, dtype=np.int64)), cc)
                        rec["cellen"].append((c, L, cc))
                for L in LAGEN:
                    self.D[(c, L)] = edt(self.teller[(c, L)] > 0)
            eil[0] = eil[0] + eil[doel] + [{"p": s_["a"], "lay": [s_["lay"]]} for s_ in segs]
            del eil[doel]
        if zacht:
            return paden
        rec["compleet"] = True
        return True

    def verwijder(self, net):
        rec = self.gelegd.pop(net, None)
        if not rec:
            return
        klassen = set()
        for c, L, cc in rec["cellen"]:
            np.subtract.at(self.teller[(c, L)], cc, 1)
            klassen.add((c, L))
        for L in LAGEN:
            self.eigen[(net, L)] = self.basis[1].get((net, L), np.zeros(0, dtype=np.int64))
        for c, L in klassen:
            self.D[(c, L)] = self.edt(self.teller[(c, L)] > 0)

    def blokkeerders(self, net, eilanden):
        """Welke gelegde netten zitten in de weg? Pad zoeken zonder andere sporen, dan kijken wie te dichtbij ligt."""
        paden = self.leg(net, eilanden, set(), zacht=True)
        if not paden:
            return None
        R, c = self.R, self.klasse(net)
        mask = {L: np.zeros(R.nx * R.ny, dtype=bool) for L in LAGEN}
        for segs, vs, w in paden:
            for s_ in segs:
                mask[s_["lay"]][item_cellen(R, {"t": "spoor", "a": s_["a"], "b": s_["b"], "w": w})] = True
            for v in vs:
                cc = item_cellen(R, {"t": "via", "p": v["p"], "d": 0.8})
                for L in LAGEN:
                    mask[L][cc] = True
        afst = {L: self.edt(mask[L]) for L in LAGEN}
        uit = []
        for n, rec in self.gelegd.items():
            if n == net:
                continue
            for k, L, cc in rec["cellen"]:
                if cc.size and afst[L][cc].min() < paar(c, k) + 0.4:
                    uit.append(n)
                    break
        return uit

    def conflicten(self):
        """Netten waarvan een gelegd pad nu (met alle andere netten erbij) te dicht bij ander koper ligt.
        Geeft {net: {laag: cellen}} terug."""
        R, edt = self.R, self.edt
        d_rand, binnen, keep, gnd_vlak = self.extra
        uit = {}
        for net, rec in self.gelegd.items():
            if not rec.get("pad"):
                continue
            c = self.klasse(net)
            partner, pk = self._partner(net)
            vd = 0.8 if (c in HV_FAM or c in ("P24", "P5")) else 0.6
            # het eigen gelegde koper aftrekken (niet wissen: ander koper op dezelfde cellen = kortsluiting moet
            # zichtbaar blijven); alleen de eigen pads (basis) gelden als eigen koper
            t_tmp, D_tmp = dict(self.teller), dict(self.D)
            geraakt = set()
            for k, L, cc in rec["cellen"]:
                if (k, L) not in geraakt:
                    t_tmp[(k, L)] = self.teller[(k, L)].copy(); geraakt.add((k, L))
                np.subtract.at(t_tmp[(k, L)], cc, 1)
            for kL in geraakt:
                D_tmp[kL] = edt(t_tmp[kL] > 0)
            e_tmp = dict(self.eigen)
            for L in LAGEN:
                e_tmp[(net, L)] = self.basis[1].get((net, L), np.zeros(0, dtype=np.int64))
            for w in set(rec["w"]):
                vrij, vok = blokkaart(R, D_tmp, t_tmp, e_tmp, net, c, w, vd, d_rand, binnen, keep, edt, partner, pk)
                for cellen_, ww in zip(rec["pad"], rec["w"]):
                    if ww != w:
                        continue
                    for i_, (li, idx) in enumerate(cellen_):
                        L = LAGEN[li]
                        if not vrij[L][idx]:
                            uit.setdefault(net, {}).setdefault(L, []).append(idx)
                        if i_ and cellen_[i_ - 1][0] != li and cellen_[i_ - 1][1] == idx and not vok[idx]:
                            for L2 in LAGEN:              # via: op alle lagen een conflict
                                uit.setdefault(net, {}).setdefault(L2, []).append(idx)
        return uit

    def uitvoer(self):
        sporen, vias = [], []
        for rec in self.gelegd.values():
            sporen += rec["segs"]; vias += rec["vias"]
        return sporen, vias


def blokkaart(R, D, teller, eigen, net, c, w, vd, d_rand, binnen, keep, edt, partner=None, pk=None, vrij_eigen=None):
    """Per laag: vrije cellen voor de hartlijn van een spoor (breedte w) van net, en waar een via (vd) mag."""
    N = R.nx * R.ny
    half = R.res / 2                 # + marge per paar: HV erbij 0,06 mm, LV onderling 0,04 (fijne steek bereikbaar)
    vrij, via_ok = {}, None
    for L in LAGEN:
        # afstand tot de eigen klasse zonder het eigen net (en de fasepartner apart, met 1,4 mm)
        own = eigen.get((net, L), np.zeros(0, dtype=np.int64))
        pc = eigen.get((partner, L), np.zeros(0, dtype=np.int64)) if partner else np.zeros(0, dtype=np.int64)
        aangepast = {}
        t = teller[(c, L)].copy()
        if own.size:
            t[own] = 0               # benadering: eigen cellen tellen niet mee (overlap met andere netten is zeldzaam)
        if pc.size and pk == c:
            t[pc] = 0
        aangepast[c] = edt(t > 0)
        if pc.size and pk != c:
            t2 = teller[(pk, L)].copy(); t2[pc] = 0
            aangepast[pk] = edt(t2 > 0)
        dk = edt(keep[L])                     # keepouts: ook de halve spoor-/viabreedte erbuiten houden
        blok = (d_rand < RAND + 0.05 + w / 2 + half) | ~binnen | (dk < 0.05 + w / 2 + half)
        vblok = (d_rand < RAND + 0.05 + vd / 2 + half) | ~binnen | (dk < 0.05 + vd / 2 + half)
        for (k, LL), Dk in D.items():
            if LL != L:
                continue
            Dx = aangepast.get(k, Dk)
            a = paar(c, k) + (MARGE if (c in HV_FAM or k in HV_FAM) else LV_MARGE) + EXTRA_MARGE
            blok |= Dx < a + w / 2 + half
            vblok |= Dx < a + vd / 2 + half
        if pc.size:
            pm = np.zeros(N, dtype=bool); pm[pc] = True
            Dp = edt(pm)
            blok |= Dp < FASE_PAAR_AFSTAND + MARGE + w / 2 + half
            vblok |= Dp < FASE_PAAR_AFSTAND + MARGE + vd / 2 + half
        if L == "I1":
            if c in HV_FAM:
                # HV niet op In1 (referentievlak / onder het eiland), behalve in DOOLHOF_HV_IN1-rechthoeken in het
                # relaisveld (daar ligt op In1 geen vlak): een vierde laag voor HV waar het blok vol zit
                toegestaan = np.zeros(N, dtype=bool)
                if os.environ.get("DOOLHOF_HV_IN1"):
                    xs_ = R.x0 + (np.arange(N) % R.nx) * R.res
                    ys_ = R.y0 + (np.arange(N) // R.nx) * R.res
                    for r_ in os.environ["DOOLHOF_HV_IN1"].split(";"):
                        x0_, y0_, x1_, y1_ = map(float, r_.split(","))
                        toegestaan |= (xs_ >= x0_) & (xs_ <= x1_) & (ys_ >= y0_) & (ys_ <= y1_)
                    if not os.environ.get("DOOLHOF_HV_IN1_DOOR_VLAK"):
                        toegestaan &= ~IN1_VLAK      # standaard niet door een vlak (wel met DOOLHOF_HV_IN1_DOOR_VLAK)
                blok |= ~toegestaan
            else:
                vlak = IN1_VLAK & ~LV_IN1_VRIJ if LV_IN1_VRIJ is not None else IN1_VLAK
                blok |= edt(vlak) < 0.5 + w / 2 + half
        if c == "LV" and HV_PAD_D is not None and os.environ.get("DOOLHOF_LV_ZONE"):   # alleen signaalnetten
            # LV blijft in het relaisveld ver van HV-pads (HV-banden vrij voor HV-sporen en -via's), behalve de
            # korte uitloop bij de eigen pad (die ligt zelf al >= 5 mm van HV)
            zone = float(os.environ["DOOLHOF_LV_ZONE"])
            eig = basis_eigen(net, L)
            uitloop = edt(eig) < 1.5 if eig.any() else np.zeros(N, dtype=bool)
            # alleen in 'HV-territorium': dichter bij een HV-pad dan bij een LV-pad
            blok |= (HV_PAD_D < zone) & (HV_PAD_D < LV_PAD_D) & ~uitloop & (np.arange(N) % R.nx >= REL_CEL)
        if c in HV_FAM and LV_PAD_D is not None and os.environ.get("DOOLHOF_HV_ZONE"):
            # spiegelbeeld: HV blijft uit LV-territorium in het relaisveld (de LED-/spoelbanden), zodat LV daar
            # via's en sporen kwijt kan
            zone = float(os.environ["DOOLHOF_HV_ZONE"])
            eig = basis_eigen(net, L)
            uitloop = edt(eig) < 1.5 if eig.any() else np.zeros(N, dtype=bool)
            blok |= (LV_PAD_D < zone) & (LV_PAD_D < HV_PAD_D) & ~uitloop & (np.arange(N) % R.nx >= REL_CEL)
        if c in HV_FAM and HV_VERBODEN is not None:
            eig = basis_eigen(net, L)
            uitloop = edt(eig) < 1.5 if eig.any() else np.zeros(N, dtype=bool)
            blok |= HV_VERBODEN[L] & ~uitloop
            if L == LAGEN[0]:
                vblok |= HV_VERBODEN["via"]
        if L == "I1":
            pass
        elif c not in HV_FAM and REL_CEL is not None and os.environ.get("DOOLHOF_LV_IN1") and \
                L in os.environ.get("DOOLHOF_LV_UIT", "F,B").split(","):
            # laagverdeling in het relaisveld: LV alleen op In1; op F/In2/B alleen een korte uitloop (via) bij de
            # eigen pad. HV en LV raken elkaar dan alleen nog bij die uitlopers.
            eig = basis_eigen(net, L)
            uitloop = edt(eig) < 1.2 if eig.any() else np.zeros(N, dtype=bool)
            blok |= (np.arange(N) % R.nx >= REL_CEL) & ~uitloop
        if vrij_eigen is not None:   # nabewerking: alleen pads/via's/knooppunten vrij, niet de oude sporen zelf
            ve = vrij_eigen.get(L)
            if ve is not None and ve.size:
                blok[ve] = False
        elif own.size:
            blok[own] = False        # eigen koper mag (begin- en eindpunt)
        vrij[L] = ~blok
        via_ok = ~vblok if via_ok is None else (via_ok & ~vblok)
    return vrij, via_ok


def zoek(R, D, teller, eigen, net, c, w, vd, eil, d_rand, binnen, keep, gnd_vlak, edt, partner=None, pk=None, kader=None,
         straf=None, zacht=None):
    """A*. zacht = (D_nu, teller_nu, pfac, hist): D/teller zijn dan alleen de vaste obstakels (hard); koper van
    andere gerouteerde netten kost pfac per cel (+ hist) in plaats van te blokkeren (PathFinder)."""
    N = R.nx * R.ny
    vrij, via_ok = blokkaart(R, D, teller, eigen, net, c, w, vd, d_rand, binnen, keep, edt, partner, pk)
    conflict = None
    if zacht:
        D_nu, t_nu, pfac, hist = zacht
        vrij2, via2 = blokkaart(R, D_nu, t_nu, eigen, net, c, w, vd, d_rand, binnen, keep, edt, partner, pk)
        conflict = {L: (vrij[L] & ~vrij2[L]).astype(np.float32) * pfac + hist[L] for L in LAGEN}
    if c in HV_FAM:
        via_ok &= ~gnd_vlak          # geen HV-via door het LV-GND-vlak op In1
    if os.environ.get("DOOLHOF_DIAG") == net:
        diag(R, vrij, via_ok, eil, net, w)
    # bron = eiland 0, doelen = de andere eilanden
    def cellen(anker):
        uit = []
        for a in anker:
            cx, cy = R.cel(*a["p"])
            if 0 <= cx < R.nx and 0 <= cy < R.ny:
                for L in a["lay"]:
                    uit.append((LAGEN.index(L), cy * R.nx + cx))
        return uit
    bron = cellen(eil[0])
    doel = {}
    for i, e in enumerate(eil[1:], 1):
        for li, idx in cellen(e):
            doel[(li, idx)] = i
    if not bron or not doel:
        return None
    dm = np.zeros(N, dtype=bool)
    for (li, idx) in doel:
        dm[idx] = True
    h = distance_transform_edt(~dm.reshape(R.ny, R.nx)).ravel().astype(np.float32)
    nl = len(LAGEN)
    g = np.full(nl * N, np.inf, dtype=np.float32)
    ouder = np.full(nl * N, -1, dtype=np.int64)
    heap = []
    for li, idx in bron:
        n = li * N + idx
        g[n] = 0
        heapq.heappush(heap, (h[idx], 0.0, n))
    nx = R.nx
    stappen = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
               (1, 1, 1.4142), (1, -1, 1.4142), (-1, 1, 1.4142), (-1, -1, 1.4142)]
    vr = [vrij[L] for L in LAGEN]
    if kader:
        # zoeken binnen een kader om de eilanden (+ marge): een vastgelopen net doorzoekt dan niet de hele print
        xs_ = [a["p"][0] for e in eil for a in e]; ys_ = [a["p"][1] for e in eil for a in e]
        kx0, ky0 = R.cel(min(xs_) - kader, min(ys_) - kader); kx1, ky1 = R.cel(max(xs_) + kader, max(ys_) + kader)
        km = np.zeros((R.ny, R.nx), dtype=bool)
        km[max(ky0, 0):max(ky1, 0) + 1, max(kx0, 0):max(kx1, 0) + 1] = True
        km = km.ravel()
        vr = [v & km for v in vr]
    st = [straf[L] for L in LAGEN] if straf else None
    if conflict is not None:
        st = [(st[i] if st else 0.0) + conflict[LAGEN[i]] for i in range(len(LAGEN))]
    if c not in HV_FAM and LV_IN1_VRIJ is not None:
        # tunnels door het GND-vlak op In1: mag, maar kost extra (zo kort mogelijk; het vlak blijft zo heel mogelijk)
        tun = np.where(LV_IN1_VRIJ & IN1_VLAK, float(os.environ.get("DOOLHOF_TUNNEL_KOST", "4")), 0.0).astype(np.float32)
        nul_ = np.zeros(N, dtype=np.float32)
        st = [(st[i] if st else nul_) + (tun if LAGEN[i] == "I1" else nul_) for i in range(len(LAGEN))]
    if c not in HV_FAM and REL_CEL is not None:
        # LV in het relaisveld liefst op In1: buitenlagen daar duurder (houdt de HV-gangen vrij)
        xs = np.arange(N) % R.nx
        extra = np.where(xs >= REL_CEL, 2.0, 0.0).astype(np.float32)
        nul = np.zeros(N, dtype=np.float32)
        st = [(st[i] if st else nul) + (extra if LAGEN[i] != "I1" else nul) for i in range(len(LAGEN))]
    vkost = None
    if c in HV_FAM and REL_CEL is not None and os.environ.get("DOOLHOF_HV_VIA_KOST"):
        # een HV-via in het relaisveld houdt op álle lagen (ook In1, de LV-laag daar) 5 mm vrij: duur maken
        xs = np.arange(N) % R.nx
        vkost = np.where(xs >= REL_CEL, float(os.environ["DOOLHOF_HV_VIA_KOST"]), VIA_KOST).astype(np.float32)
    gevonden, teller_ = None, 0
    while heap:
        f, gg, n = heapq.heappop(heap)
        if gg > g[n]:
            continue
        li, idx = divmod(n, N)
        if (li, idx) in doel and gg > 0:
            gevonden = n
            break
        teller_ += 1
        if teller_ > MAX_STAP:
            break
        y, x = divmod(idx, nx)
        for dx, dy, kost in stappen:
            xx, yy = x + dx, y + dy
            if 0 <= xx < nx and 0 <= yy < R.ny:
                j = yy * nx + xx
                if vr[li][j] or (li, j) in doel:
                    m = li * N + j
                    ng = gg + kost + (st[li][j] if st else 0.0)
                    if ng < g[m]:
                        g[m] = ng; ouder[m] = n
                        heapq.heappush(heap, (ng + h[j], ng, m))
        if via_ok[idx]:
            for lj in range(nl):
                if lj != li and vr[lj][idx]:
                    m = lj * N + idx
                    ng = gg + (vkost[idx] if vkost is not None else VIA_KOST) + (st[lj][idx] if st else 0.0)
                    if ng < g[m]:
                        g[m] = ng; ouder[m] = n
                        heapq.heappush(heap, (ng + h[idx], ng, m))
    if gevonden is None:
        return None
    pad = []
    n = gevonden
    while n >= 0:
        pad.append(divmod(n, N)); n = ouder[n]
    pad.reverse()
    # naar segmenten (zelfde laag en richting samenvoegen) en via's
    segs, vs = [], []
    i = 0
    while i < len(pad) - 1:
        li, a = pad[i]
        lj, b = pad[i + 1]
        if li != lj:
            y, x = divmod(a, nx)
            vs.append({"p": list(R.mm(x, y))})
            i += 1
            continue
        y0, x0 = divmod(a, nx); y1, x1 = divmod(b, nx)
        rich = (x1 - x0, y1 - y0)
        j = i + 1
        while j < len(pad) - 1 and pad[j + 1][0] == li:
            yA, xA = divmod(pad[j][1], nx); yB, xB = divmod(pad[j + 1][1], nx)
            if (xB - xA, yB - yA) != rich:
                break
            j += 1
        yE, xE = divmod(pad[j][1], nx)
        if (x0, y0) != (xE, yE):
            segs.append({"lay": LAGEN[li], "a": list(R.mm(x0, y0)), "b": list(R.mm(xE, yE))})
        i = j
    doel_eiland = doel[(pad[-1][0], pad[-1][1])]
    uniek = {tuple(v["p"]): v for v in vs}           # F -> In2 -> B op één plek is één via
    return segs, list(uniek.values()), doel_eiland, pad


def diag(R, vrij, via_ok, eil, net, w):
    """PNG per laag: zwart = geblokkeerd, wit = vrij, groen = bron, rood = doelen, blauw = via toegestaan."""
    for L in LAGEN:
        img = np.zeros((R.ny, R.nx, 3), dtype=np.uint8)
        v = vrij[L].reshape(R.ny, R.nx)
        img[v] = (230, 230, 230)
        img[v & via_ok.reshape(R.ny, R.nx)] = (200, 215, 255)
        for i, e in enumerate(eil):
            for a in e:
                cx, cy = R.cel(*a["p"])
                if L in a["lay"]:
                    img[max(cy - 4, 0):cy + 5, max(cx - 4, 0):cx + 5] = (0, 170, 0) if i == 0 else (220, 0, 0)
        naam = net.strip("/").replace("/", "_")
        Image.fromarray(img).save(f"/tmp/doolhof_{naam}_{L}.png")
    # bereikbaarheid: componenten per laag (8-buren), via via_ok-cellen tussen lagen samengevoegd
    from scipy.ndimage import label
    lab, base = {}, 0
    for L in LAGEN:
        l, k = label(vrij[L].reshape(R.ny, R.nx), structure=np.ones((3, 3)))
        lab[L] = np.where(l > 0, l + base, 0).ravel(); base += k
    ouder = list(range(base + 1))
    def wortel(i):
        while ouder[i] != i:
            ouder[i] = ouder[ouder[i]]; i = ouder[i]
        return i
    vo = via_ok
    for i, L in enumerate(LAGEN):
        for M in LAGEN[i + 1:]:
            m = vo & (lab[L] > 0) & (lab[M] > 0)
            for a_, b_ in set(zip(lab[L][m].tolist(), lab[M][m].tolist())):
                ra, rb = wortel(a_), wortel(b_)
                if ra != rb:
                    ouder[ra] = rb
    def comps(e):
        uit = set()
        for a in e:
            cx, cy = R.cel(*a["p"])
            for L in a["lay"]:
                v = lab[L][cy * R.nx + cx]
                if v:
                    uit.add(wortel(v))
        return uit
    cs = [comps(e) for e in eil]
    print("diag bereik: componenten per eiland", [sorted(c) for c in cs])
    wv = np.vectorize(wortel)
    for L in LAGEN:
        img = np.full((R.ny, R.nx, 3), 40, dtype=np.uint8)
        r = wv(lab[L]).reshape(R.ny, R.nx) * (lab[L].reshape(R.ny, R.nx) > 0)
        img[lab[L].reshape(R.ny, R.nx) > 0] = (200, 200, 200)
        for i, c in enumerate(cs):
            for v in c:
                img[r == v] = (90, 200, 90) if i == 0 else (230, 120, 120)
        Image.fromarray(img).save(f"/tmp/doolhof_{naam}_{L}_bereik.png")
    print("diag:", net, "w", w)


if __name__ == "__main__":
    main()
