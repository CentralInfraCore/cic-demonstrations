# CIC Technology Demonstration Baseline 01

Befagyasztva: 2026-11-30 (a reprodukciós futás 14:38 UTC). A tulajdonos döntése szerint változatlanul megőrzött demonstrációs baseline.

**Mi ez:** a fixture-alapú technológiai PoC egyparancsos, tiszta könyvtárból, merge és hitelesítő adat nélkül reprodukálható állapota.
**Mi NEM:** nem teljes infrastruktúra-menedzsment PoC, nem release, nem production acceptance.

| Repó | Commit | Ág |
|---|---|---|
| CentralInfraCore/CIC_Relay | `2db0cbb2898ee07163f16094340eef0f3cba355e` | integration/o1 |
| CentralInfraCore/cic-module-oracle-cloud | `6f59c5efa02f589cba5fb94655a4ab7352105d52` | integration/o1 |
| CentralInfraCore/cic-primitive-engine | `1501043eb15921de6fdf9c7d9a15d493e5fb1531` | feature/eval-cli (PR #67, draft) |

Go-kép: `golang@sha256:957952ae74dc010608717144399a59a2c6e82ea03d63be1c7ff6577c5a135f93`. Evaluator bináris sha256: `ca18c5e0d1573286ceefba3fd960f50769d838a9d97c3d059131db1ccb79e5ba`.
CI-eredmény a Relay `2db0cbb`-n: 22 success, 1 skipped, 0 failure; az Engine `1501043`-on 3/3 success.

## Futtatás (külső szakembernek)
Szükséges: git, docker, hálózat a github.com felé. Kulcs, token, hozzáférés a fejlesztői infrastruktúrához NEM kell.
```
git clone https://github.com/CentralInfraCore/CIC_Relay.git && cd CIC_Relay
git checkout 2db0cbb2898ee07163f16094340eef0f3cba355e
scripts/poc_reproduce.sh <üres munkakönyvtár>
```
Elvárt: `REPRODUCTION: PASS`, a `REPORT.md` a három commitot és a fenti evaluator-digestet tartalmazza. A `baseline-01/REPORT.md` a fejlesztői futás eredménye, összevetésre.

## Explicit hiányok (nem elfedve)
- **Külső szakember általi reprodukció még nem történt.**
- **A registry (A1 policy-change check, `0f1b913`) és a Forms (`c183e76`) a REPORT-ban szerepel, de a szkript nem futtat rájuk lépést.**
- **A teljes Forms→Engine→Relay szemantikai pipeline nincs benne** (Forms materializáció blokkolt a valódi sémákon; lásd a gap-mátrixot).
- Valódi OCI, éles aláírás, countersign, release, production: nincs, HOLD.
- Az Engine commit egy **draft PR** ágán van, nem `main`-en; a Relay és a modul `integration/o1` ágon.
- A futás rá van utalva a docker-képre és a hálózatra (a függőségek letöltése nem offline).
- Ismert, javítatlan finding a baseline-ban: `tools/canonicalize` CLI float64-re dekódol (nem a baseline útvonalán, de létezik).

## Változatlanság
A fájlok sha256-ja: `SHA256SUMS` ebben a könyvtárban. A baseline commitjait a három repóban a `baseline-01-2026-11-30` tag jelöli (helyi; a push a tulajdonosé).
