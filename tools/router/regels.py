"""Router-afstandsregels voor de Mesh3310 (zonder KiCad): netklassen uit Mesh3310.kicad_pro en de DRU-regels.
Gebruikt door tools/router/doolhof.py, netjes.py en route.py (zelfde interface als de regels van de ZP Sense).
"""
import fnmatch

KETEN, CW_LAAG, CW_HOOG = [], set(), set()          # geen hoogspanning op de Mesh3310
HV_FAM = []
# eigen afstand (mm) en spoorbreedte (mm) per KiCad-netklasse (Mesh3310.kicad_pro)
EIGEN = {"Default": (0.127, 0.2), "GPIO": (0.127, 0.2), "GND": (0.127, 0.25), "POWER": (0.127, 0.25),
         "VERMOGEN": (0.127, 0.4), "USB DIFF": (0.15, 0.15), "BT-RF": (0.2, 0.14), "BT-ANT": (0.5, 0.37),
         "LORA-RF": (0.2, 0.14), "LTE-RF": (0.2, 0.14), "NC": (0.127, 0.2), "LV": (0.127, 0.2),
         "NPTH": (0.2, 0.2)}       # gaten zonder koper: board setup 'hole clearance' 0,2 mm
LV_FAM = [k for k in EIGEN if k != "NPTH"]
RF = {"BT-RF", "BT-ANT", "LORA-RF", "LTE-RF"}


def klasse(net, kicad_cls):
    for c in (kicad_cls or "").split(","):
        c = c.strip()
        if c in EIGEN:
            return c
    return "Default"


def paar(a, b):
    """Afstand (mm) tussen twee klassen volgens de netklassen; de DRC (met Mesh3310.kicad_dru) keurt daarna alles."""
    if "NPTH" in (a, b):
        return 0.2 if (a, b) != ("NPTH", "NPTH") else 0.0
    return max(EIGEN.get(a, EIGEN["Default"])[0], EIGEN.get(b, EIGEN["Default"])[0])


FASE_PAAR_AFSTAND = 0.0


def fase_partner(net):
    return None
