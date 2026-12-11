# ruff: noqa: I001, BLE001, S102
# Probes : erreurs capturées pour le rapport, callbacks exécutés immédiatement.
import commun  # noqa: F401 — amorce le chemin des modules audités
import ast
import calendar
import csv
import io
import random
import subprocess
import time
from decimal import Decimal

import controles
from commun import ROOT, base, date, ec, em, out, pret, sqlite3

# D13 : mutations déterministes d'un export valide, un import réel à chaque fois.
c, p = base()
eid = pret(c)
raw = em.exporter_csv(c, eid)
rows = list(csv.reader(io.StringIO(raw), delimiter=";"))
before = em.tableau(c, eid)
tokens = [
    "1\u00a0234,56",
    "1\u202f234,56",
    "−1",
    "1e3",
    "NaN",
    "Infinity",
    '"1;2"',
    "2026-2-5",
    "05/07/21",
    "31/04/2026",
    "",
    "0",
    "-0,01",
    "9" * 1000,
    "1,234",
    "1.234,56",
]
stats = {}
examples = {}
bad_accepted = []
rng = random.Random(20260928)
for n in range(512):
    rr = [r[:] for r in rows]
    line = rng.randrange(1, len(rr))
    col = rng.randrange(6)
    token = rng.choice(tokens)
    rr[line][col] = token
    s = io.StringIO()
    csv.writer(s, delimiter=";", lineterminator="\n").writerows(rr)
    try:
        em.importer_csv(c, eid, s.getvalue().encode())
        em.verifier_tableau(em.tableau(c, eid), em.emprunt(c, eid)["crd_depart"])
        kind = "accepte_valide"
    except ValueError as e:
        kind = "refus_avec_ligne" if "Ligne " in str(e) else "refus_sans_ligne"
        if em.tableau(c, eid) != before:
            bad_accepted.append(n)
    except Exception as e:
        kind = "exception_" + type(e).__name__
        if em.tableau(c, eid) != before:
            bad_accepted.append(n)
    stats[kind] = stats.get(kind, 0) + 1
    if kind not in examples:
        examples[kind] = {
            "ligne_csv": line + 1,
            "colonne": col + 1,
            "jeton": token if len(token) < 100 else "9 répété 1000 fois",
        }
    if em.tableau(c, eid) != before:
        em.importer_csv(c, eid, raw.encode())
        before = em.tableau(c, eid)
out(
    "fuzz_csv",
    cas=512,
    resultats=stats,
    exemples=examples,
    imports_partiels=bad_accepted,
)

# D16 : chaque état explicitement provoqué, moteur et contrôles directs.
for state in ("non_migree", "vide", "sans_lignes", "taux_invalide"):
    c, p = base()
    if state in ("sans_lignes", "taux_invalide"):
        eid = pret(c)
        if state == "sans_lignes":
            c.execute("DELETE FROM emprunt_ligne")
        else:
            c.execute("UPDATE emprunt SET taux_nominal='INVALIDE'")
    if state == "non_migree":
        for t in ("emprunt_ligne", "emprunt"):
            c.execute(f"DROP TABLE {t}")
    c.commit()
    direct = {}
    for fn in (controles.c_emprunt_interets, controles.c_emprunt_crd):
        try:
            direct[fn.__name__] = [x.code for x in fn(c, 2026)]
        except Exception as e:
            direct[fn.__name__] = "exception " + type(e).__name__
    out(
        "controles_partiels",
        etat=state,
        direct=direct,
        moteur=[(a.code, a.niveau) for a in controles.controler(c, 2026)],
    )

# D14 : tous les centimes passent réellement par SQLite REAL et le format FEC.
conn = sqlite3.connect(":memory:")
conn.execute("CREATE TABLE nombres(c INTEGER,x REAL)")
count = 0
diffs = []
start = time.perf_counter()
for offset in range(1, 1000001, 10000):
    values = [
        (i, round(float(Decimal(i) / 100), 2))
        for i in range(offset, min(offset + 10000, 1000001))
    ]
    conn.executemany("INSERT INTO nombres VALUES (?,?)", values)
    for i, x in conn.execute("SELECT c,x FROM nombres"):
        fec = f"{x:.2f}".replace(".", ",")
        if Decimal(fec.replace(",", ".")) != Decimal(i) / 100:
            diffs.append(i)
        count += 1
    conn.execute("DELETE FROM nombres")
out(
    "centimes",
    parcourus=count,
    divergences=diffs,
    secondes=round(time.perf_counter() - start, 2),
)

# D15 : ancienne fonction exécutée depuis son AST Git, pas réécrite.
src = subprocess.check_output(
    ["git", "show", "v8.57.0:compta_lmnp/modules/recurrentes.py"], cwd=ROOT, text=True
)
tree = ast.parse(src)
node = next(
    n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "date_du_rang"
)
ns = {
    "date": date,
    "calendar": calendar,
    "DERNIER_JOUR": 0,
    "PERIODICITES": {
        "mensuelle": 1,
        "trimestrielle": 3,
        "semestrielle": 6,
        "annuelle": 12,
    },
}
exec(
    compile(ast.Module(body=[node], type_ignores=[]), "ancienne_date_du_rang", "exec"),
    ns,
)
old = ns["date_du_rang"]
count = 0
diffs = []
start = time.perf_counter()
for year in range(1900, 2101):
    for month in range(1, 13):
        anchor = date(year, month, 1)
        for jour in range(32):
            for per, pas in ns["PERIODICITES"].items():
                model = {
                    "date_debut": anchor.isoformat(),
                    "jour": jour,
                    "periodicite": per,
                }
                for rang in range(481):
                    result = ec.date_ancree(anchor, pas, rang, jour)
                    ancien = old(model, rang)
                    index = (month - 1) + pas * rang
                    if result != ancien or (result.year, result.month) != (
                        year + index // 12,
                        index % 12 + 1,
                    ):
                        diffs.append((year, month, jour, pas, rang))
                        raise AssertionError(diffs)
                    count += 1
    if year % 50 == 0:
        out("calendrier_progression", annee=year, combinaisons=count)
out(
    "calendrier",
    combinaisons=count,
    divergences=len(diffs),
    secondes=round(time.perf_counter() - start, 2),
)
