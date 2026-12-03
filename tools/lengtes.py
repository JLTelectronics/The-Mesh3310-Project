"""Spoorlengtes per groep (QSPI, USB, I2S, SPI naar LoRa, SIM) voor één of twee borden. gebruik: /usr/bin/python3 lengtes.py bord [bord2]"""
import sys, re, math, collections, pcbnew
GROEPEN = {'QSPI': r'QSPI', 'USB_nRF': r'NRF_USB_D|DIODE_USB_D', 'USB_conn': r'^/USB_D[+-]$', 'I2S': r'I2S_', 'LoRa-SPI': r'LORA_(SCK|MOSI|MISO|SPI_NSS)', 'SIM': r'SIM_(CLK|IO|RST)', 'Kristal 32 MHz nRF52840': r'^XC[12]$', 'Kristal 32 kHz nRF52840': r'^XL[12]$', 'Kristal LoRa': r'LORA/XT[AB]', 'Display-SPI': r'DSP_(SCK|SDIN|CSN|D)'}
def lengths(path):
    B = pcbnew.LoadBoard(path); L = collections.defaultdict(float); V = collections.Counter()
    for t in B.GetTracks():
        n = t.GetNetname()
        if t.Type() == pcbnew.PCB_VIA_T: V[n] += 1
        elif t.Type() == pcbnew.PCB_TRACE_T: L[n] += pcbnew.ToMM(t.GetLength())
    return L, V
res = [lengths(p) for p in sys.argv[1:]]
for g, pat in GROEPEN.items():
    nets = sorted(set(n for L, V in res for n in L if re.search(pat, n)))
    if not nets: continue
    print('==', g)
    for n in nets: print('  %-28s' % n + ''.join('  %7.2f mm %d via' % (L.get(n, 0), V.get(n, 0)) for L, V in res))
    for i, (L, V) in enumerate(res):
        ls = [L.get(n, 0) for n in nets]; print('  spreiding bord %d: %.2f mm' % (i + 1, max(ls) - min(ls)))
