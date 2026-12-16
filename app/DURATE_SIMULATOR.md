# Durate: simulator vs robot real

Comparatie intre cat dureaza fiecare actiune in modul admin si cat dureaza pe robot.

Doar **doua** durate sunt masurate efectiv pe robot (aplicatia le cronometreaza in
`behavior_timings.json`). Restul sunt estimari scrise de mana in `app.py`, folosite
pentru bara de progres. Simulatorul este calibrat pe cele doua masurate.

| Actiune | Nume | Referinta | Simulat | Abatere | Sursa referintei |
|---|---|---|---|---|---|
| `squats` | 10 Genoflexiuni | 38.2 s | 39.8 s | +4% | **masurat pe robot** |
| `dance_complex` | Dans Complex | 25.0 s | 13.5 s | -46% | estimare in cod |
| `sax` | Saxofon Jazz | 22.5 s | 23.5 s | +4% | estimare in cod |
| `taichi` | Tai Chi Zen | 21.0 s | 17.3 s | -18% | estimare in cod |
| `dance_kids` | Dans Copii (Funny) | 20.0 s | 10.7 s | -46% | estimare in cod |
| `guitar` | Concert Chitara | 20.0 s | 24.6 s | +23% | estimare in cod |
| `sit` | Asezare | 12.0 s | 1.8 s | -85% | estimare in cod |
| `stand` | Ridicare | 12.0 s | 0.8 s | -94% | estimare in cod |
| `zombie` | Zombie Walk | 10.0 s | 13.7 s | +37% | estimare in cod |
| `disco` | Disco | 8.0 s | 4.1 s | -49% | estimare in cod |
| `handshake` | Strangere de mana | 8.0 s | 8.6 s | +7% | estimare in cod |
| `dance_show` | Show Dans | 7.6 s | 8.0 s | +5% | **masurat pe robot** |
| `selfie` | Selfie | 5.0 s | 7.2 s | +45% | estimare in cod |
| `wave` | Salut | 4.0 s | 3.2 s | -20% | estimare in cod |

## Ce inseamna

- Cele doua durate masurate real se potrivesc in 5%: `dance_show` 7,6 -> 8,0 s si `squats` 38,2 -> 39,8 s.
- Unde abaterea e mare (`sit`, `stand`, `dance_complex`), referinta nu e masurata, ci o estimare.
  Precedentul e clar: pentru `dance_show` era scris 13 s, iar masurat a iesit 7,61 s.
- Ca sa obtii durate reale si pentru celelalte, ruleaza-le pe robot: aplicatia le scrie
  singura in `behavior_timings.json`, iar simulatorul le va folosi automat.

## Cum s-a calibrat

- viteza articulatiilor: limitele reale ale motoarelor NAO (rad/s, documentatia Aldebaran)
- `K_POSTURA = 1.08`: din `squats` = 11 s pauze + 21 tranzitii -> 1,30 s per tranzitie la viteza 1.0
- `DURATA_COMPORTAMENT = 2.95 s`: din `dance_show` = 0,7 s posturi + 1,0 s pauze + 2 comportamente
