# The-Mesh3310-Project
Make the world's strongest node.

## 📱 Mesh3310: The Ultimate Off-Grid Communicator
Mesh3310 is an open-source hardware project that revives the legendary Nokia 3310 (Classic). It replaces the obsolete 2G internals with a modern, high-performance PCB.

The goal is to turn this indestructible icon into a rugged, long-range mesh networking node that runs **Meshtastic** and **MeshCore**.

<p align="center">
  <img src="afbeeldingen/mesh3310-3d.png" width="520" alt="Mesh3310 PCB, 3D view" />
</p>

## 🚀 The Vision
The Nokia 3310 is famous for its durability, tactile keypad and ergonomic design. Our custom board drops straight into the original housing and gives the phone a second life as a decentralized communicator that does not rely on cell towers or the internet. When a network *is* available, the built-in LTE modem can connect the mesh to the rest of the world.

## ⚡ Key Specifications
| Function | Part |
|---|---|
| MCU | Nordic **nRF52840** (Cortex-M4F, Bluetooth LE, USB) |
| LoRa | Semtech **SX1262** (22 dBm), 868 MHz chip antenna in the original antenna area; optional U.FL assembly variant for an external antenna |
| Cellular / GNSS | Nordic **nRF9151** (LTE-M / NB-IoT, DECT NR+, GNSS) with a SKY65723 GNSS LNA; antennas via U.FL |
| Bluetooth antenna | On-board 2.4 GHz chip antenna |
| Power | TI BQ24074 charger + TPS63031 buck-boost, original 3310 battery contacts |
| Charging / USB | Through the original bottom connector (USB data to the nRF52840) |
| Display / input | Original PCD8544 monochrome LCD, full keypad with backlight, side power button (short press to firmware, 7.5 s hardware power-off via TPS3421) |
| Audio | MAX98357A amplifier for the speaker, microphone, buzzer and vibration motor contacts |
| Storage | 2 × 16 Mbit flash (MX25R1635F), one for each Nordic chip |
| Firmware | Built to run Meshtastic and MeshCore |

## 🛠 Project Status: Rev. G – ready to order 🏗️
- The schematic is complete and passes ERC.
- The **4-layer PCB** (1.0 mm, so it fits the original housing; JLCPCB 4-layer stackup with 3313 prepreg) is fully routed and matches the schematic (all part fields synced).
- The routing was cleaned up in December 2026: three passes with a grid router, by-hand fixes and scripted checks (no stubs or loose ends, track ends centred on pads, 0/45/90° geometry, power rails at 0.4 mm, 0.2 mm signal tracks, decoupling leads widened). RF lines, antenna keep-outs and the ground around them are unchanged; no foreign vias within 1 mm of RF copper.
- Length matching is checked per interface (QSPI, USB, I2S, LoRa SPI, display, SIM, crystals); everything is far within what the bus speeds need.
- Board outline, mounting holes, battery contacts, display, SIM, speakers, keypad and backlight LEDs match the original Nokia 3310 housing.
- Controlled-impedance RF lines (50 Ω) and a solid ground plane under all three radios.
- Every assembled part has an **LCSC part number**, ready for JLCPCB assembly.

**Ordering notes (JLCPCB):**
- Order **via-in-pad, filled and capped (POFV)**: required for the nRF52840 aQFN; a few other vias also sit in pads.
- DRC shows 16 known *board edge clearance* errors at the backlight LEDs D5–D13: the reverse-mounted LEDs' pads reach into their own cut-out on purpose and that copper is milled away.
- Do **not** run *Update footprints from library* in KiCad: 30 footprints differ from the library on purpose. Details are in `productie/LEESMIJ.md` (Dutch).

Next steps: order the first assembled prototypes at JLCPCB (the nRF9151 via global sourcing), tune the RF matching networks (LoRa chip antenna first) and start firmware bring-up.

| Top | Bottom (keypad side) |
|---|---|
| <img src="afbeeldingen/mesh3310-top.png" width="340" alt="Top side" /> | <img src="afbeeldingen/mesh3310-bottom.png" width="340" alt="Bottom side" /> |

## 📂 Repository Layout
| Folder | Contents |
|---|---|
| `Kicad_Mesh3310/` | KiCad 10 project (schematic, PCB, libraries, 3D models) |
| `Kicad_Mesh3310/datasheets/` | Datasheets of the main components |
| `productie/` | Gerbers, drill files, BOM and pick-and-place files, plus manufacturing notes (Dutch). Upload `Mesh3310-JLC-stuklijst.csv` and `Mesh3310-JLC-positie.csv` to JLCPCB. |
| `productie/variant-UFL/` | Assembly variant with LoRa on a U.FL connector instead of the chip antenna (same gerbers) |
| `tools/` | Scripts used to route, clean up and check the board (router, DRC helpers, RF and length checks); see `tools/README.md` (Dutch) |
| `afbeeldingen/` | Renders of the board |

## 🤝 How You Can Help
We are actively looking for contributors. Your input can directly shape the hardware.

- **Hardware engineering**: review the schematic and layout, and help with RF tuning.
- **Firmware development**: port Meshtastic/MeshCore to the legacy LCD and keypad matrix.
- **Mechanical design**: check the fit in original and replacement shells, and design internal 3D-printed parts.

## 💬 Community & Contributing
Most of the coordination happens on Discord.

Join our Discord: https://discord.gg/E6Sk9hmUE

### Concept images
<img width="343" height="823" alt="Schermafbeelding 2026-02-24 191950" src="https://github.com/user-attachments/assets/072e3358-aee3-4302-a7f2-4839f2a16c7a" />
<img width="326" height="714" alt="3" src="https://github.com/user-attachments/assets/9f208cf2-5733-40c4-8cd0-d8a235ff07b0" />
<img width="230" height="588" alt="2" src="https://github.com/user-attachments/assets/1292a167-f60e-40e2-b822-8d8abeee99a4" />

## License
MIT
