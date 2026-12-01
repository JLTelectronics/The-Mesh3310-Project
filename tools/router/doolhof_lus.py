"""Herstel-lus voor vastgelopen netten: wie zit in de weg -> die netten los -> samen opnieuw routen -> DRC-keuring.
Elke ronde begint van de beste print tot nu toe; een ronde die meer open netten oplevert wordt teruggedraaid.

  python tools/doolhof_lus.py <werkmap> <rondes> [soort]      # soort: hvrel (standaard) of lv

Draait met de Python van de router (numpy/scipy); KiCad-stappen gaan via de Python van KiCad. Instellingen van de
router (DOOLHOF_HV_VERBODEN, DOOLHOF_HV_VIA_KOST, ...) komen uit de omgeving.
"""
import json, os, re, shutil, subprocess, sys

HIER = os.path.dirname(os.path.abspath(__file__))
import kilib
PROJ = kilib.PROJ
PCB = os.path.join(PROJ, kilib.NAAM + ".kicad_pcb")
_KP_MAC = "/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3"
KP = _KP_MAC if os.path.exists(_KP_MAC) else "/usr/bin/python3"      # Linux: pcbnew zit in de systeem-python
sys.path.insert(0, HIER)
from regels import HV_FAM


def kicad(*args):
    r = subprocess.run([KP, os.path.join(HIER, args[0]), *args[1:]], capture_output=True, text=True, cwd=PROJ)
    return "\n".join(l for l in (r.stdout + r.stderr).splitlines() if "leak" not in l and "Debug" not in l
                     and "assert" not in l)


def router(inp, uit, env):
    e = dict(os.environ, **env)
    r = subprocess.run([sys.executable, os.path.join(HIER, "doolhof.py"), inp, uit, os.environ.get("LUS_RES", "0.1")], capture_output=True,
                       text=True, cwd=PROJ, env=e)
    return r.stdout + r.stderr


def laatste(uit):
    """Laatste regel van een uitvoer; leeg mag (op 07-10 brak een lege 'vervang' de lus midden in een ronde af)."""
    r = uit.strip().splitlines()
    return r[-1] if r else "(geen uitvoer)"


def open_netten(exp, soort):
    d = json.load(open(exp))
    x = d["bbox"][0] + float(os.environ.get("DOOLHOF_XRELAIS", "112"))
    uit = []
    for n, e in d["ankers"].items():
        hv = d["klasse"].get(n) in HV_FAM
        if soort == "alles":
            uit.append(n)
        elif soort == "lv" and not hv:
            uit.append(n)
        elif soort == "hvrel" and (hv or any(a["p"][0] > x for i in e for a in i)):
            uit.append(n)
    return sorted(uit)


def main():
    werk, rondes = sys.argv[1], int(sys.argv[2])
    soort = sys.argv[3] if len(sys.argv) > 3 else "hvrel"
    os.makedirs(werk, exist_ok=True)
    beste_pcb = os.path.join(werk, "beste.kicad_pcb")
    shutil.copy(PCB, beste_pcb)
    try:
        ronden(werk, rondes, soort, beste_pcb)
    finally:
        shutil.copy(beste_pcb, PCB)      # ook na een fout: nooit een print halverwege een ronde laten staan


def ronden(werk, rondes, soort, beste_pcb):
    exp = os.path.join(werk, "exp0.json")
    print(kicad("doolhof_kicad.py", "export", exp), flush=True)
    beste = open_netten(exp, soort)
    print(f"start: {len(beste)} open: {beste}", flush=True)
    breed = 3                        # hoeveel blokkeerders per vastgelopen net; groeit na een mislukte ronde
    for r in range(1, rondes + 1):
        if not beste:
            break
        klasse = json.load(open(exp))["klasse"]
        uit = router(exp, "/dev/null", {"DOOLHOF_WIE": "1", "DOOLHOF_NETTEN": ",".join(beste)})
        los = set()
        for m in re.finditer(r"^wie (\S+): \[(.*)\]$", uit, re.M):
            treffers = re.findall(r"\('([^']+)', (\d+)\)", m.group(2))
            # de netten die het meest in de weg zitten (GND/GND_ISO zijn vlak-fanout: die laten we liggen)
            los |= {n for n, _ in treffers[:breed] if n not in ("GND", "GND_ISO")
                    and not (os.environ.get("LUS_GEEN_HV") and klasse.get(n) in HV_FAM)}
        los -= set(beste)
        print(f"ronde {r}: los {sorted(los)}", flush=True)
        if los:
            print(kicad("losmaken.py", ",".join(sorted(los))), flush=True)
        exp_r = os.path.join(werk, f"exp{r}.json")
        print(kicad("doolhof_kicad.py", "export", exp_r), flush=True)
        res = os.path.join(werk, f"route{r}.json")
        netten = sorted(set(beste) | los)
        uit = router(exp_r, res, {"DOOLHOF_NETTEN": ",".join(netten), "DOOLHOF_EERST": ",".join(beste),
                                  "DOOLHOF_SCHUD": "1", "DOOLHOF_POGINGEN": os.environ.get("LUS_POGINGEN", "5"),
                                  "DOOLHOF_RIPUP": os.environ.get("LUS_RIPUP", "1")})
        print("\n".join(l for l in uit.splitlines() if l.startswith(("poging", "rip-up", "klaar"))), flush=True)
        print(kicad("doolhof_kicad.py", "import", res), flush=True)
        if os.environ.get("LUS_GLAD"):
            # de net gelegde netten meteen gladtrekken: minder trapjes = meer ruimte voor de volgende ronde
            exp_g = os.path.join(werk, f"exp{r}g.json")
            print(kicad("doolhof_kicad.py", "export", exp_g), flush=True)
            glad = os.path.join(werk, f"glad{r}.json")
            print(laatste(router(exp_g, glad, {"DOOLHOF_GLAD": "1", "DOOLHOF_EXTRA_MARGE": "0.03",
                                               "DOOLHOF_NETTEN": ",".join(netten)})), flush=True)
            print(laatste(kicad("doolhof_kicad.py", "vervang", glad, exp_g)), flush=True)
        exp_n = os.path.join(werk, f"exp{r}n.json")
        print(kicad("doolhof_kicad.py", "export", exp_n), flush=True)
        nu = open_netten(exp_n, soort)
        print(f"ronde {r}: {len(nu)} open: {nu}", flush=True)
        def score(lijst):                # minder open is beter; bij gelijk aantal: minder HV open
            k = json.load(open(exp_n))["klasse"]
            return (len(lijst), sum(1 for n in lijst if k.get(n) in HV_FAM))
        if score(nu) < score(beste) or (score(nu) == score(beste) and nu != beste):
            # gelijke score maar andere netten: toch nemen (schudt de puzzel)
            if True:
                shutil.copy(PCB, beste_pcb)
                beste, exp = nu, exp_n
                breed = 3
                print(f"ronde {r}: genomen", flush=True)
                continue
        shutil.copy(beste_pcb, PCB)
        breed += 2
        print(f"ronde {r}: teruggedraaid (volgende ronde {breed} blokkeerders per net)", flush=True)
    shutil.copy(beste_pcb, PCB)
    print(f"klaar: {len(beste)} open: {beste}", flush=True)


if __name__ == "__main__":
    main()
