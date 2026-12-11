# ruff: noqa: I001, BLE001, B023
# Probes : erreurs capturées pour le rapport, callbacks exécutés immédiatement.
import commun  # noqa: F401 — amorce le chemin des modules audités
import importlib
import io
import os
import statistics
import time
from dataclasses import asdict
from unittest.mock import patch

import formats
import routes
from commun import TMP, base, contenu, counts, em, out, pret, sqlite3, sys
from flask import Flask, render_template_string

c, p = base()
eid = pret(c)
original = em.exporter_csv(c, eid)
c.close()
os.environ["COMPTA_DB"] = str(p)
os.environ["COMPTA_DB_BAC_A_SABLE"] = str(TMP / "bac.db")
import app

app.HERE = str(TMP)
client = app.app.test_client()

# C8 : les modules d'essai restent hors des sources applicatives.
for nom, source in [
    ("absent", "x=1\n"),
    ("exception", "raise RuntimeError('PANNE FICTIVE IMPORT')\n"),
    (
        "collision",
        "def enregistrer_routes(app,ctx):\n @app.route('/existant',methods=['POST'])\n def autre_endpoint():return 'second'\n",
    ),
]:
    d = TMP / nom
    d.mkdir()
    (d / "essai_web.py").write_text(source)
    sys.path.insert(0, str(d))
    sys.modules.pop("essai_web", None)
    a = Flask("essai")
    a.add_url_rule("/existant", "premier", lambda: "premier", methods=["POST"])
    err = None
    try:
        routes.enregistrer_tous(a, None, str(d))
    except Exception as e:
        err = str(e)
    out(
        "decouverte",
        cas=nom,
        erreur=err,
        nombre_routes=sum(x.rule == "/existant" for x in a.url_map.iter_rules()),
        reponse=a.test_client().post("/existant").get_data(as_text=True),
    )
    sys.path.remove(str(d))

# C9 : tous les POST, y compris les arguments de chemin et multipart.
paths = []
for rule in app.app.url_map.iter_rules():
    if "POST" not in rule.methods:
        continue
    import re

    path = re.sub(r"<(?:[^:>]+:)?[^>]+>", "1", rule.rule)
    paths.append(path)
res = {
    path: client.post(
        path,
        headers={"Origin": "https://etranger.invalid"},
        data={"fichier": (io.BytesIO(b"csv"), "f.csv")},
    ).status_code
    for path in paths
}
out(
    "origine_etrangere",
    nombre=len(paths),
    tous_403=all(x == 403 for x in res.values()),
    exceptions={k: v for k, v in res.items() if v != 403},
)
# Sans Origin/Referer, une vraie mutation autorisée, puis annulation fictive.
r = client.post(
    "/emprunts/creer",
    data={
        "bien_id": 1,
        "preteur": "Autre banque fictive",
        "capital": 1200,
        "taux": 12,
        "nb_echeances": 12,
        "periodicite": "mensuelle",
        "date_deblocage": "2026-01-01",
        "date_premiere_echeance": "2026-01-31",
        "assurance": 0,
    },
)
c = sqlite3.connect(p)
out("sans_origine", http=r.status_code, emprunts=counts(c)["emprunt"])
c.close()

# C10 : globale et contexte, puis vrais chemins de rendu.
with app.app.app_context():
    for tpl in ("{{ eur(None) }}", "{{ eur(champ_absent) }}"):
        try:
            r = render_template_string(tpl)
            err = None
        except Exception as e:
            r = None
            err = type(e).__name__
        out(
            "jinja",
            gabarit=tpl,
            globale=r,
            erreur=err,
            contexte=render_template_string(tpl, eur=formats.eur),
        )
out(
    "pages_normales",
    http={
        url: client.get(url).status_code
        for url in ("/liasse", "/emprunts", "/immobilisations")
    },
)

# C12 : téléversements réels. L'export officiel fournit une entrée témoin.
variants = {
    "binaire": b"\x00\x81\x01\xfe",
    "utf16": original.encode("utf-16"),
    "bom_crlf": (
        "\ufeff" + original.replace("\r\n", "\n").replace("\n", "\r\n")
    ).encode(),
    "10000_colonnes": ("x;" * 9999 + "x\n").encode(),
    "10000_colonnes_donnees": (
        original.splitlines()[0] + "\n31/01/2026;" + "1;" * 9998 + "1\n"
    ).encode(),
    "2Mo_plus_1": b"x" * (2 * 1024 * 1024 + 1),
    "montant_1000_chiffres": original.replace("94,62", "9" * 1000, 1).encode(),
}
for nom, brut in variants.items():
    c = sqlite3.connect(p)
    before = em.tableau(c, 1)
    c.close()
    r = client.post(
        "/emprunts/1/importer",
        data={"tableau": (io.BytesIO(brut), "tableau.csv")},
        content_type="multipart/form-data",
    )
    c = sqlite3.connect(p)
    after = em.tableau(c, 1)
    c.close()
    out(
        "upload",
        cas=nom,
        http=r.status_code,
        tableau_identique=before == after,
        identique_hors_origine=[
            {k: v for k, v in asdict(x).items() if k != "origine"} for x in before
        ]
        == [{k: v for k, v in asdict(x).items() if k != "origine"} for x in after],
        location=r.headers.get("Location", ""),
    )

# C11 : 10 biens / 10 emprunts / 480 lignes ; mêmes sources, base dédiée.
c, p2 = base()
for n in range(1, 11):
    if n > 1:
        c.execute(
            "INSERT INTO bien(id,exploitant_id,libelle,date_acquisition) VALUES (?,1,?,'2026-01-01')",
            (n, f"Bien fictif {n}"),
        )
        c.commit()
    pret(c, bien_id=n, capital="200000", taux="3.5", nb_echeances=480)
c.close()
os.environ["COMPTA_DB"] = str(p2)
importlib.reload(app)
app.HERE = str(TMP)
client = app.app.test_client()
connect = sqlite3.connect
for url in ("/immobilisations?annee=2026", "/emprunts?annee=2026"):
    times = []
    queries = []
    statuses = []
    for rep in range(3):
        trace = []

        def traced(*a, **kw):
            cc = connect(*a, **kw)
            cc.set_trace_callback(trace.append)
            return cc

        with patch.object(sqlite3, "connect", traced):
            start = time.perf_counter()
            r = client.get(url)
            times.append(round(time.perf_counter() - start, 4))
        queries.append(len(trace))
        statuses.append(r.status_code)
    out(
        "performance",
        page=url,
        secondes=times,
        mediane=statistics.median(times),
        requetes=queries,
        http=statuses,
    )

# B7 : garde d'une base future, aucun état métier modifié.
c = connect(p2)
c.execute("UPDATE meta SET valeur='12' WHERE cle='version_schema'")
c.commit()
before = contenu(c)
c.close()
r = client.get("/emprunts")
c = connect(p2)
out("schema_futur", http=r.status_code, identique=before == contenu(c))
c.close()
