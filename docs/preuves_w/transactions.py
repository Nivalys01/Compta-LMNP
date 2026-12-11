# ruff: noqa: I001, BLE001, B023
# Probes : erreurs capturées pour le rapport, callbacks exécutés immédiatement.
import commun  # noqa: F401 — amorce le chemin des modules audités
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import depots
import fiscal
import liasse
import init_db
import migrations
import perennite
import recurrentes as re
from commun import (
    AU,
    DU,
    Path,
    base,
    contenu,
    counts,
    date,
    ec,
    em,
    gen,
    out,
    pret,
    revenu,
    sqlite3,
    sys,
)

# A1 : succès/échec dans une transaction appartenant à l'appelant.
for fail in (False, True):
    c, p = base()
    eid = pret(c)
    before = contenu(c)
    c.execute("BEGIN")
    c.execute("INSERT INTO temoin VALUES (1)")
    revenu(c, 123, commit=False)
    error = None
    try:
        em.remplacer_ligne(
            c,
            eid,
            1,
            date_echeance="2026-01-31",
            capital="-1" if fail else "90",
            interets="20",
        )
    except Exception as e:
        error = type(e).__name__
    during = {
        "transaction": c.in_transaction,
        "temoin": c.execute("SELECT COUNT(*) FROM temoin").fetchone()[0],
        "interets": str(em.tableau(c, eid)[0].interets),
    }
    c.rollback()
    out(
        "savepoint",
        echec=fail,
        erreur=error,
        pendant=during,
        identique_apres_rollback=contenu(c) == before,
    )

# A2 : les DDL doivent préserver la transaction, qu'elles aient du travail ou non.
for iso in ("", None):
    for fn in (
        em.assurer_schema,
        ec.assurer_rang,
        ec.assurer_schema,
        re.assurer_schema,
        depots.assurer_schema,
    ):
        for frais in (False, True):
            c, p = base()
            c.isolation_level = iso
            if frais:
                for t in (
                    "emprunt_ligne",
                    "emprunt",
                    "echeance_operation",
                    "echeance_generee",
                    "modele_recurrent",
                    "depot_declaration",
                ):
                    c.execute(f"DROP TABLE {t}")
                c.commit()
            c.execute("BEGIN")
            c.execute("INSERT INTO temoin VALUES (1)")
            fn(c)
            ouvert = c.in_transaction
            c.rollback()
            out(
                "ddl_temoin",
                fonction=fn.__module__ + "." + fn.__name__,
                isolation=iso,
                tables_absentes=frais,
                transaction_apres=ouvert,
                temoin_apres=c.execute("SELECT COUNT(*) FROM temoin").fetchone()[0],
            )
    c, p = base()
    c.isolation_level = iso
    c.execute("DROP INDEX ux_echeance_rang")
    c.execute("ALTER TABLE echeance_generee DROP COLUMN rang")
    c.commit()
    c.execute("BEGIN")
    c.execute("INSERT INTO temoin VALUES (1)")
    ec.assurer_rang(c)
    c.rollback()
    out(
        "alter_temoin",
        isolation=iso,
        temoin=c.execute("SELECT COUNT(*) FROM temoin").fetchone()[0],
        rang_survit=any(
            x[1] == "rang" for x in c.execute("PRAGMA table_info(echeance_generee)")
        ),
    )

