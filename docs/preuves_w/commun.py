"""Données exclusivement fictives pour la passe W."""

import json
import os
import sqlite3  # noqa: F401 — réexport utilisé par les probes
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PKG = Path(os.environ.get("AUDIT_W_PACKAGE", ROOT / "compta_lmnp"))
sys.path[:0] = [str(PKG / "modules"), str(PKG)]
import echeancier as ec
import emprunts as em
import init_db
import operations as op

TMP = Path(tempfile.mkdtemp(prefix="audit-w-fictif-"))
DU, AU = date(2026, 1, 1), date(2026, 12, 31)
ec._aujourd_hui = lambda: AU


def out(nom, **kw):
    print(
        nom, json.dumps(kw, ensure_ascii=False, sort_keys=True, default=str), flush=True
    )


def base():
    p = TMP / f"{len(list(TMP.glob('*.db')))}.db"
    c = init_db.init(str(p), "blanc", annee_cible=2026)
    c.execute(
        "INSERT INTO exploitant(nom,siren,adresse) VALUES ('AUDIT FICTIF','000000000','Adresse fictive')"
    )
    c.execute(
        "INSERT INTO bien(exploitant_id,libelle,date_acquisition) VALUES (1,'Bien fictif','2026-01-01')"
    )
    c.execute("CREATE TABLE temoin (n INTEGER)")
    c.commit()
    return c, p


def pret(c, **kw):
    d = {
        "bien_id": 1,
        "preteur": "Banque fictive",
        "capital": "1200",
        "taux": "12",
        "nb_echeances": 12,
        "periodicite": "mensuelle",
        "date_deblocage": "2026-01-01",
        "date_premiere_echeance": "2026-01-31",
        "assurance": "2.50",
    }
    d.update(kw)
    return em.creer(c, **d)


def revenu(c, montant=1000, commit=True):
    return op.saisir(
        c,
        type="loyer",
        montant=montant,
        date_operation="2026-01-05",
        bien_id=1,
        periode="2026-01",
        commit=commit,
    )


def counts(c):
    return {
        t: c.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
        for (t,) in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    }


def contenu(c):
    return {
        t: c.execute(f'SELECT * FROM "{t}" ORDER BY rowid').fetchall()
        for t in counts(c)
    }


def gen(c):
    a = em.apercu(c, DU, AU, aujourd_hui=AU)
    return em.generer(c, DU, AU, {x.cle for x in a}, aujourd_hui=AU)
