# Venue 2 Printer Offline From Office PC

*Completed November 24, 2026*

| Ticket | Status | Location | Device |
|---|---|---|---|
| Printer shows offline | Resolved | Venue 2 | Kyocera MFP |

## Ticket Summary
The office PC at Venue 2 showed the Kyocera printer as offline and print jobs sat in the queue. Staff could still print from the kitchen PC.

## Findings
- The office PC had joined the "Venue2-IoT" Wi-Fi network after a reboot instead of the staff network.
- The IoT network is isolated from the staff VLAN, so the PC could not reach the printer at its staff VLAN address.
- The printer port in Windows pointed to a fixed IP on the staff VLAN, which is correct.
- The kitchen PC is wired to the staff network, which is why it still printed.

## Actions Completed
- Removed the saved IoT network from the office PC: netsh wlan delete profile name="Venue2-IoT".
- Connected the PC to the staff network and set it to connect automatically.
- Cleared the stuck queue: stopped the Print Spooler service, emptied C:\Windows\System32\spool\PRINTERS, started the spooler.
- Printed a test page from the office PC.

## Final State
Printer shows online from the office PC and prints normally. The PC only remembers the staff network.

## User Communication
Told the manager the computer had joined the wrong Wi-Fi, which cannot see the printer, and that it now stays on the staff Wi-Fi.

## Operational Notes
- If a printer shows offline on only one PC, check which network that PC is on before touching drivers.
- Do not share the IoT Wi-Fi password with staff devices.