for nom in ("renommer", "retablir", "retablir_absent", "generer"):
    c, p = base()
    eid = pret(c)
    if nom == "retablir":
        c.execute(
            "INSERT INTO echeance_generee(source,source_id,date_echeance,etat,genere_le,rang) VALUES ('emprunt',1,'2026-01-31','ecartee','2026-01-31',1)"
        )
        c.commit()
    c.execute("BEGIN")
    c.execute("INSERT INTO temoin VALUES (1)")
    revenu(c, 123, commit=False)
    err = None
    try:
        if nom == "renommer":
            em.renommer(c, eid, preteur="Banque renommée fictive")
        elif nom.startswith("retablir"):
            ec.retablir(c, "emprunt:1:2026-01-31")
        else:
            gen(c)
    except Exception as e:
        err = type(e).__name__
    ouvert = c.in_transaction
    c.rollback()
    out(
        "transaction_appelant",
        fonction=nom,
        erreur=err,
        transaction_apres_appel=ouvert,
        temoin_apres_rollback=c.execute("SELECT COUNT(*) FROM temoin").fetchone()[0],
        loyers_apres_rollback=c.execute(
            "SELECT COALESCE(SUM(montant),0) FROM operation WHERE type='loyer'"
        ).fetchone()[0],
    )
    if nom == "renommer":
        fiscal.cloturer(c, 2026)
        out(
            "liasse_apres_rollback",
            produits_218=liasse.generer(c, 2026)["f2033b"]["produits_218"],
        )

# A3 : deux threads réellement concurrents, chacun sa connexion.
c, p = base()
pret(c)
keys = {x.cle for x in em.apercu(c, DU, AU, aujourd_hui=AU)}
c.close()
bar = threading.Barrier(2)


def worker():
    cc = sqlite3.connect(p, timeout=10)
    bar.wait()
    r = em.generer(cc, DU, AU, keys, aujourd_hui=AU)
    cc.close()
    return {"creees": len(r["creees"]), "non_generees": len(r["non_generees"])}


with ThreadPoolExecutor(2) as pool:
    r = list(pool.map(lambda _: worker(), range(2)))
c = sqlite3.connect(p)
out(
    "concurrence",
    resultats=r,
    tables={
        t: counts(c)[t]
        for t in (
            "ecriture",
            "ligne",
            "operation",
            "echeance_generee",
            "echeance_operation",
        )
    },
)

# A3 : transaction DEFERRED déjà ouverte : le producteur est-il appelé sous verrou ?
c, p = base()
eid = pret(c)
c.execute("BEGIN")
autre = sqlite3.connect(p, timeout=0.1)


def fournisseur():
    autre.execute("UPDATE emprunt SET preteur='Autre fictif' WHERE id=?", (eid,))
    autre.commit()
    return []


err = None
try:
    ec.generer(c, fournisseur, set())
except Exception as e:
    err = type(e).__name__
out(
    "verrou_transaction_preexistante",
    ecriture_autre_connexion_reussie=err is None,
    erreur=err,
)

# A4 : pannes réelles par trigger SQL au troisième INSERT.
for action in ("creation", "csv", "generation"):
    c, p = base()
    if action != "creation":
        eid = pret(c)
    csv = em.exporter_csv(c, eid) if action == "csv" else None
    if action in ("creation", "csv"):
        c.execute(
            "CREATE TRIGGER panne BEFORE INSERT ON emprunt_ligne WHEN NEW.rang=3 BEGIN SELECT RAISE(ABORT,'PANNE FICTIVE rang 3'); END"
        )
    else:
        c.execute(
            "CREATE TRIGGER panne BEFORE INSERT ON operation WHEN (SELECT COUNT(*) FROM operation)>=2 BEGIN SELECT RAISE(ABORT,'PANNE FICTIVE operation 3'); END"
        )
    c.commit()
    before = contenu(c)
    bc = counts(c)
    err = None
    try:
        if action == "creation":
            pret(c)
        elif action == "csv":
            em.importer_csv(c, eid, csv.encode())
        else:
            gen(c)
    except Exception as e:
        err = type(e).__name__
    out(
        "panne_lot",
        action=action,
        erreur=err,
        identique=contenu(c) == before,
        avant=bc,
        apres=counts(c),
    )

