"""Netjes herleggen, één net per keer: export -> netjes-router (alleen dat net) -> vervang2 -> exact_terug -> DRC.
Geeft de DRC een fout of een open verbinding, dan gaat het bord terug naar de stand van vóór dat net. Zo kan een
botsing nooit een kettingreactie van teruggezette buren veroorzaken (wat bij een hele ronde tegelijk wel gebeurt).

  python tools/netjes_per_net.py netten.json werkmap      # Python van de router (numpy/scipy); KiCad-stappen via KP

Instellingen van de router (NETJES_VIA, DOOLHOF_LV_MARGE, ...) komen uit de omgeving.
"""
import json, os, shutil, subprocess, sys, time

HIER = os.path.dirname(os.path.abspath(__file__))
import kilib
PROJ = kilib.PROJ
PCB = os.path.join(PROJ, kilib.NAAM + ".kicad_pcb")
sys.path.insert(0, HIER)
from doolhof_lus import KP

DRC_CODE = """
import sys, json, collections
sys.path.insert(0, %r)
import route_ronde
r = route_ronde.drc_bestand(%r)
print("UITSLAG", json.dumps([sum(1 for v in r["violations"] if v["severity"] == "error"), len(r["unconnected_items"])]))
"""


def kp(*args):
    return subprocess.run([KP, *args], capture_output=True, text=True, cwd=PROJ)


def drc():
    r = kp("-c", DRC_CODE % (HIER, PCB))
    for l in r.stdout.splitlines():
        if l.startswith("UITSLAG"):
            return json.loads(l[8:])
    raise RuntimeError(r.stdout[-500:] + r.stderr[-500:])


def main():
    netten = json.load(open(sys.argv[1]))
    werk = sys.argv[2]
    os.makedirs(werk, exist_ok=True)
    voor = os.path.join(werk, "voor.kicad_pcb")
    t0 = time.time()
    fout0 = drc()
    assert fout0[1] == 0, f"bord heeft open verbindingen bij de start: {fout0}"
    print(f"start: {fout0[0]} DRC-fouten (de bekende), 0 open", flush=True)
    gedaan = 0
    for i, net in enumerate(netten):
        shutil.copy(PCB, voor)
        inp, uit = os.path.join(werk, "in.json"), os.path.join(werk, "uit.json")
        kp(os.path.join(HIER, "doolhof_kicad.py"), "export", inp)
        env = dict(os.environ, DOOLHOF_NETJES="1", DOOLHOF_NETTEN=net)
        r = subprocess.run([sys.executable, os.path.join(HIER, "doolhof.py"), inp, uit, os.environ.get("LUS_RES", "0.05")],
                           capture_output=True, text=True, cwd=PROJ, env=env)
        regel = next((l for l in r.stdout.splitlines() if l.startswith("[1/")), r.stdout[-200:] + r.stderr[-300:])
        if not os.path.exists(uit) or not json.load(open(uit))["netten"]:
            print(f"[{i + 1}/{len(netten)} {time.time() - t0:.0f}s] {net}: niet beter ({regel.split('] ')[-1]})", flush=True)
            if os.path.exists(uit):
                os.remove(uit)
            continue
        v = kp(os.path.join(HIER, "doolhof_kicad.py"), "vervang2", uit, inp).stdout
        kp(os.path.join(HIER, "exact_terug.py"), voor)
        f, o = drc()
        af = uit + ".afgekeurd.json"
        if os.path.exists(af):
            shutil.copy(af, os.path.join(werk, "afgekeurd_%s.json" % net.strip("/").replace("/", "_")))
        if "netjes: 1 netten vervangen" not in v:
            shutil.copy(voor, PCB)
            print(f"[{i + 1}/{len(netten)} {time.time() - t0:.0f}s] {net}: afgekeurd door de DRC (oude route blijft)", flush=True)
        elif f > fout0[0] or o:
            shutil.copy(voor, PCB)
            print(f"[{i + 1}/{len(netten)} {time.time() - t0:.0f}s] {net}: TERUG (drc {f} fouten, {o} open)", flush=True)
        else:
            gedaan += 1
            print(f"[{i + 1}/{len(netten)} {time.time() - t0:.0f}s] {net}: VERVANGEN ({regel.split('] ')[-1]})", flush=True)
        os.remove(uit)
    print(f"per_net klaar: {gedaan} van {len(netten)} netten vervangen, DRC eind {drc()}", flush=True)


if __name__ == "__main__":
    main()
