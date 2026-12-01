"""Eén routeerronde: export -> Freerouting -> import -> DRC -> afgekeurde sporen/via's weg -> rest vastzetten.

  python3 tools/route_ronde.py [rondes=1] [passes=40]      (KiCad-python; schrijft pompcarrier.kicad_pcb)

Alles wat de DRC (met pompcarrier.kicad_dru) afkeurt aan nieuwe, niet-vastgezette sporen en via's gaat eruit; wat
overblijft wordt vastgezet, zodat de volgende ronde er omheen routeert. Zo wordt de DRC de scheidsrechter, niet de
(versimpelde) afstandsregels van de router.
"""
import json, os, shutil, subprocess, sys, tempfile, time
import pcbnew

sys.path.insert(0, os.path.dirname(__file__))
import kilib, route

PROJ = kilib.PROJ
PCB = os.path.join(PROJ, kilib.NAAM + ".kicad_pcb")
CLI = shutil.which("kicad-cli") or "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"
JAVA = "/opt/homebrew/opt/openjdk@26/bin/java"
JAR = os.path.expanduser("~/.local/opt/freerouting-2.4.1.jar")
FOUT = ("clearance", "creepage", "shorting_items", "tracks_crossing", "hole_clearance", "copper_edge_clearance",
        "track_width", "via_dangling", "track_dangling", "solder_mask_bridge", "annular_width", "hole_to_hole",
        "diff_pair_uncoupled_length_too_long", "connection_width", "isolated_copper", "items_not_allowed")


def dru_kopie(doel):
    """pompcarrier.kicad_dru naar doel; standaard zonder de kruipwegregel (die duurt ~40 min, de rest ~7 s).
    DRC_VOLLEDIG=1: met kruipweg. De eindcontrole gebeurt altijd volledig."""
    s = open(os.path.join(PROJ, kilib.NAAM + ".kicad_dru")).read()
    if os.environ.get("DRC_VOLLEDIG") != "1":
        import re
        s = re.sub(r'\(rule "[^"]*"\s*\(condition "[^"]*"\)\s*\(constraint creepage[^\n]*\n', "", s)
    open(os.path.join(doel, kilib.NAAM + ".kicad_dru"), "w").write(s)


def drc_bestand(pad):
    """DRC op een bestand (zonder het in dit proces te laden), met de .kicad_dru zoals dru_kopie() hem zet."""
    with tempfile.TemporaryDirectory() as d:
        shutil.copy(os.path.join(PROJ, kilib.NAAM + ".kicad_pro"), d)
        dru_kopie(d)
        p = os.path.join(d, kilib.NAAM + ".kicad_pcb")
        shutil.copy(pad, p)
        subprocess.run([CLI, "pcb", "drc", "--refill-zones", "--format", "json", "-o", os.path.join(d, "drc.json"), p],
                       capture_output=True)
        return json.load(open(os.path.join(d, "drc.json")))


def drc(board):
    with tempfile.TemporaryDirectory() as d:
        shutil.copy(os.path.join(PROJ, kilib.NAAM + ".kicad_pro"), d)
        dru_kopie(d)
        p = os.path.join(d, kilib.NAAM + ".kicad_pcb")
        board.Save(p)
        subprocess.run([CLI, "pcb", "drc", "--refill-zones", "--format", "json", "-o", os.path.join(d, "drc.json"), p],
                       capture_output=True)
        return json.load(open(os.path.join(d, "drc.json")))


def open_aantal(board):
    board.BuildConnectivity()
    return board.GetConnectivity().GetUnconnectedCount(True)