# Restauration : deux dépôts, panne au deuxième report dans la base cible.
c, p = base()
revenu(c)
c.close()
sv = perennite.sauvegarder(str(p), motif="avant-cloture")
# Le trigger est inclus dans la sauvegarde, pour que l'échec survienne dans reporter.
s = sqlite3.connect(sv)
s.execute(
    "CREATE TRIGGER panne_depot BEFORE INSERT ON depot_declaration WHEN (SELECT COUNT(*) FROM depot_declaration)>=1 BEGIN SELECT RAISE(ABORT,'PANNE FICTIVE depot 2'); END"
)
s.commit()
s.close()
c = sqlite3.connect(p)
revenu(c, 200)
fiscal.cloturer(c, 2026)
for t in ("liasse_2031", "2042_c_pro"):
    depots.enregistrer(
        c,
        annee=2026,
        type=t,
        nature="initiale",
        date_depot="2027-05-01",
        aujourd_hui=date(2027, 5, 2),
    )
before = contenu(c)
bc = counts(c)
c.close()
err = None
try:
    perennite.restaurer(str(p), sv)
except Exception as e:
    err = type(e).__name__
c = sqlite3.connect(p)
out(
    "panne_restauration",
    erreur=err,
    identique=contenu(c) == before,
    avant=bc,
    apres=counts(c),
    loyers_apres=c.execute(
        "SELECT SUM(montant) FROM operation WHERE type='loyer'"
    ).fetchone()[0],
    copies_surete=len(
        list(Path(perennite.dossier_sauvegardes(str(p))).glob("*avant-restauration*"))
    ),
)
c.close()
surete = next(Path(perennite.dossier_sauvegardes(str(p))).glob("*avant-restauration*"))
s = sqlite3.connect(surete)
out(
    "contenu_surete",
    identique=contenu(s) == before,
    depots=counts(s)["depot_declaration"],
)
s.close()
perennite.restaurer(str(p), str(surete))
c = sqlite3.connect(p)
out(
    "recuperation_surete",
    identique=contenu(c) == before,
    depots=counts(c)["depot_declaration"],
    loyers=c.execute(
        "SELECT SUM(montant) FROM operation WHERE type='loyer'"
    ).fetchone()[0],
)

# A4/B6 : schéma 10 sans rang ; panne après ALTER et avant index.
for duplicate in (False, True):
    c, p = base()
    revenu(c)
    for t in ("emprunt_ligne", "emprunt"):
        c.execute(f"DROP TABLE {t}")
    c.execute("DROP INDEX ux_echeance_rang")
    if not duplicate:
        c.execute("ALTER TABLE echeance_generee DROP COLUMN rang")
    else:
        for d in ("2026-01-01", "2026-02-01"):
            c.execute(
                "INSERT INTO echeance_generee(source,source_id,date_echeance,etat,genere_le,rang) VALUES ('emprunt',1,?,'ecartee','2026-01-01',1)",
                (d,),
            )
    c.execute("UPDATE meta SET valeur='10' WHERE cle='version_schema'")
    c.commit()
    bc = counts(c)
    c.close()
    real_connect = sqlite3.connect

    def connect(*a, **kw):
        cc = real_connect(*a, **kw)
        if str(a[0]) == str(p):
            cc.set_authorizer(
                lambda action, a, b, db, src: (
                    sqlite3.SQLITE_DENY
                    if action == sqlite3.SQLITE_CREATE_INDEX and a == "ux_echeance_rang"
                    else sqlite3.SQLITE_OK
                )
            )
        return cc

    err = None
    try:
        if duplicate:
            migrations.migrer(str(p))
        else:
            with patch.object(sqlite3, "connect", connect):
                migrations.migrer(str(p))
    except Exception as e:
        err = type(e).__name__
    c = real_connect(p)
    out(
        "panne_migration",
        doublons=duplicate,
        erreur=err,
        avant=bc,
        apres=counts(c),
        version=init_db.version_base(c),
        rang_present=any(
            x[1] == "rang" for x in c.execute("PRAGMA table_info(echeance_generee)")
        ),
        index_present=c.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE name='ux_echeance_rang'"
        ).fetchone()[0],
    )
out("environnement", python=sys.version.split()[0], sqlite=sqlite3.sqlite_version)
