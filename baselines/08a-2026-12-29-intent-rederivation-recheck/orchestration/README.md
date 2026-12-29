# v0 orchestráció (PoC réteg)

Három szűk script a v0 hatfázisú demonstrációhoz, plusz az összehasonlító és az offline ellenőrző. Nem rendszerkomponens: a Relayt
kizárólag a harness driverén át hívják, a szolgáltatót soha, és semmit nem döntenek el, amit a Relay dönt.

| Script | Feladat |
|---|---|
| `bin/v0_state_snapshot.py` | Snapshot-manifest a `state` ágra: szerep, megfigyelési digest, szerződéses projekció, relációk bizonyítékkal, megfigyelt tulajdonságok, evidencia-hivatkozások. Nem másolja a Relay megfigyelési könyvtárát. `--absent` a megerősített törlés rekordja. |
| `bin/v0_promote.py` | Egy state-commit determinisztikus promóciója az `intent` ágra. Nem hív szolgáltatót és Relayt; nem másol azonosítót/etag-et/időbélyeget; hiányzó mezőt néven nevez; az `INTENT.json` rögzíti a forrás commitot, a snapshot digestet és minden fájl digestjét. |
| `bin/v0_execute_intent.py` | Intent-commit alapján a meglévő Decision–Approval–Execute meghajtása. Ellenőrzi, hogy az intent nincs kézzel szerkesztve; `--authorise` nélkül csak tervet ír ki, semmit nem küld. Az első elutasításnál megáll, nincs újrapróbálás. |
| `bin/v0_compare.py` | Kiválasztott és helyreállított állapot összevetése a szerződéses, bizonyítható mezőkön; `--not` a döntő teszt (S2, nem S3). |
| `bin/v0_verify_endings.py` | A Relay által őrzött lezárások offline ellenőrzése a ledgerhez képest. |
| `demo/run_d1_d6.sh` | A teljes szintetikus D1–D6 futás. |

Pin: `V0_PINS` (a harness pins fájlja, a Relay fa és commit), `V0_HARNESS`. Tesztek: `python3 -I -B tests/test_v0_scripts.py` (offline).
Az IaC repó (`state`, `intent`) privát; a `runs/` nincs verziózva.
