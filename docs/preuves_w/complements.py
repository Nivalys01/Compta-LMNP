# Probes : erreurs capturées pour le rapport, callbacks exécutés immédiatement.
import commun  # noqa: F401 — amorce le chemin des modules audités

"""Contre-épreuves de fin d'audit, uniquement sur des bases fictives."""

import csv
import hashlib
import io
import os
from decimal import Decimal

import controles
import export_fec
from commun import ROOT, TMP, Path, base, contenu, em, json, out, pret, sqlite3

c, p = base()
eid = pret(c)
raw = em.exporter_csv(c, eid)
rows = list(csv.reader(io.StringIO(raw), delimiter=";"))
rows[7][4] = "9" * 1000
s = io.StringIO()
csv.writer(s, delimiter=";", lineterminator="\n").writerows(rows)
os.environ["COMPTA_DB"] = str(p)
os.environ["COMPTA_DB_BAC_A_SABLE"] = str(TMP / "bac.db")
import app

app.HERE = str(TMP)
before = contenu(c)
r = app.app.test_client().post(
    "/emprunts/1/importer",
    data={"tableau": (io.BytesIO(s.getvalue().encode()), "fictif.csv")},
)
out(
    "assurance_geante",
    ligne=8,
    colonne=5,
    http=r.status_code,
    base_identique=contenu(c) == before,
)
c.execute("DELETE FROM emprunt_ligne")
c.commit()
out(
    "sans_lignes_actuel",
    moteur=[(a.code, a.niveau) for a in controles.controler(c, 2026)],
)

# Passage par le sérialiseur FEC réellement utilisé, et par une colonne REAL.
mem = sqlite3.connect(":memory:")
mem.execute("CREATE TABLE n(c INTEGER,x REAL)")
diff = []
n = 0
for debut in range(1, 1000001, 10000):
    mem.executemany(
        "INSERT INTO n VALUES (?,?)",
        [
            (i, round(float(Decimal(i) / 100), 2))
            for i in range(debut, min(debut + 10000, 1000001))
        ],
    )
    for i, x in mem.execute("SELECT c,x FROM n"):
        if (
            Decimal(export_fec.serialiser_montant(x).replace(",", "."))
            != Decimal(i) / 100
        ):
            diff.append(i)
        n += 1
    mem.execute("DELETE FROM n")
out("centimes_serialiseur_reel", parcourus=n, divergences=diff)

# Contrôle indépendant du garde de session, récursif, contenu inclus.
initial = json.loads(Path("/tmp/audit-w-initial/distribution-avant.json").read_text())
for dossier, avant in initial.items():
    root = ROOT / "compta_lmnp" / dossier
    apres = {
        str(f.relative_to(root)): [
            f.stat().st_size,
            f.stat().st_mtime_ns,
            hashlib.sha256(f.read_bytes()).hexdigest(),
        ]
        for f in root.rglob("*")
        if f.is_file()
    }
    out(
        "archives_reelles",
        dossier=dossier,
        nombre=len(apres),
        identiques=avant == apres,
        ecarts=sorted(
            k for k in set(avant) | set(apres) if avant.get(k) != apres.get(k)
        ),
    )
