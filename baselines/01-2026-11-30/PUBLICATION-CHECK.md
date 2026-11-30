# Publikálás előtti ellenőrzés (2026-11-30)

Az átadható csomag fájljai **változatlan másolatai** a `baseline-01/` fájljainak (a `SHA256SUMS` ellenőrzi); a tartalom és a bizonyítási hatókör nem módosult.

Átvizsgálva érzékeny információra (helyi elérési út, felhasználónév, e-mail, token, jelszó, privát kulcs, belső gépnév, Vault-hivatkozás): **nincs találat**, kivéve két ártalmatlan egyezést, mindkettő a Go-függőségek nevét tartalmazó letöltési sor (`github.com/hashicorp/vault/api`, `…/hcl v1.0.1-vault-7`), valamint a prózában szereplő "token" szó ("kulcs, token … nem kell").
A naplók a `level=` sorok nélkül szerepelnek (a Relay tesztek JSON-naplósorai: nem tartoznak a bizonyítékhoz). A futtató gép kernelverziója (`Linux 7.0.0-43-generic`) a REPORT.md-ben szerepel.

Nem része a csomagnak: belső review- és finding-anyagok (a `forms-…`, `b3-…`, szerződés-fájlok), a REG-2026-001 finding anyaga. Külön döntés tárgya.

Publikus tagek (mindhárom repóban, annotált): `baseline-01-2026-11-30` → Relay `2db0cbb2898ee07163f16094340eef0f3cba355e`, modul `6f59c5efa02f589cba5fb94655a4ab7352105d52`, Engine `1501043eb15921de6fdf9c7d9a15d493e5fb1531`.

Kiegészítés: a `BASELINE-01.en.md` a `BASELINE-01.md` angol fordítása (a magyar az irányadó). A `SHA256SUMS` változatlan, a csomaghoz utólag került fájlok (`BASELINE-01.en.md`, `PUBLICATION-CHECK.md`) összegei a `SHA256SUMS.additions`-ben vannak.
