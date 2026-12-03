"""Netjes herleggen: per net de sporen/via's weghalen en opnieuw routen met een router die op uiterlijk let.

Aangeroepen vanuit tools/doolhof.py (DOOLHOF_NETJES=1); de A* zelf zit in tools/astar_netjes.c (ctypes).
Anders dan de gewone doolhof-zoektocht:
  - elke laag heeft een voorkeursrichting (In2/In1 liggend, B.Cu staand, F.Cu licht liggend); schuin kost wat extra
  - elke draai kost (45 graden weinig, 90 meer, 135 bijna verboden): geen trapjes of zaagtanden meer
  - wie langs ander koper loopt (op afstand) betaalt minder: sporen gaan als bundel naast elkaar liggen
Een net krijgt zijn nieuwe sporen alleen als het daarmee volgens dezelfde maat (zonder bundelkorting) beter wordt.
Uitvoer {"netten", "sporen", "vias"} voor `doolhof_kicad.py vervang2`.
"""
import ctypes, json, math, os, sys, time
import numpy as np
from scipy.ndimage import distance_transform_edt

import __main__ as dh            # doolhof.py als hoofdprogramma: daar staan de globale kaarten

_lib = ctypes.CDLL(os.path.join(os.path.dirname(os.path.abspath(__file__)), "astar_netjes.so"))
_P = ctypes.c_void_p
_lib.zoek.restype = ctypes.c_int64
_lib.zoek.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, _P, _P, _P, _P, ctypes.c_float, _P, _P, _P,
                      ctypes.c_int64, _P, _P, _P, ctypes.c_int64, _P, ctypes.c_int64, _P]

RICHTING = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]
E = lambda k, d: float(os.environ.get(k, d))
T45, T90, T135 = E("NETJES_T45", 16), E("NETJES_T90", 48), E("NETJES_T135", 400)
DRAAI = np.array([0, T45, T90, T135, np.inf], dtype=np.float32)
DIAG = E("NETJES_DIAG", 1.15)          # schuin: factor bovenop wortel 2
TEGEN = E("NETJES_TEGEN", 1.5)         # tegen de voorkeursrichting in
BUNDEL = E("NETJES_BUNDEL", 0.3)       # meerprijs per stap als je niet langs ander koper loopt
VIA = E("NETJES_VIA", 40)
# voorkeur per laag: "H" liggend, "V" staand, "h" licht liggend
LEEG = bool(os.environ.get("NETJES_LEEG"))   # netten zonder sporen ook leggen (veld leeggehaald)
VOORKEUR = dict(x.split(":") for x in os.environ.get("NETJES_VOORKEUR", "F:h,I2:H,B:V,I1:-").split(","))


def stapprijs():
    st = np.zeros((len(dh.LAGEN), 8), dtype=np.float32)
    for li, L in enumerate(dh.LAGEN):
        v = VOORKEUR.get(L, "")
        for d, (dx, dy) in enumerate(RICHTING):
            if dx and dy:
                st[li, d] = 1.4142 * DIAG
            else:
                liggend = dy == 0
                tegen = (v == "H" and not liggend) or (v == "V" and liggend)
                st[li, d] = TEGEN if tegen else (1.2 if (v == "h" and not liggend) else 1.0)
    return st


STAP = None


def richting(dx, dy):
    n = max(abs(dx), abs(dy))
    if n == 0:
        return None
    sx, sy = int(np.sign(dx)), int(np.sign(dy))
    if dx and dy and abs(abs(dx) - abs(dy)) > 1e-6 * n:
        return -1                                   # scheef (geen 45-veelvoud)
    return RICHTING.index((sx, sy))


def maat(segs, vias, res):
    """Kosten van een spoorboom volgens het model (zonder bundelkorting), in cellen."""
    k = 0.0
    eind = {}
    for s in segs:
        li = dh.LAGEN.index(s["lay"])
        dx, dy = s["b"][0] - s["a"][0], s["b"][1] - s["a"][1]
        L = math.hypot(dx, dy) / res
        d = richting(dx, dy)
        if d is None:
            continue
        k += L * (1.4142 * DIAG * 1.1 if d == -1 else STAP[li, d] / (1.4142 if d % 2 else 1.0))
        for p, q in ((s["a"], s["b"]), (s["b"], s["a"])):
            key = (s["lay"], round(p[0], 3), round(p[1], 3))
            eind.setdefault(key, []).append((q[0] - p[0], q[1] - p[1]))
    for key, rs in eind.items():
        if len(rs) == 2:
            a1 = math.atan2(rs[0][1], rs[0][0]); a2 = math.atan2(rs[1][1], rs[1][0])
            hoek = abs((math.degrees(a1 - a2) + 180) % 360 - 180)   # 180 = rechtdoor
            draai = 180 - hoek
            if draai > 1:                                    # elke knik (ook een klein hoekje) is een bocht
                k += max(T45, np.interp(draai, [0, 45, 90, 135, 180], [0, T45, T90, T135, T135 * 2]))
    return k + VIA * len(vias)