def ronde(passes):
    b = pcbnew.LoadBoard(PCB)
    voor = open_aantal(b)
    vast = {(t.GetStart().x, t.GetStart().y, t.GetEnd().x, t.GetEnd().y, t.GetLayer())
            for t in b.GetTracks() if t.IsLocked()}
    work = tempfile.mkdtemp(prefix="ronde_")
    dsn, ses = os.path.join(work, "r.dsn"), os.path.join(work, "r.ses")
    route.export(pcbnew.LoadBoard(PCB), dsn)
    t0 = time.time()
    subprocess.run([JAVA, "-jar", JAR, "-de", dsn, "-do", ses, "-mp", str(passes), "--gui.enabled=false"],
                   stdout=open(os.path.join(work, "fr.log"), "w"), stderr=subprocess.STDOUT)
    if not os.path.exists(ses):
        raise SystemExit("geen SES: zie " + work)
    # verwerken in een vers proces (KiCad's SWIG-laag raakt objecten kwijt in een lang lopend proces)
    r = subprocess.run([sys.executable, __file__, ses], capture_output=True, text=True)
    regel = [l for l in r.stdout.splitlines() if l.startswith("ronde:")]
    print((regel[-1] if regel else r.stdout[-2000:] + r.stderr[-2000:]) + f" | router {time.time() - t0:.0f} s, {work}",
          flush=True)
    import re as _re
    m = _re.search(r"open (\d+) -> (\d+)", regel[-1] if regel else "")
    return (int(m.group(1)), int(m.group(2))) if m else (voor, voor)


def verwerk(ses, vast=None, voor=None, t0=None, work=""):
    """SES inlezen, DRC laten keuren, afgekeurd weg, rest vast."""
    if vast is None:
        b0 = pcbnew.LoadBoard(PCB)
        voor = open_aantal(b0)
        vast = {(t.GetStart().x, t.GetStart().y, t.GetEnd().x, t.GetEnd().y, t.GetLayer())
                for t in b0.GetTracks() if t.IsLocked()}
    b = pcbnew.LoadBoard(PCB)
    pcbnew.ImportSpecctraSES(b, ses)
    # na de import is het SWIG-object van KiCad niet meer bruikbaar: via een tijdelijk bestand herladen
    tmp = os.path.join(tempfile.mkdtemp(prefix="ses_"), kilib.NAAM + ".kicad_pcb")
    b.Save(tmp)
    b = pcbnew.LoadBoard(tmp)
    # alles wat er al vast lag weer vastzetten; nieuwe sporen zijn 'los' tot de DRC ze goedkeurt
    nieuw = {}                      # uuid -> spoor/via (uuid meteen uitlezen: de SWIG-laag is wispelturig)
    for t in b.GetTracks():
        key = (t.GetStart().x, t.GetStart().y, t.GetEnd().x, t.GetEnd().y, t.GetLayer())
        if key in vast:
            t.SetLocked(True)
        else:
            t.SetLocked(False); nieuw[t.m_Uuid.AsString()] = t
    weg_tot = 0
    for _ in range(8):
        rep = drc(b)                # kicad-cli vult de zones zelf (--refill-zones)
        slecht = {it["uuid"] for v in rep["violations"] if v["type"] in FOUT for it in v["items"]}
        weg = [u for u in nieuw if u in slecht]
        if not weg:
            break
        for u in weg:
            b.Remove(nieuw.pop(u))
        weg_tot += len(weg)
    nieuw = list(nieuw.values())
    for t in nieuw:
        t.SetLocked(True)
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    b.Save(PCB)
    na = int(subprocess.run([sys.executable, "-c", "import pcbnew; b = pcbnew.LoadBoard(%r); b.BuildConnectivity(); "
                             "print(b.GetConnectivity().GetUnconnectedCount(True))" % PCB],
                            capture_output=True, text=True).stdout.strip().splitlines()[-1])
    print(f"ronde: open {voor} -> {na}, nieuw goedgekeurd {len(nieuw)}, afgekeurd {weg_tot}"
          + (f", router {time.time() - t0:.0f} s (log {work})" if t0 else ""), flush=True)
    return voor, na


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1].endswith(".ses"):          # alleen een bestaande SES verwerken
        verwerk(sys.argv[1])
        sys.exit(0)
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    p = int(sys.argv[2]) if len(sys.argv) > 2 else 40
    for _ in range(n):
        voor, na = ronde(p)
        if na == 0 or na >= voor:
            break
