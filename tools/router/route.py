"""Export naar Specctra DSN / import van Freerouting-SES.

  python3 tools/route.py export [--in2-plat]   -> build/pompcarrier.dsn
  python3 tools/route.py import [bestand.ses]  -> leest de SES in (standaard build/pompcarrier.ses) en slaat de PCB op

De router kent alleen afstanden per klasse(paar). De netklassen van KiCad zijn daarvoor te grof: de DRU staat tussen
buren in een HV-keten 1,3-1,4 mm toe en eist elders 2,5 mm (HV-HV) of 5 mm (HV-LV). De export bouwt daarom eigen
klassen op die de DRU-regels nabootsen (HVK: delerketens, HVG: HVGEN, HVCL/HVCH: onder-/bovenkant CW-ladder, HVF: de
fasen U/V/W_F, HV: overige hoogspanning, HVI: source-pad PhotoMOS) met een volledige afstandsmatrix. De DRC blijft
de scheidsrechter: wat de router fout doet, haalt tools/route_ronde.py weer weg.

In2 gaat standaard als signaallaag naar de router (de GND-vulling op In2 blijft in de PCB en vult na het importeren
om de sporen heen). In1 blijft het massieve referentievlak. Vastgezette sporen (IsLocked) gaan als vaste bedrading mee.
"""
import os, re, sys
import pcbnew
sys.path.insert(0, os.path.dirname(__file__))
import kilib

PROJ = kilib.PROJ
PCB = os.path.join(PROJ, kilib.NAAM + ".kicad_pcb")
BUILD = os.path.join(PROJ, "build")
os.makedirs(BUILD, exist_ok=True)

from regels import KETEN, CW_LAAG, CW_HOOG, HV_FAM, LV_FAM, EIGEN, klasse, paar


def herklasseer(txt, netklassen):
    i0 = txt.index("\n  (network")
    iw = txt.index("\n  (wiring")
    net = txt[i0:iw]
    # bestaande klassen (blokken op 4 spaties) en class_class-regels weghalen
    blokken = []
    i = 0
    while True:
        j = net.find("\n    (class ", i)
        if j < 0:
            break
        d, k = 0, j + 5
        while True:
            c = net[k]
            if c == "(":
                d += 1
            elif c == ")":
                d -= 1
                if d == 0:
                    break
            k += 1
        blokken.append((j, k + 1))
        i = k + 1
    for j, k in reversed(blokken):
        net = net[:j] + net[k:]
    net = re.sub(r"\n\s*\(class_class [^\n]*", "", net)
    # nieuwe indeling
    groep = {}
    for nm, kc in netklassen.items():
        groep.setdefault(klasse(nm, kc), []).append(nm)
    def q(s):
        return f'"{s}"' if re.search(r'[\s()"]', s) or s.startswith("unconnected") else s
    out = ""
    for k_, nets in sorted(groep.items()):
        clr, w = EIGEN[k_]
        via = "Via[0-3]_800:400_um" if (k_ in HV_FAM or k_ in ("P24", "P5")) else "Via[0-3]_600:300_um"
        out += f"\n    (class {k_} " + " ".join(q(x) for x in sorted(nets))
        out += f'\n      (circuit (use_via "{via}"))\n      (rule (width {round(w * 1000)}) (clearance {round(clr * 1000)}))\n    )'
    ks = sorted(groep)
    for a in range(len(ks)):
        for b in range(a, len(ks)):
            out += f"\n    (class_class (classes {ks[a]} {ks[b]}) (rule (clearance {round(paar(ks[a], ks[b]) * 1000)})))"
    ic = net.rfind(")")
    net = net[:ic].rstrip() + out + "\n  " + net[ic:]
    return txt[:i0] + net + txt[iw:], {k: len(v) for k, v in groep.items()}


def export(b, pad=None):
    # netklassen eerst uitlezen: na b.Remove() geeft de SWIG-laag van KiCad kapotte objecten terug
    netklassen = {n.GetNetname(): n.GetNetClassName() for n in b.GetNetsByName().values() if n.GetNetname()}
    if "--in2-plat" not in sys.argv:
        for z in [z for z in b.Zones() if not z.GetIsRuleArea() and z.GetLayer() == pcbnew.In2_Cu]:
            b.Remove(z)
        b.SetLayerType(pcbnew.In2_Cu, pcbnew.LT_SIGNAL)
    dsn = pad or os.path.join(BUILD, kilib.NAAM + ".dsn")
    ok = pcbnew.ExportSpecctraDSN(b, dsn)
    txt, telling = herklasseer(open(dsn).read(), netklassen)
    # de via's moeten in de bibliotheek staan; KiCad zet alleen de gebruikte maten erin
    for via in ("Via[0-3]_800:400_um", "Via[0-3]_600:300_um"):
        if f'(padstack "{via}"' not in txt:
            raise SystemExit(f"via {via} ontbreekt in de DSN")
    open(dsn, "w").write(txt)
    return ok, telling


if __name__ == "__main__":
    b = pcbnew.LoadBoard(PCB)
    if sys.argv[1] == "export":
        ok, telling = export(b)
        print("export", ok, telling)
    else:
        ses = sys.argv[2] if len(sys.argv) > 2 else os.path.join(BUILD, kilib.NAAM + ".ses")
        ok = pcbnew.ImportSpecctraSES(b, ses)
        pcbnew.ZONE_FILLER(b).Fill(b.Zones())
        print("import", ok)
        b.Save(PCB)