def eilanden(R, items):
    """Vaste koperdelen van een net (pads + vaste fanout) als groepen: zelfde pad-id of overlappende cellen."""
    n = len(items)
    ouder = list(range(n))
    def w(i):
        while ouder[i] != i:
            ouder[i] = ouder[ouder[i]]; i = ouder[i]
        return i
    cel = []
    for it in items:
        c = dh.item_cellen(R, it)
        lays = dh.LAGEN if it["t"] == "via" else [it["lay"]]
        cel.append({(L, int(x)) for L in lays for x in c})
    pid = {}
    for i, it in enumerate(items):
        if it.get("pid"):
            if it["pid"] in pid:
                ouder[w(i)] = w(pid[it["pid"]])
            else:
                pid[it["pid"]] = i
    for i in range(n):
        for j in range(i + 1, n):
            if w(i) != w(j) and cel[i] & cel[j]:
                ouder[w(i)] = w(j)
    groep = {}
    for i in range(n):
        groep.setdefault(w(i), set()).update(cel[i])
    return list(groep.values())


def netjes(R, d, teller, eigen, D, d_rand, binnen, keep, gnd_vlak, edt):
    global STAP
    STAP = stapprijs()
    res = R.res
    N = R.nx * R.ny
    nl = len(dh.LAGEN)
    zonenetten = set(os.environ.get("NETJES_ZONENETTEN", "GND,GND_ISO").split(","))
    alleen = set(os.environ["DOOLHOF_NETTEN"].split(",")) if os.environ.get("DOOLHOF_NETTEN") else None
    per_net = {}
    for it in d["items"]:
        if it["net"]:
            per_net.setdefault(it["net"], []).append(it)
    def klasse(net):
        c = d["klasse"].get(net, "LV")
        return c if c in dh.EIGEN else "LV"
    kandidaten = []
    for net, its in per_net.items():
        if net in zonenetten or net.startswith("unconnected") or net.split("/")[-1] in zonenetten:
            continue
        if alleen is not None and net not in alleen:
            continue
        if alleen is None and klasse(net) in dh.HV_FAM and not os.environ.get("NETJES_HV"):
            continue
        los = [it for it in its if it["t"] in ("spoor", "via") and not it.get("vast")]
        if not los and not LEEG:
            continue
        kandidaten.append(net)
    # lelijkste eerst: hoogste maat per mm hemelsbreed
    def oud_maat(net):
        its = per_net[net]
        return maat([it for it in its if it["t"] == "spoor" and not it.get("vast")],
                    [it for it in its if it["t"] == "via" and not it.get("vast")], res)
    def omvang(net):
        ps = [q for it in per_net[net] if it["t"] == "pad" for pl in it["poly"] for q in pl] or [[0, 0]]
        xs, ys = [p[0] for p in ps], [p[1] for p in ps]
        return max(xs) - min(xs) + max(ys) - min(ys)
    if LEEG:
        # leeg veld: korte netten eerst (die liggen dan recht), lange daarna eromheen; of andersom
        vg = os.environ.get("NETJES_VOLGORDE", "kort")
        if vg == "hv":
            # HV eerst (die hebben de meeste ruimte nodig), lang voor kort; daarna LV kort voor lang
            kandidaten.sort(key=lambda n: (0, -omvang(n)) if klasse(n) in dh.HV_FAM else (1, omvang(n)))
        else:
            kandidaten.sort(key=omvang, reverse=vg == "lang")
    else:
        kandidaten.sort(key=oud_maat, reverse=True)
    print(f"netjes: {len(kandidaten)} netten", flush=True)

    # cellen per los item (om weg te halen / terug te zetten)
    def cellen_van(it):
        c = dh.item_cellen(R, it)
        return [(L, c) for L in (dh.LAGEN if it["t"] == "via" else [it["lay"]])]
    xs_all = np.arange(N) % R.nx
    nul = np.zeros(N, dtype=np.float32)
    uit_sporen, uit_vias, uit_netten = [], [], []
    t0 = time.time()
    winst = 0.0
    gelegd, mislukt = {}, []          # LEEG: wat deze ronde gelegd heeft, en wat niet lukte

    def probeer(net, c, los, vast):
        """Eén net leggen op de huidige kaarten; geeft (gelukt, sporen, via's)."""
        groepen = eilanden(R, vast)
        nieuw_segs, nieuw_vias, gelukt = [], [], len(groepen) > 1
        if gelukt:
            partner, pk = None, None
            pnaam = dh.fase_partner(net)
            if pnaam:
                partner = next((n for n in d["klasse"] if n.split("/")[-1] == pnaam), None)
                pk = d["klasse"].get(partner) if partner else None
            w = dh.EIGEN[c][1]
            ws = [x for x in los if x["t"] == "spoor"]
            if ws:
                w = max(min(x["w"] for x in ws), min(w, max(x["w"] for x in ws)))   # niet breder dan het was
            vd, vb = (0.8, 0.4) if (c in dh.HV_FAM or c in ("P24", "P5")) else (E("NETJES_VIA_D", 0.45), E("NETJES_VIA_DRILL", 0.25))
            w_oud = min((x["w"] for x in ws), default=w)
            # NETJES_GANG=0: geen terugval op de gang van de oude route (die gang is 2 cellen breed en laat een spoor
            # tot een halve cel naar de buren schuiven: afstandsfouten). Een net zonder vrij pad houdt dan zijn oude route.
            gang_mag = os.environ.get("NETJES_GANG", "1") != "0"
            # eerst de klassebreedte, dan de (smallere) breedte van de oude route met volle afstandscontrole, pas
            # dan (als dat mag) de gang van de oude route
            pogingen = ([(w, False)] + ([(w_oud, False)] if w_oud < w - 1e-6 else []) +
                        ([(min(w, w_oud), True)] if gang_mag else [])) if los else \
                [(w, False)] + ([(0.3, False)] if c in dh.HV_FAM and w > 0.3 else [])
            for w, gang in pogingen:
                nieuw_segs, nieuw_vias, gelukt = [], [], True
                vrij, via_ok = dh.blokkaart(R, D, teller, eigen, net, c, w, vd, d_rand, binnen, keep, edt, partner, pk)
                if os.environ.get("NETJES_DIAGNOSE") == net:
                    from PIL import Image as _I
                    for L in dh.LAGEN:
                        img = np.zeros((R.ny, R.nx, 3), dtype=np.uint8)
                        img[vrij[L].reshape(R.ny, R.nx)] = (230, 230, 230)
                        img[(vrij[L] & via_ok).reshape(R.ny, R.nx)] = (200, 215, 255)
                        for gi, g in enumerate(groepen):
                            for (LL, x) in g:
                                if LL == L: img[x // R.nx, x % R.nx] = (0, 170, 0) if gi == 0 else (220, 0, 0)
                        _I.fromarray(img).save(os.environ.get("NETJES_DIAG_DIR", "/tmp") + "/diag_%s_%s.png" % (net.strip("/").replace("/", "_"), L))
                    print("    diag: groepen", len(groepen), [len(g) for g in groepen], "vrij", {L: int(vrij[L].sum()) for L in dh.LAGEN}, "via_ok", int(via_ok.sum()), flush=True)
                if c in dh.HV_FAM:
                    via_ok = via_ok & ~gnd_vlak
                if os.environ.get("NETJES_GEEN_VIA_IN_PAD", "1") == "1":
                    # geen via in (of tegen) een eigen gesoldeerde SMD-pad: minstens 0,1 mm soldeermaskerdam ertussen
                    pm = np.zeros(N, dtype=bool)
                    for it in per_net.get(net, []):
                        if it["t"] == "pad" and it["lay"] in ("F", "B"):
                            pm[dh.item_cellen(R, it)] = True
                    if pm.any():
                        dpad = distance_transform_edt(~pm.reshape(R.ny, R.nx)).ravel() * res
                        via_ok = via_ok & (dpad > vd / 2 + 0.1)
                if gang:
                    # terugval: de hartlijn van de oude route mag altijd (die was goedgekeurd); het net mag die gang
                    # dan stukje voor stukje hergebruiken waar het nergens anders langs kan
                    for it in los:
                        if it["t"] == "spoor":
                            vrij[it["lay"]][dh.item_cellen(R, dict(it, w=2 * R.res))] = True
                        else:
                            cx, cy = R.cel(*it["p"]); j = cy * R.nx + cx
                            via_ok[j] = True
                            for L in dh.LAGEN:
                                vrij[L][j] = True
                # extra kosten: tunnels door het In1-vlak, relaisveld (zoals doolhof.zoek) en de bundelkorting
                extra = np.zeros((nl, N), dtype=np.float32)
                for li, L in enumerate(dh.LAGEN):
                    v = vrij[L]
                    langs = distance_transform_edt(v.reshape(R.ny, R.nx)).ravel() <= 2.01   # <= 2 cellen van 'bezet'
                    extra[li] = np.where(langs, 0.0, BUNDEL)
                    if L == "I2":
                        extra[li] += E("NETJES_I2_KOST", 0)      # Mesh3310: In2 is het 3V3-vlak, liefst niet
                    if c not in dh.HV_FAM and dh.LV_IN1_VRIJ is not None and L == "I1":
                        extra[li] += np.where(dh.LV_IN1_VRIJ & dh.IN1_VLAK, E("DOOLHOF_TUNNEL_KOST", 4), 0.0)
                    if c not in dh.HV_FAM and dh.REL_CEL is not None and L != "I1":
                        extra[li] += np.where(xs_all >= dh.REL_CEL, 2.0, 0.0)
                vrij_a = np.stack([vrij[L] for L in dh.LAGEN]).astype(np.uint8)
                via_a = via_ok.astype(np.uint8)
                bron = groepen[0]
                rest = list(groepen[1:])
                while rest and gelukt:
                    pad = None
                    for marge in (6.0, 20.0, 1000.0):
                        pad = verbind(R, vrij_a, via_a, extra, bron, rest, marge)
                        if pad:
                            break
                    if not pad:
                        gelukt = False
                        break
                    knopen, doel_i = pad
                    knopen = vias_samen(R, knopen, vrij_a, vd)
                    if knopen is None:
                        gelukt = False
                        break
                    segs, vs = naar_segmenten(R, knopen)
                    for s in segs:
                        s.update({"net": net, "w": w})
                    for v in vs:
                        v.update({"net": net, "d": vd, "drill": vb})
                    nieuw_segs += segs; nieuw_vias += vs
                    bron = bron | rest[doel_i] | {(dh.LAGEN[li], int(cc)) for li, cc in knopen}
                    for v in vs:
                        cx, cy = R.cel(*v["p"])
                        bron |= {(L, cy * R.nx + cx) for L in dh.LAGEN}
                    del rest[doel_i]
                if gelukt:
                    break
        return gelukt, nieuw_segs, nieuw_vias

    for ni, net in enumerate(kandidaten):
        c = klasse(net)
        its = per_net[net]
        los = [it for it in its if it["t"] in ("spoor", "via") and not it.get("vast")]
        vast = [it for it in its if not (it["t"] in ("spoor", "via") and not it.get("vast"))]
        k_it = lambda it: it["k"] if it["k"] in dh.EIGEN else "NC"
        oud = maat([it for it in los if it["t"] == "spoor"], [it for it in los if it["t"] == "via"], res) if los else math.inf
        # oude sporen eruit
        geraakt = set()
        for it in los:
            for L, cc in cellen_van(it):
                np.subtract.at(teller[(k_it(it), L)], cc, 1); geraakt.add((k_it(it), L))
        eigen_oud = {L: eigen.get((net, L)) for L in dh.LAGEN}
        for L in dh.LAGEN:
            v = [dh.item_cellen(R, it) for it in vast if it["t"] == "via" or it.get("lay") == L]
            eigen[(net, L)] = np.unique(np.concatenate(v)) if v else np.zeros(0, dtype=np.int64)
        D_oud = {kL: D[kL] for kL in geraakt}
        for kL in geraakt:
            D[kL] = edt(teller[kL] > 0)
        gelukt, nieuw_segs, nieuw_vias = probeer(net, c, los, vast)
        nieuw = maat(nieuw_segs, nieuw_vias, res) if gelukt else math.inf
        beter = gelukt and (nieuw < oud - 1.0 or bool(os.environ.get("NETJES_FORCEER")))   # FORCEER: ook als de oude route goedkoper is (bv. oude route in een nieuwe keepout)
        if beter:
            uit_netten.append(net); uit_sporen += nieuw_segs; uit_vias += nieuw_vias
            winst += (oud - nieuw) if los else 0
            plaats = [{"t": "spoor", "lay": s["lay"], "a": s["a"], "b": s["b"], "w": s["w"], "k": c} for s in nieuw_segs] + \
                     [{"t": "via", "p": v["p"], "d": v["d"], "k": c} for v in nieuw_vias]
        else:
            plaats = los
        if LEEG:
            if beter:
                gelegd[net] = plaats
            elif not los:
                mislukt.append(net)
        for it in plaats:
            for L, cc in cellen_van(it):
                np.add.at(teller[(k_it(it), L)], cc, 1); geraakt.add((k_it(it), L))
        for L in dh.LAGEN:
            e = [eigen[(net, L)]] + [dh.item_cellen(R, it) for it in plaats if it["t"] == "via" or it.get("lay") == L]
            eigen[(net, L)] = np.unique(np.concatenate(e))
        for kL in geraakt:
            D[kL] = edt(teller[kL] > 0)
        print(f"[{ni + 1}/{len(kandidaten)} {time.time() - t0:.0f}s] {net}: {oud:.0f} -> "
              f"{'mislukt' if not gelukt else f'{nieuw:.0f}'} {'NIEUW' if beter else 'oud'}", flush=True)
        if (ni + 1) % 10 == 0 or ni + 1 == len(kandidaten):
            json.dump({"netten": uit_netten, "sporen": uit_sporen, "vias": uit_vias}, open(sys.argv[2], "w"))
    def bewaar():
        un = list(gelegd)
        us = [dict(it, net=n) for n, its in gelegd.items() for it in its if it["t"] == "spoor"]
        uv = [dict(it, net=n, drill=0.4 if it["d"] >= 0.8 else E("NETJES_VIA_DRILL", 0.25)) for n, its in gelegd.items()
              for it in its if it["t"] == "via"]
        json.dump({"netten": un, "sporen": us, "vias": uv}, open(sys.argv[2], "w"))
    if LEEG:
        bewaar()
    if LEEG and mislukt:
        ripup(R, d, teller, eigen, D, edt, per_net, klasse, cellen_van, probeer, gelegd, mislukt, t0, bewaar)
        uit_netten = list(gelegd)
        uit_sporen = [dict(it, net=n) for n, its in gelegd.items() for it in its if it["t"] == "spoor"]
        uit_vias = [dict(it, net=n, drill=0.4 if it["d"] >= 0.8 else E("NETJES_VIA_DRILL", 0.25)) for n, its in gelegd.items()
                    for it in its if it["t"] == "via"]
    json.dump({"netten": uit_netten, "sporen": uit_sporen, "vias": uit_vias}, open(sys.argv[2], "w"))
    print(f"netjes klaar: {len(uit_netten)} van {len(kandidaten)} netten nieuw, winst {winst:.0f}", flush=True)


def ripup(R, d, teller, eigen, D, edt, per_net, klasse, cellen_van, probeer, gelegd, mislukt, t0, bewaar=None):
    """Vastgelopen netten (veld leeg begonnen): zoek het pad alsof de nieuwe sporen er niet zijn, haal de netten weg
    die daar te dicht bij liggen, leg eerst het vastgelopen net en daarna de weggehaalde opnieuw."""
    k_it = lambda it: it["k"] if it["k"] in dh.EIGEN else "NC"
    vast_van = lambda net: [it for it in per_net[net] if not (it["t"] in ("spoor", "via") and not it.get("vast"))]

    def haal(netten):
        geraakt = set()
        weg = {}
        for n in netten:
            its = gelegd.pop(n)
            weg[n] = its
            for it in its:
                for L, cc in cellen_van(it):
                    np.subtract.at(teller[(k_it(it), L)], cc, 1); geraakt.add((k_it(it), L))
            vast = vast_van(n)
            for L in dh.LAGEN:
                v = [dh.item_cellen(R, it) for it in vast if it["t"] == "via" or it.get("lay") == L]
                eigen[(n, L)] = np.unique(np.concatenate(v)) if v else np.zeros(0, dtype=np.int64)
        for kL in geraakt:
            D[kL] = edt(teller[kL] > 0)
        return weg

    def zet(plaatsen):
        geraakt = set()
        for n, its in plaatsen.items():
            gelegd[n] = its
            for it in its:
                for L, cc in cellen_van(it):
                    np.add.at(teller[(k_it(it), L)], cc, 1); geraakt.add((k_it(it), L))
            for L in dh.LAGEN:
                e = [eigen[(n, L)]] + [dh.item_cellen(R, it) for it in its if it["t"] == "via" or it.get("lay") == L]
                eigen[(n, L)] = np.unique(np.concatenate(e))
        for kL in geraakt:
            D[kL] = edt(teller[kL] > 0)

    def items(c, segs, vias):
        return [{"t": "spoor", "lay": s["lay"], "a": s["a"], "b": s["b"], "w": s["w"], "k": c} for s in segs] + \
               [{"t": "via", "p": v["p"], "d": v["d"], "k": c} for v in vias]

    def leg(n):
        c = klasse(n)
        ok, segs, vias = probeer(n, c, [], vast_van(n))
        if ok:
            zet({n: items(c, segs, vias)})
        return ok

    N = R.nx * R.ny
    for ronde in range(int(E("NETJES_RIPUP", 4))):
        nog = []
        for f in list(mislukt):
            if f in gelegd:
                continue
            c = klasse(f)
            # pad zonder de nieuwe sporen van anderen
            alles = haal(list(gelegd))
            ok, segs, vias = probeer(f, c, [], vast_van(f))
            zet(alles)
            if not ok:
                print(f"  ripup {f}: ook zonder de nieuwe sporen geen pad", flush=True)
                nog.append(f)
                continue
            mask = {L: np.zeros(N, dtype=bool) for L in dh.LAGEN}
            for it in items(c, segs, vias):
                for L, cc in cellen_van(it):
                    mask[L][cc] = True
            afst = {L: edt(mask[L]) if mask[L].any() else None for L in dh.LAGEN}
            blok = []
            for n, its in gelegd.items():
                k = klasse(n)
                for it in its:
                    if any(afst[L] is not None and cc.size and afst[L][cc].min() < dh.paar(c, k) + 0.15
                           for L, cc in cellen_van(it)):
                        blok.append(n); break
            weg = haal(blok)
            ok = leg(f)
            if not ok:
                nog.append(f)
            for n in sorted(weg, key=lambda n: len(weg[n])):
                if not leg(n):
                    nog.append(n)
            print(f"  ripup {ronde + 1} {f}: {'gelegd' if ok else 'mislukt'}, {len(blok)} weggehaald, "
                  f"{sum(1 for n in weg if n not in gelegd)} daarvan niet terug [{time.time() - t0:.0f}s]", flush=True)
        mislukt[:] = list(dict.fromkeys(n for n in nog if n not in gelegd))
        print(f"ripup ronde {ronde + 1}: nog {len(mislukt)} vast: {mislukt}", flush=True)
        if bewaar:
            bewaar()
        if not mislukt:
            break



def verbind(R, vrij_a, via_a, extra, bron, rest, marge):
    """Eén verbinding van de bron-cellen naar het dichtstbijzijnde andere eiland, binnen een venster."""
    nl = len(dh.LAGEN)
    alle = list(bron) + [x for g in rest for x in g]
    xs = [cc % R.nx for _, cc in alle]; ys = [cc // R.nx for _, cc in alle]
    m = int(marge / R.res)
    x0, x1 = max(min(xs) - m, 0), min(max(xs) + m, R.nx - 1)
    y0, y1 = max(min(ys) - m, 0), min(max(ys) + m, R.ny - 1)
    wx, wy = x1 - x0 + 1, y1 - y0 + 1
    Nw = wx * wy
    def lokaal(cc):
        return (cc // R.nx - y0) * wx + (cc % R.nx - x0)
    v3 = vrij_a.reshape(nl, R.ny, R.nx)[:, y0:y1 + 1, x0:x1 + 1]
    vr = np.ascontiguousarray(v3).reshape(nl, Nw)
    vo = np.ascontiguousarray(via_a.reshape(R.ny, R.nx)[y0:y1 + 1, x0:x1 + 1]).ravel()
    ex = np.ascontiguousarray(extra.reshape(nl, R.ny, R.nx)[:, y0:y1 + 1, x0:x1 + 1]).reshape(nl, Nw)
    doel = np.zeros(Nw, dtype=np.int16)
    doel_laag = np.zeros(Nw, dtype=np.uint8)
    for gi, g in enumerate(rest, 1):
        for L, cc in g:
            j = lokaal(cc)
            doel[j] = gi; doel_laag[j] |= 1 << dh.LAGEN.index(L)
    # bron-cellen zijn ook vrij (eigen koper)
    bron_l = np.array([dh.LAGEN.index(L) * Nw + lokaal(cc) for L, cc in bron], dtype=np.int64)
    vr.reshape(-1)[bron_l] = 1
    h = distance_transform_edt((doel == 0).reshape(wy, wx)).ravel().astype(np.float32)
    maxpad = 400000
    pad = np.zeros(maxpad, dtype=np.int64)
    doel_uit = np.zeros(1, dtype=np.int32)
    n = _lib.zoek(wx, wy, nl, vr.ctypes.data, vo.ctypes.data, ex.ctypes.data, None, ctypes.c_float(VIA),
                  STAP.ctypes.data, DRAAI.ctypes.data, h.ctypes.data, len(bron_l), bron_l.ctypes.data,
                  doel.ctypes.data, doel_laag.ctypes.data, int(E("NETJES_MAXSTAP", 100e6)), pad.ctypes.data, maxpad,
                  doel_uit.ctypes.data)
    if n <= 0 or n > maxpad:
        if os.environ.get("NETJES_DEBUG"):
            print(f"    venster {wx}x{wy} marge {marge}: geen pad (n={n})", flush=True)
        return None
    knopen = []
    for s in pad[:n][::-1]:
        li, j = divmod(int(s), Nw)
        knopen.append((li, (j // wx + y0) * R.nx + (j % wx + x0)))
    return knopen, int(doel_uit[0]) - 1


def vias_samen(R, knopen, vrij_a, vd):
    """Twee laagwissels vlak na elkaar (gat-tot-gatafstand) worden één via: het korte tussenstuk gaat naar de
    eindlaag (of de beginlaag). Lukt dat niet, dan None."""
    N = R.nx * R.ny
    grens = (vd + 0.3) / R.res
    for _ in range(50):
        wissel = [i for i in range(1, len(knopen)) if knopen[i][0] != knopen[i - 1][0]]
        fout = None
        for a, b in zip(wissel, wissel[1:]):
            pa, pb = knopen[a][1], knopen[b][1]
            if math.hypot(pa % R.nx - pb % R.nx, pa // R.nx - pb // R.nx) < grens:
                fout = (a, b); break
        if not fout:
            return knopen
        a, b = fout
        L1, L3 = knopen[a - 1][0], knopen[b][0]
        midden = range(a, b)                      # knopen[a..b-1] liggen op de tussenlaag
        gelukt = False
        for L in ([L1] if L1 == L3 else [L3, L1]):
            if all(vrij_a[L, knopen[i][1]] for i in midden):
                knopen = knopen[:a] + [(L, knopen[i][1]) for i in midden] + knopen[b:]
                gelukt = True; break
        if not gelukt:
            return None
    return None


def naar_segmenten(R, knopen):
    segs, vs = [], []
    nx = R.nx
    i = 0
    while i < len(knopen) - 1:
        li, a = knopen[i]
        lj, b = knopen[i + 1]
        if li != lj:
            y, x = divmod(a, nx)
            vs.append({"p": list(R.mm(x, y))})
            i += 1
            continue
        y0, x0 = divmod(a, nx); y1, x1 = divmod(b, nx)
        rich = (x1 - x0, y1 - y0)
        j = i + 1
        while j < len(knopen) - 1 and knopen[j + 1][0] == li:
            yA, xA = divmod(knopen[j][1], nx); yB, xB = divmod(knopen[j + 1][1], nx)
            if (xB - xA, yB - yA) != rich:
                break
            j += 1
        yE, xE = divmod(knopen[j][1], nx)
        if (x0, y0) != (xE, yE):
            segs.append({"lay": dh.LAGEN[li], "a": list(R.mm(x0, y0)), "b": list(R.mm(xE, yE))})
        i = j
    uniek = {tuple(v["p"]): v for v in vs}
    return segs, list(uniek.values())
