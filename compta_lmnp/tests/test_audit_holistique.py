# Compta LMNP — Copyright © 2026 Sylvain FAURE et les contributeurs.
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Audit holistique 8.61.0 (docs/AUDIT_HOLISTIQUE_v8.61.0_2026-11-17.md) —
un test de non-régression par constat, nommé d'après lui.

Tous les scénarios portent sur des dossiers FICTIFS construits ici
(« AUDIT FICTIF », SIREN 000000000) : la suite tourne à l'identique sur un
clone public.

Lancer :  pytest -q tests/test_audit_holistique.py
"""
import importlib
import io
import os
import re
import sqlite3
import threading
from urllib.parse import unquote_plus

import conftest  # noqa: F401  (chemins d'import)

import pytest

import cession
import controles
import fiscal
import init_db
import liasse
import operations
import reprise


# ── Fabrique de dossiers fictifs (reprise de l'annexe A du rapport) ─────────

def _base(tmp_path, annee, nom="principal"):
    d = tmp_path / nom
    d.mkdir()
    db = str(d / "compta.db")
    conn = init_db.init(db, "blanc", annee_cible=annee)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("INSERT INTO exploitant(nom,siren,adresse) VALUES "
                 "('AUDIT FICTIF','000000000','1 rue Fictive')")
    conn.commit()
    return conn, db, str(d)


def _bien(conn, libelle, acquisition, prix):
    bid = conn.execute(
        "INSERT INTO bien(exploitant_id,libelle,date_acquisition,prix_total,"
        "quote_part_terrain) VALUES (1,?,?,?,0.1)",
        (libelle, acquisition, prix)).lastrowid
    conn.commit()
    return bid


def _composant(conn, bien_id, lib, vb, duree, dms, immo, amort, exercice):
    cid = conn.execute(
        "INSERT INTO composant(bien_id,libelle,valeur_brute,duree_annees,"
        "date_mise_service,compte_immo,compte_amort,amortissable) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (bien_id, lib, vb, duree, dms, immo, amort,
         1 if duree else 0)).lastrowid
    operations.saisir_acquisition(conn, compte_immo=immo, montant=vb,
                                  date_operation=dms, libelle=lib,
                                  exercice=exercice)
    conn.commit()
    return cid


def _loyers(conn, bien_id, annee, montant):
    for m in range(1, 13):
        operations.saisir(conn, type="loyer", montant=montant,
                          date_operation=f"{annee}-{m:02d}-05",
                          periode=f"{annee}-{m:02d}", bien_id=bien_id,
                          exercice=annee)


def _deux_biens(tmp_path):
    """Deux logements acquis le 01/01/2023, 2023 et 2024 clos, 2025 ouvert."""
    conn, db, d = _base(tmp_path, 2023)
    b1 = _bien(conn, "Logement fictif 1", "2023-01-01", 112000)
    b2 = _bien(conn, "Logement fictif 2", "2023-01-01", 60000)
    ids = {
        "terrain1": _composant(conn, b1, "Terrain 1", 12000, None,
                               "2023-01-01", "211550", None, 2023),
        "bati1": _composant(conn, b1, "Bati 1", 100000, 40, "2023-01-01",
                            "213150", "281315", 2023),
        "agen2": _composant(conn, b2, "Agencements 2", 50000, 20,
                            "2023-01-01", "218100", "281810", 2023),
        "mob2": _composant(conn, b2, "Mobilier 2", 10000, 10, "2023-01-01",
                           "218400", "281840", 2023),
    }
    for an in (2023, 2024):
        if an > 2023:
            reprise.ouvrir_exercice(conn, an)
        _loyers(conn, b1, an, 900)
        _loyers(conn, b2, an, 900)
        fiscal.cloturer(conn, an)
    reprise.ouvrir_exercice(conn, 2025)
    return conn, db, d, ids


def _client(monkeypatch, db, d):
    monkeypatch.setenv("COMPTA_DB", db)
    monkeypatch.setenv("COMPTA_DB_BAC_A_SABLE", os.path.join(d, "bac.db"))
    import app as app_mod
    importlib.reload(app_mod)
    app_mod.HERE = d
    app_mod.app.config["TESTING"] = True
    return app_mod, app_mod.app.test_client()


def _message(r):
    loc = unquote_plus(r.headers.get("Location", ""))
    for cle in ("ok=", "err=", "warn="):
        if cle in loc:
            return cle[:-1].upper() + " " + loc.split(cle, 1)[1]
    return f"HTTP {r.status_code}"


# ── H-02 : clôture = gel de la 2033-C ───────────────────────────────────────

@pytest.mark.parametrize("geste", ["bien entier", "composant seul"])
def test_h02_2033c_close_inchangee_apres_cession(tmp_path, geste):
    conn, _db, _d, ids = _deux_biens(tmp_path)
    avant = liasse.immobilisations_2033c(conn, 2024)
    if geste == "bien entier":
        cession.ceder_bien(conn, 1, "2025-06-30", 130000)
    else:
        cession.ceder_composant(conn, ids["mob2"], "2025-06-30", 6000)
    apres = liasse.immobilisations_2033c(conn, 2024)
    assert apres["totaux"] == avant["totaux"]
    assert apres["totaux"]["brut_fin"] == 172000.0
    assert apres["totaux"]["diminutions"] == 0.0
    assert liasse.generer(conn, 2024)["conforme"]


def test_h02_2033c_de_l_annee_de_cession_montre_la_sortie(tmp_path):
    conn, _db, _d, ids = _deux_biens(tmp_path)
    cession.ceder_composant(conn, ids["mob2"], "2025-06-30", 6000)
    t = liasse.immobilisations_2033c(conn, 2025)["totaux"]
    assert t["diminutions"] == 10000.0
    assert t["brut_fin"] == 162000.0
    # L'exercice suivant ne voit plus le composant sorti.
    fiscal.cloturer(conn, 2025, forcer=True)
    reprise.ouvrir_exercice(conn, 2026)
    t26 = liasse.immobilisations_2033c(conn, 2026)["totaux"]
    assert t26["brut_debut"] == 162000.0 and t26["diminutions"] == 0.0


# ── H-05 : ordre des colonnes de la 2033-C dans le PDF ──────────────────────

def test_h05_pdf_2033c_ordre_des_colonnes(tmp_path, monkeypatch):
    pytest.importorskip("reportlab")
    import liasse_pdf
    conn, _db, _d, _ids = _deux_biens(tmp_path)
    tables = []
    original = liasse_pdf._table

    def espion(lignes, *a, **k):
        tables.append(lignes)
        return original(lignes, *a, **k)
    monkeypatch.setattr(liasse_pdf, "_table", espion)
    liasse_pdf.generer_pdf(liasse.generer(conn, 2024), io.BytesIO())
    t = next(x for x in tables
             if x and len(x[0]) == 9 and x[0][0] == "Rubrique")
    entete, totaux = t[0], t[-1]
    c = liasse.immobilisations_2033c(conn, 2024)["totaux"]
    attendu = {"Brut début": c["brut_debut"], "Augment.": c["augmentations"],
               "Diminutions": c["diminutions"], "Brut fin": c["brut_fin"],
               "Dotation": c["dotation"], "Amort. fin": c["amort_fin"]}
    for titre, valeur in attendu.items():
        imprime = totaux[entete.index(titre)]
        assert imprime == liasse_pdf._eur(valeur), titre


# ── H-03 : après cession, pas de faux « amortissements antérieurs » ─────────

def test_h03_cession_puis_exercice_suivant_sans_amort_anterieurs(tmp_path):
    conn, _db, _d = _base(tmp_path, 2023)
    b1 = _bien(conn, "Logement fictif 1", "2023-01-01", 112000)
    _composant(conn, b1, "Bati 1", 100000, 40, "2023-01-01", "213150",
               "281315", 2023)
    b2 = _bien(conn, "Logement fictif 2", "2023-01-01", 60000)
    _composant(conn, b2, "Agencements 2", 50000, 20, "2023-01-01", "218100",
               "281810", 2023)
    for an in (2023, 2024):
        if an > 2023:
            reprise.ouvrir_exercice(conn, an)
        _loyers(conn, b1, an, 900)
        _loyers(conn, b2, an, 900)
        if an == 2024:
            cession.ceder_bien(conn, b1, "2024-12-31", 130000)
        fiscal.cloturer(conn, an)
    reprise.ouvrir_exercice(conn, 2025)
    _loyers(conn, b2, 2025, 900)
    bloquants = [a.code for a in controles.controler(conn, 2025)
                 if a.niveau == controles.BLOQUANT]
    assert "AMORT_ANTERIEURS" not in bloquants
    assert "AMORT_CUMUL_FIN" not in bloquants
    with pytest.raises(ValueError):
        operations.reprendre_amortissements_anterieurs(conn, 2025)
    fiscal.cloturer(conn, 2025)                 # sans « Forcer »
    L = liasse.generer(conn, 2025)
    assert L["f2033a"]["amortissements_030"] == \
        L["f2033c"]["totaux"]["amort_fin"]


def test_h03_composant_vendu_seul_ne_bloque_pas_les_exercices_suivants(
        tmp_path):
    conn, _db, _d, ids = _deux_biens(tmp_path)
    cession.ceder_composant(conn, ids["mob2"], "2025-06-30", 6000)
    fiscal.cloturer(conn, 2025)
    reprise.ouvrir_exercice(conn, 2026)
    bloquants = [a.code for a in controles.controler(conn, 2026)
                 if a.niveau == controles.BLOQUANT]
    assert "AMORT_CUMUL_FIN" not in bloquants
    assert "AMORT_ANTERIEURS" not in bloquants


# ── H-04 : un excédent déjà déduit ne se reprend pas par 108000 ─────────────

def test_h04_correction_duree_puis_reprise_ne_deduit_pas_deux_fois(tmp_path):
    conn, _db, _d = _base(tmp_path, 2020)
    b = _bien(conn, "Logement fictif", "2020-01-01", 12000)
    cid = _composant(conn, b, "Agencements", 12000, 10, "2020-01-01",
                     "218100", "281810", 2020)
    total = 0.0
    for an in range(2020, 2042):
        if an > 2020:
            reprise.ouvrir_exercice(conn, an)
        operations.saisir(conn, type="loyer", montant=9000,
                          date_operation=f"{an}-06-05", periode=f"{an}-06",
                          bien_id=b, exercice=an)
        if an == 2023:
            conn.execute("UPDATE composant SET duree_annees=20 WHERE id=?",
                         (cid,))
            conn.commit()
            codes = {a.code: a.niveau for a in controles.controler(conn, an)}
            assert codes.get("AMORT_EXCEDENT_DEDUIT") == controles.AVERTISSEMENT
            assert "AMORT_ANTERIEURS" not in codes
            with pytest.raises(ValueError, match="déjà été déduit"):
                operations.reprendre_amortissements_anterieurs(conn, an)
        total += fiscal.cloturer(conn, an)["agregats"]["dotation"]  # sans forcer
    assert round(total, 2) == 12000.00


# ── H-18 : la dotation de sortie d'un composant vendu seul a un bien ────────

def test_h18_dotations_par_bien_egalent_le_global(tmp_path):
    conn, _db, _d, ids = _deux_biens(tmp_path)
    cession.ceder_composant(conn, ids["mob2"], "2025-06-30", 6000)
    _loyers(conn, 1, 2025, 900)
    r = fiscal.cloturer(conn, 2025)
    par_bien = conn.execute(
        "SELECT ROUND(SUM(dotation_bien), 2) FROM suivi_39c_bien "
        "WHERE exercice_annee=2025").fetchone()[0]
    assert par_bien == pytest.approx(r["agregats"]["dotation"], abs=0.01)


# ── H-07 : le jeton d'import se consomme une seule fois ─────────────────────

def test_h07_import_double_validation_meme_jeton(tmp_path, monkeypatch):
    conn, db, d = _base(tmp_path, 2026)
    _bien(conn, "Studio fictif", "2026-01-01", 100000)
    conn.close()
    app_mod, c = _client(monkeypatch, db, d)
    csv = ("Date;Libellé;Montant\n05/03/2026;VIR LOYER MARS;820,00\n"
           "06/03/2026;PRLV ASSURANCE HABITATION;-45,10\n").encode("utf-8")
    r = c.post("/import/proposer", data={
        "annee": "2026", "releve": (io.BytesIO(csv), "r.csv")},
        content_type="multipart/form-data")
    page = r.get_data(as_text=True)
    jeton = re.search(r'name="jeton" value="([0-9a-f]{32})"', page).group(1)
    lignes = re.findall(r'name="ligne" value="(\d+)"', page)
    depart = threading.Barrier(2)

    def valider():
        cl = app_mod.app.test_client()
        depart.wait()
        cl.post("/import/valider", data={"jeton": jeton, "ligne": lignes})
    fils = [threading.Thread(target=valider) for _ in range(2)]
    for f in fils:
        f.start()
    for f in fils:
        f.join()
    k = sqlite3.connect(db)
    n = k.execute("SELECT COUNT(*) FROM operation WHERE source LIKE "
                  "'import%'").fetchone()[0]
    k.close()
    assert n == len(lignes) == 2
    # Une troisième validation, plus tard, ne saisit rien non plus.
    r = c.post("/import/valider", data={"jeton": jeton, "ligne": lignes})
    assert _message(r).startswith(("ERR", "WARN"))
    k = sqlite3.connect(db)
    assert k.execute("SELECT COUNT(*) FROM operation WHERE source LIKE "
                     "'import%'").fetchone()[0] == 2
    k.close()


# ── H-08 : un formulaire porte l'identité de son dossier ────────────────────

def test_h08_formulaire_d_un_autre_dossier_refuse(tmp_path, monkeypatch):
    conn, db, d = _base(tmp_path, 2026)
    _bien(conn, "Studio fictif", "2026-01-01", 100000)
    conn.close()
    app_mod, c = _client(monkeypatch, db, d)
    import dossiers
    c.post("/dossiers/creer", data={"nom": "Second fictif"})
    db2 = dossiers.chemin_db(d, "second-fictif")
    c.post("/dossiers/ouvrir", data={"slug": "principal"})
    page = c.get("/saisie?annee=2026").get_data(as_text=True)   # onglet A
    champ = re.search(r'name="_dossier" value="([^"]+)"', page)
    assert champ and champ.group(1) == "principal"
    c.post("/dossiers/ouvrir", data={"slug": "second-fictif"})  # onglet B

    def n(p):
        k = sqlite3.connect(p)
        x = k.execute("SELECT COUNT(*) FROM operation").fetchone()[0]
        k.close()
        return x
    avant = (n(db), n(db2))
    r = c.post("/saisir", data={
        "_dossier": champ.group(1), "annee": 2026, "type": "loyer",
        "montant": "820", "date_operation": "2026-11-05",
        "periode": "2026-11", "bien_id": "1"})
    assert r.status_code == 409
    assert (n(db), n(db2)) == avant


# ── H-06 : à-nouveaux construits après coup ─────────────────────────────────

def test_h06_an_apres_cloture_tardive(tmp_path, monkeypatch):
    conn, db, d = _base(tmp_path, 2025)
    b = _bien(conn, "Studio fictif", "2025-01-01", 100000)
    _composant(conn, b, "Bâtiment", 100000, 40, "2025-01-01", "213150",
               "281315", 2025)
    _loyers(conn, b, 2025, 800)
    conn.close()
    _app, c = _client(monkeypatch, db, d)
    assert _message(c.post("/exercice/ouvrir", data={"annee": "2026"})
                    ).startswith("OK")
    c.post("/saisir", data={"type": "loyer", "montant": "800",
                            "date_operation": "2026-01-05", "annee": "2026",
                            "bien_id": "1", "periode": "2026-01"})
    assert _message(c.post("/cloturer", data={"annee": "2025"})
                    ).startswith("OK")
    page = c.get("/exercice/nouveau").get_data(as_text=True)
    assert "Reprendre le bilan dans 2026" in page
    r = c.post("/exercice/reprendre-bilan", data={"annee": "2026"})
    assert _message(r).startswith("OK"), _message(r)
    # Une seconde reprise est refusée : le résultat serait affecté deux fois.
    assert _message(c.post("/exercice/reprendre-bilan",
                           data={"annee": "2026"})).startswith("ERR")
    k = sqlite3.connect(db)
    k.row_factory = sqlite3.Row
    bl = [a.code for a in controles.controler(k, 2026)
          if a.niveau == controles.BLOQUANT]
    assert "AN_ABSENTS" not in bl
    a = liasse.generer(k, 2026)["f2033a"]
    assert a["immo_corporelles_brut_028"] == 100000.0
    k.close()


# ── H-09 / H-13 : grammaire unique côté serveur ─────────────────────────────

@pytest.mark.parametrize("car", [" ", " ", "\x0b", "\x0c", "\x1c",
                                 "\x1d", "\x1e", "\x85"])
def test_h09_libelle_separateurs_unicode(tmp_path, car):
    conn, _db, _d = _base(tmp_path, 2025)
    b = _bien(conn, "Studio fictif", "2025-01-01", 100000)
    with pytest.raises(ValueError, match="interdit dans un FEC"):
        operations.saisir(conn, type="loyer", montant=800,
                          date_operation="2025-01-05", periode="2025-01",
                          bien_id=b, libelle=f"Loyer{car}janvier")


def test_h09_lecteur_fec_ne_coupe_que_sur_les_fins_de_ligne(tmp_path):
    import fec_io
    entete = "\t".join(["JournalCode", "JournalLib", "EcritureNum",
                        "EcritureDate", "CompteNum", "CompteLib",
                        "CompAuxNum", "CompAuxLib", "PieceRef", "PieceDate",
                        "EcritureLib", "Debit", "Credit", "EcritureLet",
                        "DateLet", "ValidDate", "Montantdevise", "Idevise"])
    ligne = "\t".join(["BQ", "Banque", "1", "20250105", "706000", "Loyers",
                       "", "", "P1", "20250105", "Loyer janvier", "",
                       "800,00", "", "", "20250105", "", ""])
    p = tmp_path / "FEC.txt"
    p.write_bytes((entete + "\r\n" + ligne + "\r\n").encode("utf-8"))
    tete, lignes = fec_io.lire_brut(str(p))
    assert len(tete) == 18 and len(lignes) == 1 and len(lignes[0]) == 18


@pytest.mark.parametrize("date", ["2024-6-1", " 2024-06-01", "+2024-06-01",
                                  "２０２４-06-01", "2024-02-30", "1800-01-01"])
def test_h13_dates_canoniques(tmp_path, date):
    import grammaire
    with pytest.raises(ValueError):
        grammaire.date_iso(date, "Date")


def test_h13_fiches_validees_cote_serveur(tmp_path, monkeypatch):
    conn, db, d = _base(tmp_path, 2025)
    conn.close()
    _app, c = _client(monkeypatch, db, d)
    refus = [
        ("/immobilisations/bien", {"libelle": "X", "date_acquisition":
                                   "2025-13-45"}),
        ("/immobilisations/bien", {"libelle": "X", "prix_total": "-5"}),
        ("/immobilisations/bien", {"libelle": "X", "quote_part_terrain": "150"}),
        ("/exercice/ouvrir", {"annee": "1800"}),
        ("/exercice/ouvrir", {"annee": "2026", "date_debut": "n'importe quoi"}),
        ("/exercice/ouvrir", {"annee": "2026", "date_fin": "2026-06-30"}),
    ]
    for url, data in refus:
        assert _message(c.post(url, data=data)).startswith("ERR"), (url, data)
    k = sqlite3.connect(db)
    assert k.execute("SELECT COUNT(*) FROM bien").fetchone()[0] == 0
    assert k.execute("SELECT COUNT(*) FROM exercice "
                     "WHERE annee IN (1800, 2026)").fetchone()[0] == 0
    k.close()
    # Composant : compte de charge, date manquante, mise en service future.
    c.post("/immobilisations/bien", data={"libelle": "Studio",
                                          "prix_total": "100000"})
    for data in ({"compte_immo": "614100", "duree_annees": "0"},
                 {"compte_immo": "218400", "duree_annees": "10"},
                 {"compte_immo": "218400", "duree_annees": "10",
                  "date_mise_service": "2030-01-01"}):
        r = c.post("/immobilisations/composant", data={
            "bien_id": "1", "libelle": "Mobilier", "valeur_brute": "1000",
            **data})
        assert _message(r).startswith("ERR"), data
    k = sqlite3.connect(db)
    assert k.execute("SELECT COUNT(*) FROM composant").fetchone()[0] == 0
    k.close()


def test_h13_siren_controle_par_la_cle(tmp_path, monkeypatch):
    import grammaire
    assert grammaire.siren("123 456 782") == "123456782"
    for faux in ("PAS-UN-SIREN", "123456789", "12345678", ""):
        with pytest.raises(ValueError):
            grammaire.siren(faux)
    conn, db, d = _base(tmp_path, 2025)
    conn.execute("DELETE FROM exploitant")
    conn.commit()
    conn.close()
    _app, c = _client(monkeypatch, db, d)
    r = c.post("/immobilisations/exploitant",
               data={"nom": "Fictif", "siren": "PAS-UN-SIREN"})
    assert _message(r).startswith("ERR")


def test_h13_montant_invraisemblable_refuse(tmp_path):
    conn, _db, _d = _base(tmp_path, 2025)
    b = _bien(conn, "Studio fictif", "2025-01-01", 100000)
    for m in (1e15, 1e308):
        with pytest.raises(ValueError):
            operations.saisir(conn, type="loyer", montant=m,
                              date_operation="2025-01-05", periode="2025-01",
                              bien_id=b)


def test_h13_exercice_illisible_sans_500(tmp_path, monkeypatch):
    conn, db, d = _base(tmp_path, 2025)
    conn.execute("INSERT INTO exercice(annee,date_debut,date_fin,statut) "
                 "VALUES (2026,'n importe quoi','2026-06-30','ouvert')")
    conn.commit()
    conn.close()
    _app, c = _client(monkeypatch, db, d)
    for u in ("/saisie?annee=2025", "/saisie?annee=2026",
              "/recurrentes?annee=2025"):
        assert c.get(u).status_code == 200, u


# ── H-11 / H-42 : une garde qui ne peut pas lire ne conclut pas « ok » ─────

def test_h11_restauration_lecture_depots_en_echec_refuse(tmp_path,
                                                         monkeypatch):
    import depots
    import perennite
    conn, db, _d, _ids = _deux_biens(tmp_path)
    conn.commit()
    sauvegarde = perennite.sauvegarder(db, "test")
    depots.enregistrer(conn, annee=2024, type=next(iter(depots.TYPES)),
                       nature="initiale", date_depot="2025-05-10",
                       reference="ACCUSE-FICTIF")
    conn.commit()
    conn.close()

    def lecture_en_echec(_chemin):
        raise depots.LectureDepotsImpossible("lecture injectée en échec")
    monkeypatch.setattr(depots, "lire_pour_report", lecture_en_echec)
    with pytest.raises(ValueError, match="dépôts de déclaration"):
        perennite.restaurer(db, sauvegarde)
    k = sqlite3.connect(db)
    assert k.execute("SELECT COUNT(*) FROM depot_declaration").fetchone()[0] == 1
    k.close()


def test_h42_version_de_schema_illisible_n_est_pas_zero(tmp_path):
    conn, _db, _d = _base(tmp_path, 2025)
    conn.execute("UPDATE meta SET valeur='onze' WHERE cle='version_schema'")
    conn.commit()
    with pytest.raises(init_db.VersionIllisible):
        init_db.version_base(conn)


# ── H-10 / H-22 : le contrôle anti-fuite lit tout ce qui part ───────────────

def _depot_fictif(tmp_path, monkeypatch, empreintes=None, montants=()):
    import subprocess
    import verifier_depot
    repo = tmp_path / "depot"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    for cle, val in (("user.email", "audit@exemple.invalid"),
                     ("user.name", "Audit fictif")):
        subprocess.run(["git", "config", cle, val], cwd=repo, check=True)
    monkeypatch.setattr(verifier_depot, "_empreintes", lambda: empreintes or [
        ("nom de l'exploitant", "FICTIVE Camille"),
        ("SIREN", "000000000")])
    monkeypatch.setattr(verifier_depot, "_montants_reels",
                        lambda: list(montants))
    monkeypatch.setattr(verifier_depot, "OPAQUES_VERIFIES",
                        str(tmp_path / "opaques_verifies.txt"))
    return repo


def test_h10_verifier_depot_nom_accentue(tmp_path, monkeypatch):
    import subprocess
    import verifier_depot
    repo = _depot_fictif(tmp_path, monkeypatch)
    (repo / "relevé.txt").write_text("FICTIVE Camille 000000000\n",
                                     encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    alertes = verifier_depot.verifier(str(repo))["alertes"]
    assert any(a["fichier"] == "relevé.txt" and a["gravite"] == "BLOQUANT"
               for a in alertes), alertes


@pytest.mark.parametrize("contenu", [
    "Camille Fictive",                     # ordre inversé
    "SIREN : 000 000 000",                         # SIREN espacé
    "FICTIVE&#32;Camille",                 # entité HTML
])
def test_h22_contournements_detectes(tmp_path, monkeypatch, contenu):
    import verifier_depot
    repo = _depot_fictif(tmp_path, monkeypatch)
    (repo / "note.txt").write_text(contenu, encoding="utf-8")
    alertes = verifier_depot.verifier(str(repo))["alertes"]
    assert any(a["fichier"] == "note.txt" and a["gravite"] == "BLOQUANT"
               for a in alertes), (contenu, alertes)


def test_h22_utf16_et_montants_reels(tmp_path, monkeypatch):
    import verifier_depot
    repo = _depot_fictif(tmp_path, monkeypatch, montants=["12345,67"])
    (repo / "export.txt").write_bytes(
        "FICTIVE Camille".encode("utf-16"))
    (repo / "calage.py").write_text("ATTENDU = 12 345.67\n", encoding="utf-8")
    fautifs = {a["fichier"] for a in verifier_depot.verifier(str(repo))[
        "alertes"] if a["gravite"] == "BLOQUANT"}
    assert {"export.txt", "calage.py"} <= fautifs


def test_h22_fichier_non_lu_bloque(tmp_path, monkeypatch):
    import verifier_depot
    repo = _depot_fictif(tmp_path, monkeypatch)
    (repo / "image.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)
    (repo / "binaire.dat").write_bytes(b"\x00\x01\x02\xff" * 64)
    graves = {a["fichier"]: a["gravite"] for a in verifier_depot.verifier(
        str(repo))["alertes"]}
    assert graves == {"image.png": "BLOQUANT", "binaire.dat": "BLOQUANT"}
    verifier_depot.approuver("image.png", str(repo))
    graves = {a["fichier"] for a in verifier_depot.verifier(str(repo))[
        "alertes"]}
    assert graves == {"binaire.dat"}


def test_h22_pre_push_inspecte_les_commits(tmp_path, monkeypatch):
    """Un fichier commité puis retiré, ou un nom dans un message de commit,
    n'est plus dans l'arbre de travail : seule l'inspection des commits
    poussés le voit."""
    import subprocess
    import verifier_depot
    repo = _depot_fictif(tmp_path, monkeypatch)
    g = lambda *a: subprocess.run(["git", *a], cwd=repo, check=True,  # noqa: E731
                                  capture_output=True)
    (repo / "propre.txt").write_text("rien\n", encoding="utf-8")
    g("add", ".")
    g("commit", "-qm", "base")
    base = g("rev-parse", "HEAD").stdout.decode().strip()
    (repo / "fuite.txt").write_text("FICTIVE Camille\n",
                                    encoding="utf-8")
    g("add", ".")
    g("commit", "-qm", "ajout")
    g("rm", "-q", "fuite.txt")
    g("commit", "-qm", "retrait — pour FICTIVE Camille")
    assert verifier_depot.verifier(str(repo))["alertes"] == []
    alertes = verifier_depot.verifier_plage(f"{base}..HEAD", str(repo))
    quoi = {a["fichier"].split(":")[-1] for a in alertes}
    assert "fuite.txt" in quoi
    assert any(a["motif"].startswith("message de commit") for a in alertes)


# ── H-01 : la démonstration est construite, pas dérivée du réel ─────────────

def test_h01_demo_construite_et_publiee_a_l_identique(tmp_path, monkeypatch):
    """Le jeu publié est EXACTEMENT celui que le générateur construit, sans
    rien lire du dossier privé : régénéré ici dans un dossier jetable, il
    doit coïncider à l'octet avec les fichiers du dépôt."""
    import export_fec
    import outils_demo
    monkeypatch.setattr(outils_demo, "SEED_DEMO", str(tmp_path / "seed.sql"))
    conn = outils_demo.construire_dossier(str(tmp_path / "demo.db"))
    fec = tmp_path / "FEC.txt"
    export_fec.exporter(conn, outils_demo.DERNIER_EXERCICE, str(fec))
    outils_demo.ecrire_seed(conn, str(tmp_path / "seed.sql"))
    conn.close()
    racine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    assert fec.read_bytes() == open(os.path.join(
        racine, "demo", "FEC_DEMO_2025.txt"), "rb").read()
    assert (tmp_path / "seed.sql").read_bytes() == open(os.path.join(
        racine, "seed_demo.sql"), "rb").read()


def test_h01_le_generateur_ne_lit_pas_le_dossier_prive():
    src = open(conftest.source("outils_demo.py"), encoding="utf-8").read()
    corps = src.split('"""', 2)[2]            # hors docstring de module
    for interdit in ("reference", "seed_exemple", "termes_a_anonymiser",
                     "COEFFICIENT"):
        assert interdit not in corps, interdit


def test_h01_demo_non_reversible():
    """Sur le poste qui détient le dossier réel : aucun montant distinctif
    réel dans la démonstration, et aucun rapport constant entre les montants
    de la démonstration et ceux du réel."""
    import verifier_depot
    racine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    reel = os.path.join(racine, "reference", "FEC_REFERENCE_2025.txt")
    if not os.path.exists(reel):
        pytest.skip("dossier privé absent : rien à comparer")
    import fec_io
    montants_reels = verifier_depot._montants_reels()
    for nom in ("demo/FEC_DEMO_2025.txt", "seed_demo.sql"):
        texte = open(os.path.join(racine, nom), encoding="utf-8").read()
        assert not verifier_depot._Recherche([], montants_reels).trouver(
            texte), nom

    def montants(chemin):
        tete, lignes = fec_io.lire_brut(chemin)
        i, j = tete.index("Debit"), tete.index("Credit")
        out = []
        for x in lignes:
            for k in (i, j):
                v = (x[k] or "0").replace(",", ".")
                if float(v) > 0:
                    out.append(float(v))
        return sorted(out)
    demo = set(montants(os.path.join(racine, "demo", "FEC_DEMO_2025.txt")))
    vrai = set(montants(reel))
    # Le coefficient le plus « explicatif » : celui qui, appliqué au réel,
    # retrouve le plus de montants de la démonstration. Avec l'ancien jeu
    # dérivé (× 0,78), il en expliquait près de neuf sur dix.
    from collections import defaultdict
    expliques = defaultdict(set)
    for d in demo:
        for r in vrai:
            expliques[round(d / r, 4)].add(d)
    meilleur = max((len(v) for v in expliques.values()), default=0)
    assert meilleur <= 0.25 * len(demo), (meilleur, len(demo))


def test_h01_aucun_montant_reel_publie():
    import verifier_depot
    if not verifier_depot._montants_reels():
        pytest.skip("dossier privé absent : rien à chercher")
    alertes = verifier_depot.verifier()["alertes"]
    assert not [a for a in alertes if "montant" in a["motif"]], alertes


# ── H-12 : intangibilité garantie par la base, prouvée par l'instantané ─────

@pytest.mark.parametrize("sql", [
    "UPDATE ligne SET compte_num='614100' WHERE id=(SELECT l.id FROM ligne l "
    "JOIN ecriture e ON e.id=l.ecriture_id WHERE e.exercice_annee=2024 "
    "LIMIT 1)",
    "UPDATE ecriture SET libelle='falsifié' WHERE exercice_annee=2024",
    "DELETE FROM ecriture WHERE exercice_annee=2024",
    "UPDATE exercice SET statut='ouvert' WHERE annee=2024",
    "UPDATE suivi_39c SET stock_cloture=stock_cloture+50000 "
    "WHERE exercice_annee=2024",
    "UPDATE cloture_fiscale SET revenu_imposable=0 WHERE exercice_annee=2024",
    "INSERT INTO ecriture (journal_code, ecriture_num, ecriture_date, "
    "exercice_annee, piece_ref, libelle) VALUES "
    "('OD', 999, '2024-12-31', 2024, 'X', 'ajout')",
    "DELETE FROM instantane_cloture",
])
def test_h12_update_exercice_clos_refuse_par_la_base(tmp_path, sql):
    conn, _db, _d, _ids = _deux_biens(tmp_path)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql)


def test_h12_falsification_hors_logiciel_detectee(tmp_path):
    """Un attaquant qui supprime d'abord les déclencheurs n'échappe pas à
    l'instantané : le contrôle d'intégrité BLOQUE."""
    import intangibilite
    conn, _db, _d, _ids = _deux_biens(tmp_path)
    assert all(v["verdict"] == "ok" for v in intangibilite.verifier(conn))
    for nom in intangibilite.DECLENCHEURS:
        conn.execute(f"DROP TRIGGER IF EXISTS {nom}")
    conn.execute("UPDATE ligne SET debit=debit+400 WHERE debit>0 AND id=("
                 "SELECT l.id FROM ligne l JOIN ecriture e ON "
                 "e.id=l.ecriture_id WHERE e.exercice_annee=2023 AND "
                 "l.compte_num LIKE '6%' LIMIT 1)")
    conn.execute("UPDATE ligne SET credit=credit+400 WHERE credit>0 AND id=("
                 "SELECT l.id FROM ligne l JOIN ecriture e ON "
                 "e.id=l.ecriture_id WHERE e.exercice_annee=2023 AND "
                 "l.compte_num='108000' AND l.credit>0 LIMIT 1)")
    conn.commit()
    codes = [a.code for a in controles.controler(conn, 2025)
             if a.niveau == controles.BLOQUANT]
    assert "INTEGRITE_EXERCICE_CLOS" in codes
    # Réécrire l'instantané casse la chaîne.
    conn.execute("UPDATE instantane_cloture SET fec_sha256='0' "
                 "WHERE exercice_annee=2024")
    motifs = " ".join(v["motif"] for v in intangibilite.verifier(conn))
    assert "chaîne" in motifs


def test_h12_reedition_lit_l_instantane(tmp_path):
    """Classe A : un composant antidaté saisi plus tard ne réécrit pas la
    liasse close ; l'écart au recalcul est DIT, pas appliqué."""
    conn, _db, _d, _ids = _deux_biens(tmp_path)
    avant = liasse.generer(conn, 2024)["f2033c"]["totaux"]
    conn.execute(
        "INSERT INTO composant(bien_id,libelle,valeur_brute,duree_annees,"
        "date_mise_service,compte_immo,compte_amort,amortissable) VALUES "
        "(2,'Mobilier antidaté',4000,10,'2024-03-01','218400','281840',1)")
    operations.saisir_acquisition(conn, compte_immo="218400", montant=4000,
                                  date_operation="2025-01-15",
                                  libelle="Mobilier antidaté", exercice=2025)
    conn.commit()
    L = liasse.generer(conn, 2024)
    assert L["f2033c"]["totaux"] == avant
    assert L["instantane"]["origine"] == "cloture"
    assert L["ecarts_recalcul"]                     # l'écart est visible


def test_h12_exercice_clos_sans_archive_signale(tmp_path):
    import perennite
    conn, db, _d, _ids = _deux_biens(tmp_path)
    statuts = {(e["exercice"], e["statut"])
               for e in perennite.verifier_archives(db)}
    assert (2023, "manquante") in statuts and (2024, "manquante") in statuts
    perennite.regenerer_archive(conn, 2024, db)
    statuts = {(e["exercice"], e["statut"])
               for e in perennite.verifier_archives(db)}
    assert (2024, "ok") in statuts and (2024, "manquante") not in statuts


def test_h12_manifeste_chaine(tmp_path):
    import perennite
    conn, db, _d, _ids = _deux_biens(tmp_path)
    a = perennite.archiver_fec(conn, 2023, db)
    b = perennite.archiver_fec(conn, 2024, db)
    # Archive et empreinte réécrites ENSEMBLE : la chaîne et l'instantané
    # le voient.
    with open(b["chemin"], "a", encoding="utf-8") as f:
        f.write("OD\tx\n")
    import hashlib
    nouvelle = hashlib.sha256(open(b["chemin"], "rb").read()).hexdigest()
    m = a["chemin"].rsplit("/", 1)[0] + "/manifeste.csv"
    texte = open(m, encoding="utf-8").read().replace(b["sha256"], nouvelle)
    open(m, "w", encoding="utf-8").write(texte)
    statuts = {e["fichier"]: e["statut"] for e in perennite.verifier_archives(db)}
    assert statuts[b["chemin"].rsplit("/", 1)[1]] in ("chaine_rompue",
                                                       "contredit_instantane")


def test_h12_sauvegarde_falsifiee_refusee(tmp_path):
    import perennite
    conn, db, _d, _ids = _deux_biens(tmp_path)
    conn.close()
    sv = perennite.sauvegarder(db, "test")
    k = sqlite3.connect(sv)
    k.execute("UPDATE bien SET libelle='retouché'")
    k.commit()
    k.close()
    with pytest.raises(ValueError, match="modifiée depuis sa création"):
        perennite.restaurer(db, sv)


def test_c03_horodatage_de_saisie_immuable(tmp_path):
    conn, _db, _d = _base(tmp_path, 2026)
    b = _bien(conn, "Studio fictif", "2026-01-01", 100000)
    r = operations.saisir(conn, type="loyer", montant=800,
                          date_operation="2026-01-05", periode="2026-01",
                          bien_id=b)
    saisie = conn.execute("SELECT e.saisie_le FROM ecriture e JOIN operation o "
                          "ON o.ecriture_id=e.id WHERE o.id=?",
                          (r["operation_id"],)).fetchone()[0]
    assert saisie and saisie[:4] >= "2026"
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE ecriture SET saisie_le='2020-01-01'")


# ── H-14 / H-25 / H-19 : garde-fous qui vérifient vraiment ──────────────────

def test_h14_liasse_non_conforme_si_bloquant(tmp_path):
    conn, _db, _d, _ids = _deux_biens(tmp_path)
    operations.saisir(conn, type="attente_encaissement", montant=800,
                      date_operation="2025-03-05", periode="2025-03")
    L = liasse.generer(conn, 2025)
    assert all(c["ok"] for c in L["controles"])
    assert any(a["niveau"] == "BLOQUANT" for a in L["anomalies"])
    assert L["conforme"] is False


def test_h14_fec_valide_a_l_export(tmp_path, monkeypatch):
    import export_fec
    import valider_fec
    conn, _db, _d, _ids = _deux_biens(tmp_path)
    monkeypatch.setattr(valider_fec, "valider", lambda c, comme_dict=False: {
        "conforme": False, "erreurs": ["erreur injectée"]})
    sortie = tmp_path / "x.txt"
    with pytest.raises(ValueError, match="erreur injectée"):
        export_fec.exporter(conn, 2024, str(sortie))
    assert not sortie.exists()


def test_h14_an_egaux_a_la_cloture(tmp_path):
    import intangibilite
    conn, _db, _d, _ids = _deux_biens(tmp_path)
    assert "AN_EGAUX_CLOTURE" not in [a.code for a in
                                      controles.controler(conn, 2025)]
    for nom in intangibilite.DECLENCHEURS:
        conn.execute(f"DROP TRIGGER IF EXISTS {nom}")
    conn.execute("UPDATE ligne SET debit=debit+100 WHERE id=(SELECT l.id "
                 "FROM ligne l JOIN ecriture e ON e.id=l.ecriture_id WHERE "
                 "e.exercice_annee=2025 AND e.journal_code='AN' AND "
                 "l.compte_num='213150')")
    conn.execute("UPDATE ligne SET credit=credit+100 WHERE id=(SELECT l.id "
                 "FROM ligne l JOIN ecriture e ON e.id=l.ecriture_id WHERE "
                 "e.exercice_annee=2025 AND e.journal_code='AN' AND "
                 "l.credit>0 LIMIT 1)")
    conn.commit()
    assert "AN_EGAUX_CLOTURE" in [a.code for a in
                                  controles.controler(conn, 2025)]


def _impossibles(anos):
    return [a for a in anos if a.code == "CONTROLE_IMPOSSIBLE"
            and a.niveau == controles.BLOQUANT]


def test_h14_calcul_en_echec_pour_un_composant_est_nomme(tmp_path,
                                                          monkeypatch):
    """Un plan inexploitable pour UN composant n'efface plus ce composant
    du rapport : il devient un bloquant qui le nomme, et les autres
    composants gardent leur verdict."""
    import amortissement
    conn, _db, _d, _ids = _deux_biens(tmp_path)
    vrai_etat = amortissement.etat

    def etat(vb, *a, **k):
        if float(vb) == 10000:                    # « Mobilier 2 » seul
            raise ValueError("plan injecté illisible")
        return vrai_etat(vb, *a, **k)
    monkeypatch.setattr(amortissement, "etat", etat)
    msgs = [a.message for a in _impossibles(controles.controler(conn, 2025))]
    # Contrôle par composant : l'objet en échec est nommé, pas les autres.
    assert any("c_duree_allongee" in m and "Mobilier 2" in m for m in msgs)
    assert not any("Bati 1" in m for m in msgs)
    # Contrôle qui calcule d'abord toutes les dotations : il échoue en
    # entier, mais il le dit.
    assert any("c_amortissement_vs_plan_cumul" in m for m in msgs), msgs


@pytest.mark.parametrize("table", ["cloture_fiscale", "suivi_39c"])
def test_h14_table_illisible_ne_vaut_pas_rien_a_signaler(tmp_path, table):
    conn, _db, _d, _ids = _deux_biens(tmp_path)
    assert not _impossibles(controles.controler(conn, 2025))
    conn.execute("PRAGMA legacy_alter_table=ON")
    conn.execute(f"ALTER TABLE {table} RENAME TO {table}_absente")
    conn.commit()
    assert _impossibles(controles.controler(conn, 2025))


def test_h14_balance_illisible_ne_vaut_pas_rien_a_reprendre(tmp_path,
                                                           monkeypatch):
    conn, _db, _d, _ids = _deux_biens(tmp_path)
    conn.execute("DELETE FROM ligne WHERE ecriture_id IN (SELECT id FROM "
                 "ecriture WHERE exercice_annee=2025 AND journal_code='AN')")
    conn.execute("DELETE FROM ecriture WHERE exercice_annee=2025 "
                 "AND journal_code='AN'")
    conn.commit()
    assert "AN_ABSENTS" in [a.code for a in controles.controler(conn, 2025)]

    def illisible(*_a, **_k):
        raise sqlite3.OperationalError("balance injectée illisible")
    monkeypatch.setattr(reprise, "lire_balance_interne", illisible)
    msgs = [a.message for a in _impossibles(controles.controler(conn, 2025))]
    assert any("c_an_absents" in m for m in msgs), msgs


def test_h14_cumul_illisible_n_est_pas_un_historique_absent(tmp_path):
    """`None` veut dire « la base ne contient pas l'historique ». Une
    lecture en échec ne se confond plus avec ce cas."""
    import amortissement
    conn, _db, _d, _ids = _deux_biens(tmp_path)
    assert amortissement.cumul_ouverture(conn, "281315", 2025) is not None
    conn.execute("PRAGMA legacy_alter_table=ON")
    conn.execute("ALTER TABLE ligne RENAME TO ligne_absente")
    for f in (amortissement.cumul_ouverture,
              amortissement._cumul_comptabilise):
        with pytest.raises(sqlite3.OperationalError):
            f(conn, "281315", 2025)


EPROUVES_PAR_AUDIT_CYCLE = {
    "c_equilibre_ecritures", "c_numerotation_fec", "c_doublons",
    "c_autres_a_requalifier", "c_depense_immobilisable",
    "c_completude_loyers", "c_sens_comptable", "c_dates_hors_exercice",
    "c_compte_attente", "c_postes_habituels_absents", "c_plausibilite_n1",
    "c_annuel_multiple", "c_interets_mal_classes", "c_charges_attendues"}


def test_h14_audit_cycle_annonce_sa_portee_et_la_tient():
    """`audit_cycle` dit quels contrôles il éprouve, et retirer n'importe
    lequel d'entre eux fait échouer l'audit. Il restait « CONFORME » quand
    on en retirait 27 sur 38, sans le dire. La liste éprouvée ne peut
    que s'allonger."""
    import audit_cycle
    r = audit_cycle.executer()
    assert r.succes, r.texte()
    eprouves = set(r.portee["eprouves"])
    assert EPROUVES_PAR_AUDIT_CYCLE <= eprouves
    assert eprouves | set(r.portee["non_eprouves"]) == {
        c.__name__ for c in controles.CONTROLES}
    assert "Portée : " in r.texte()
    originaux = list(controles.CONTROLES)
    try:
        for nom in sorted(eprouves):
            controles.CONTROLES[:] = [c for c in originaux
                                      if c.__name__ != nom]
            assert not audit_cycle.executer().succes, (
                f"retirer {nom} laisse l'audit vert")
    finally:
        controles.CONTROLES[:] = originaux


def test_h14_controles_sans_except_local_muet():
    """Garde de source : aucun `except` de `controles` ne rend une liste
    vide ni ne saute un objet sans le dire."""
    import inspect
    src = inspect.getsource(controles)
    muets = re.findall(r"except[^\n]*:\n\s+(?:return \[\]|continue)\n", src)
    assert not muets, muets


def test_h25_bilan_2033a_passif_se_somme_et_concorde_aux_comptes(tmp_path,
                                                                  monkeypatch):
    conn, _db, _d, _ids = _deux_biens(tmp_path)
    a = liasse.bilan_2033a(conn, 2025)
    assert a["equilibre"]
    assert a["capital_individuel_120"] + a["resultat_exercice_136"] == \
        pytest.approx(a["total_capitaux_142"])
    assert a["passif_selon_les_comptes"] == pytest.approx(a["total_actif_net"])
    # Une classe 2 mal typée n'est plus absorbée par la case 120.
    conn.execute("UPDATE compte SET type='passif' WHERE numero='218400'")
    assert not liasse.bilan_2033a(conn, 2025)["equilibre"]


def test_h19_2033a_case_112_total_amortissements(tmp_path):
    conn, _db, _d, _ids = _deux_biens(tmp_path)
    a = liasse.bilan_2033a(conn, 2024)
    assert a["total_amortissements_112"] == a["amortissements_030"] == 12000.0
    assert "total_actif_net_112" not in a


# ── H-15 : FEC conforme au texte ────────────────────────────────────────────

def test_h15_nom_reglementaire(tmp_path):
    import export_fec
    conn, _db, _d, _ids = _deux_biens(tmp_path)
    assert export_fec.nom_reglementaire(conn, 2024) == "000000000FEC20241231.txt"
    conn.execute("UPDATE exploitant SET siren='PAS-UN-SIREN'")
    with pytest.raises(ValueError):
        export_fec.nom_reglementaire(conn, 2024)


def test_h15_montant_nul_numerique_et_pas_d_ecriture_nulle(tmp_path):
    import ecritures
    import export_fec
    assert export_fec.serialiser_montant(0) == "0,00"
    conn, _db, _d = _base(tmp_path, 2026)
    with pytest.raises(ValueError, match="sans montant"):
        ecritures.inserer(conn, journal="OD", date="2026-01-01", annee=2026,
                          libelle="vide", piece_ref="X",
                          lignes=[("108000", 0, 0), ("120000", 0, 0)])


def test_h15_telechargement_sous_le_nom_reglementaire(tmp_path, monkeypatch):
    conn, db, d, _ids = _deux_biens(tmp_path)
    conn.close()
    _app, c = _client(monkeypatch, db, d)
    r = c.get("/fec/exporter?annee=2024")
    assert r.status_code == 200
    assert "000000000FEC20241231.txt" in r.headers["Content-Disposition"]


# ── H-23 : base migrée = base neuve ; historique des déficits reconstitué ──

def test_h23_schema_migre_egal_base_neuve(tmp_path):
    import migrations
    neuve = init_db.init(str(tmp_path / "neuve.db"), "blanc", annee_cible=2025)
    ancienne = sqlite3.connect(str(tmp_path / "ancienne.db"))
    racine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ancienne.executescript(open(os.path.join(racine, "schema.sql"),
                                encoding="utf-8").read())
    ancienne.executescript(open(os.path.join(racine, "seed_referentiel.sql"),
                                encoding="utf-8").read())
    ancienne.execute("CREATE TABLE IF NOT EXISTS meta (cle TEXT PRIMARY KEY, "
                     "valeur TEXT NOT NULL)")
    ancienne.execute("INSERT INTO meta VALUES ('version_schema', '6')")
    ancienne.commit()
    ancienne.close()
    migrations.migrer(str(tmp_path / "ancienne.db"))

    def schema(conn):
        return {(r[0], r[1]) for r in conn.execute(
            "SELECT type, name FROM sqlite_master WHERE name NOT LIKE "
            "'sqlite_%' AND type IN ('table', 'trigger')")}
    migree = sqlite3.connect(str(tmp_path / "ancienne.db"))
    assert schema(migree) == schema(neuve)
    for (table,) in neuve.execute("SELECT name FROM sqlite_master WHERE "
                                  "type='table' AND name NOT LIKE 'sqlite_%'"):
        cols = lambda c: [r[1] for r in c.execute(  # noqa: E731
            f"PRAGMA table_info({table})")]
        assert sorted(cols(migree)) == sorted(cols(neuve)), table


def test_h23_exercice_clos_remis_tel_qu_archive(tmp_path, monkeypatch):
    """Un exercice clôturé sous 8.41 a été archivé dans l'ordre des numéros
    d'écriture ; le moteur actuel trie par date. Le FEC remis pour cet
    exercice est l'archive de clôture, pas un réexport réordonné."""
    import export_fec
    import perennite
    conn, db, d, _ids = _deux_biens(tmp_path)
    sql_841 = export_fec._SQL_FEC.replace(
        "ORDER BY e.ecriture_date, e.ecriture_num, l.id",
        "ORDER BY e.ecriture_num, l.id")
    assert sql_841 != export_fec._SQL_FEC
    with monkeypatch.context() as m:
        m.setattr(export_fec, "_SQL_FEC", sql_841)
        arch = perennite.archiver_fec(conn, 2024, db)["chemin"]
    # Archive antérieure à l'instantané, comme pour une base migrée.
    os.utime(arch, (1_700_000_000, 1_700_000_000))
    with open(arch, "rb") as f:
        archive = f.read()
    reexport = str(tmp_path / "reexport.txt")
    export_fec.exporter(conn, 2024, reexport)
    with open(reexport, "rb") as f:
        assert f.read() != archive          # le scénario a un sens
    contenu, source = perennite.fec_a_remettre(conn, 2024, db)
    assert (source, contenu) == ("archive", archive)
    # Exercice ouvert : toujours un export.
    assert perennite.fec_a_remettre(conn, 2025, db)[1] == "export"
    # Archive altérée : plus servie, l'exercice est réexporté.
    with open(arch, "ab") as f:
        f.write(b"x")
    assert perennite.fec_a_remettre(conn, 2024, db)[1] == "export"


def test_h23_route_et_cli_remettent_l_archive(tmp_path, monkeypatch):
    import export_fec
    import perennite
    conn, db, d, _ids = _deux_biens(tmp_path)
    arch = perennite.archiver_fec(conn, 2024, db)["chemin"]
    appel = []
    vrai = perennite.fec_a_remettre

    def espion(c, annee, chemin_db):
        r = vrai(c, annee, chemin_db)
        appel.append((annee, r[1]))
        return r
    monkeypatch.setattr(perennite, "fec_a_remettre", espion)
    _app, client = _client(monkeypatch, db, d)
    r = client.get("/fec/exporter?annee=2024")
    assert r.status_code == 200 and appel == [(2024, "archive")]
    with open(arch, "rb") as f:
        assert r.data == f.read()
    assert export_fec.nom_reglementaire(conn, 2024) in r.headers[
        "Content-Disposition"]
    import argparse
    import cli
    monkeypatch.setattr(cli, "DB", db)
    sortie = tmp_path / "cli.txt"
    cli.cmd_exporter(argparse.Namespace(annee=2024, out=str(sortie)))
    assert appel[-1] == (2024, "archive")
    with open(arch, "rb") as f:
        assert sortie.read_bytes() == f.read()


def test_h23_historique_des_deficits_reconstitue(tmp_path):
    import json
    conn, _db, _d = _base(tmp_path, 2023)
    b = _bien(conn, "Studio fictif", "2023-01-01", 50000)
    for an, (loyer, charge) in {2023: (100, 2000), 2024: (3000, 100),
                                2025: (100, 1500)}.items():
        if an > 2023:
            reprise.ouvrir_exercice(conn, an)
        operations.saisir(conn, type="loyer", montant=loyer,
                          date_operation=f"{an}-03-05", periode=f"{an}-03",
                          bien_id=b, exercice=an)
        operations.saisir(conn, type="maintenance", montant=charge,
                          date_operation=f"{an}-04-05", periode=f"{an}-04",
                          bien_id=b, exercice=an)
        fiscal.cloturer(conn, an)
    attendu = {r[0]: json.loads(r[1]) for r in conn.execute(
        "SELECT exercice_annee, details_json FROM suivi_deficits")}
    conn.execute("DELETE FROM suivi_deficits")         # base d'avant 8.50
    assert sorted(fiscal.reconstituer_suivi_deficits(conn)) == [2023, 2024,
                                                                2025]
    for an, details in attendu.items():
        recon = json.loads(conn.execute(
            "SELECT details_json FROM suivi_deficits WHERE exercice_annee=?",
            (an,)).fetchone()[0])
        assert [(d["annee_origine"], d["solde"], d["impute"]) for d in recon] \
            == [(d["annee_origine"], d["solde"], d["impute"]) for d in details]


# ── H-20 : en-têtes de sécurité, confirmation des gestes lourds ─────────────

def test_h20_entetes_securite_sur_toutes_les_reponses(tmp_path, monkeypatch):
    conn, db, d = _base(tmp_path, 2026)
    conn.close()
    _app, c = _client(monkeypatch, db, d)
    for url in ("/", "/saisie?annee=2026", "/cloture?annee=2026",
                "/introuvable", "/static/inexistant.css"):
        r = c.get(url)
        assert "frame-ancestors 'none'" in r.headers.get(
            "Content-Security-Policy", ""), url
        assert r.headers.get("X-Frame-Options") == "DENY", url
        assert r.headers.get("X-Content-Type-Options") == "nosniff", url
    r = c.post("/saisir", data={})
    assert r.headers.get("X-Frame-Options") == "DENY"


def test_h20_confirmation_cloture_cession_restauration():
    import pages
    for action in ('action="/cloturer"', "/ceder\"",
                   'action="/sauvegardes/restaurer"'):
        i = pages.__dict__["PAGE_CLOTURE" if "cloturer" in action else
                           "PAGE_IMMO" if "ceder" in action else
                           "PAGE_SAUVEGARDES_SECTION"].find(action)
        assert i >= 0, action
        gabarit = pages.__dict__["PAGE_CLOTURE" if "cloturer" in action else
                                 "PAGE_IMMO" if "ceder" in action else
                                 "PAGE_SAUVEGARDES_SECTION"]
        fin = gabarit.find("</form>", i)
        assert "data-confirmer" in gabarit[i:fin], action


# ── H-17 : les lectures ne prennent pas le verrou d'écriture ────────────────

def test_h17_lecture_sans_verrou(tmp_path, monkeypatch):
    conn, db, d, _ids = _deux_biens(tmp_path)
    conn.close()
    _app, c = _client(monkeypatch, db, d)
    c.get("/immobilisations")                     # migration éventuelle faite
    ecrivain = sqlite3.connect(db, timeout=0.1)
    ecrivain.execute("BEGIN IMMEDIATE")           # un autre processus écrit
    try:
        for url in ("/immobilisations?annee=2025", "/reglementation",
                    "/cloture?annee=2025", "/liasse?annee=2024",
                    "/saisie?annee=2025"):
            assert c.get(url).status_code == 200, url
    finally:
        ecrivain.rollback()
        ecrivain.close()


def test_h17_une_page_de_lecture_ne_peut_pas_ecrire(tmp_path, monkeypatch):
    conn, db, d = _base(tmp_path, 2026)
    conn.close()
    app_mod, _c = _client(monkeypatch, db, d)
    with app_mod.app.test_request_context("/saisie", method="GET"):
        k = app_mod._conn()
        with pytest.raises(sqlite3.OperationalError):
            k.execute("INSERT INTO meta (cle, valeur) VALUES ('x', 'y')")


# ── H-16 : un FEC rejoué se clôture par l'interface ─────────────────────────

def test_h16_cloture_apres_rejeu(tmp_path, monkeypatch):
    import rejeu_fec
    racine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    conn, db, d = _base(tmp_path, 2025)
    conn.execute("DELETE FROM exploitant")
    conn.executescript(open(os.path.join(racine, "seed_demo.sql"),
                            encoding="utf-8").read().split(
        "-- --- Reports fiscaux")[0])
    rejeu_fec.rejouer(conn, os.path.join(racine, "demo", "FEC_DEMO_2025.txt"),
                      2025)
    conn.commit()
    conn.close()
    _app, c = _client(monkeypatch, db, d)
    page = c.get("/cloture?annee=2025").get_data(as_text=True)
    assert 'name="dotation_existante"' in page
    r = c.post("/cloturer", data={"annee": "2025", "forcer": "1"})
    assert "déjà générée" in _message(r)
    r = c.post("/cloturer", data={"annee": "2025", "forcer": "1",
                                  "dotation_existante": "1"})
    assert _message(r).startswith(("OK", "WARN")), _message(r)
    k = sqlite3.connect(db)
    assert k.execute("SELECT statut FROM exercice WHERE annee=2025"
                     ).fetchone()[0] == "clos"
    assert k.execute("SELECT COUNT(*) FROM ecriture WHERE exercice_annee=2025 "
                     "AND piece_ref='DAA'").fetchone()[0] == 1
    k.close()


# ── H-24 : balance et grand livre en lecture ────────────────────────────────

def test_h24_balance_egale_soldes(tmp_path, monkeypatch):
    import etats
    import reprise as _rep
    conn, db, d, _ids = _deux_biens(tmp_path)
    b = etats.balance(conn, 2024)
    assert b["equilibree"]
    soldes = _rep.lire_balance_interne(conn, 2024)
    for ligne in b["lignes"]:
        assert round(ligne["solde_debiteur"] - ligne["solde_crediteur"], 2) \
            == pytest.approx(soldes[ligne["compte"]])
    gl = etats.grand_livre(conn, 2024, "708810")
    assert gl["solde"] == pytest.approx(soldes["708810"])
    conn.close()
    _app, c = _client(monkeypatch, db, d)
    assert "708810" in c.get("/etats?annee=2024").get_data(as_text=True)
    assert c.get("/etats/grand-livre?annee=2024&compte=708810"
                 ).status_code == 200


# ── H-26 : la suite protège ce qu'elle prétend protéger ─────────────────────

def test_h26_sauts_de_calage_par_test():
    """Seuls les modules dont le CORPS est privé sont sautés en bloc ; les
    autres le sont test par test, et chaque test nommé existe."""
    import ast
    racine = os.path.dirname(os.path.abspath(__file__))
    for module, tests in conftest.CALAGE_SUR_DOSSIER_REEL.items():
        src = open(os.path.join(racine, module + ".py"), encoding="utf-8").read()
        noms = {n.name for n in ast.walk(ast.parse(src))
                if isinstance(n, ast.FunctionDef)}
        if tests is None:
            assert "reference" in src and "exec(" in src, module
            continue
        assert tests <= noms, (module, tests - noms)
        assert len(noms - tests) > 0, module      # il reste du comportement


def test_h26_ventilation_39c_tient_compte_des_charges_du_bien(tmp_path):
    """Le mutant survivant `fiscal#216` répartissait le report 39 C entre deux
    biens en 0 / 1 200 € au lieu de 700 / 500 €, le total restant juste. La
    suite ne vérifiait que des sommes : ici, la ventilation par bien."""
    conn, _db, _d = _base(tmp_path, 2025)
    b1 = _bien(conn, "Logement fictif 1", "2025-01-01", 60000)
    b2 = _bien(conn, "Logement fictif 2", "2025-01-01", 60000)
    _composant(conn, b1, "Mobilier 1", 7000, 5, "2025-01-01", "218400",
               "281840", 2025)
    _composant(conn, b2, "Mobilier 2", 5000, 5, "2025-01-01", "218400",
               "281840", 2025)
    for b in (b1, b2):
        operations.saisir(conn, type="loyer", montant=500,
                          date_operation="2025-03-05", periode="2025-03",
                          bien_id=b)
    r = fiscal.cloturer(conn, 2025)
    report = r["suivi_39c"]["report_annee"]
    assert report > 0
    par_bien = dict(conn.execute(
        "SELECT bien_id, report_bien FROM suivi_39c_bien "
        "WHERE exercice_annee=2025"))
    assert round(par_bien[b1] + par_bien[b2], 2) == pytest.approx(report)
    # Chaque bien porte une part : aucune répartition « tout sur l'un ».
    assert par_bien[b1] > 0 and par_bien[b2] > 0
    # Les dotations sont 1 400 et 1 000 € pour des plafonds identiques : le
    # bien le plus doté porte la plus grande part du report.
    assert par_bien[b1] > par_bien[b2]


# ── H-34 / H-35 / H-28 / H-29 / H-30 : mineurs ──────────────────────────────

def test_h34_seuil_micro_bic_2026(tmp_path):
    import parametres
    conn, _db, _d = _base(tmp_path, 2026)
    assert parametres.valeur(conn, "seuil_micro_bic_meuble", 2025) == 77700.0
    assert parametres.valeur(conn, "seuil_micro_bic_meuble", 2026) == 83600.0


def test_h35_loyer_manquant_borne_a_la_detention_et_par_bien(tmp_path):
    conn, _db, _d = _base(tmp_path, 2025)
    b1 = _bien(conn, "Logement fictif 1", "2025-05-10", 50000)
    b2 = _bien(conn, "Logement fictif 2", "2025-01-01", 50000)
    for m in range(5, 13):                       # b1 acquis en mai : complet
        operations.saisir(conn, type="loyer", montant=500,
                          date_operation=f"2025-{m:02d}-05",
                          periode=f"2025-{m:02d}", bien_id=b1)
    for m in range(1, 12):                       # b2 : décembre manque
        operations.saisir(conn, type="loyer", montant=500,
                          date_operation=f"2025-{m:02d}-05",
                          periode=f"2025-{m:02d}", bien_id=b2)
    messages = [a.message for a in controles.controler(conn, 2025)
                if a.code == "LOYER_MANQUANT"]
    assert len(messages) == 1 and "Logement fictif 2" in messages[0]
    assert "2025-12" in messages[0] and "2025-01" not in messages[0]


def test_h35_periode_annuelle_et_operation_annulee(tmp_path):
    conn, _db, _d = _base(tmp_path, 2025)
    b = _bien(conn, "Studio fictif", "2025-01-01", 50000)
    operations.saisir(conn, type="taxe_fonciere", montant=800,
                      date_operation="2025-10-15", periode="2025", bien_id=b)
    r = operations.saisir(conn, type="loyer", montant=500,
                          date_operation="2025-03-05", periode="2025-02",
                          bien_id=b)
    operations.annuler(conn, r["operation_id"])
    assert "PERIODE_INCOHERENTE" not in [a.code for a in
                                         controles.controler(conn, 2025)]


def test_h35_loyer_atypique_par_bien_et_par_mois(tmp_path):
    conn, _db, _d = _base(tmp_path, 2025)
    b1 = _bien(conn, "Logement fictif 1", "2025-01-01", 100000)
    b2 = _bien(conn, "Logement fictif 2", "2025-01-01", 60000)
    for m in range(1, 13):
        operations.saisir(conn, type="loyer", montant=900,
                          date_operation=f"2025-{m:02d}-05",
                          periode=f"2025-{m:02d}", bien_id=b1)
        if m == 3:                         # loyer de mars réglé en deux fois
            montants = (250, 250)
        elif m == 7:                       # vraie erreur de saisie
            montants = (50,)
        else:
            montants = (500,)
        for x in montants:
            operations.saisir(conn, type="loyer", montant=x,
                              date_operation=f"2025-{m:02d}-05",
                              periode=f"2025-{m:02d}", bien_id=b2)
    msgs = [a.message for a in controles.controler(conn, 2025)
            if a.code == "LOYER_ATYPIQUE"]
    assert len(msgs) == 1, msgs
    assert "2025-07" in msgs[0] and "Logement fictif 2" in msgs[0]


def test_h35_libelle_2033b_plus_value(tmp_path):
    import inspect
    src = inspect.getsource(liasse)
    assert "Produit de cession (régime des particuliers)" not in src
    assert "Plus-value nette de cession neutralisée" in src


def test_h29_plan_d_un_petit_montant_au_31_decembre():
    import amortissement
    p = amortissement.plan(60, 50, "2024-12-31")
    assert p and round(sum(d for _a, d in p), 2) == 60.0


def test_h30_repartition_sans_part_negative():
    import amortissement
    lignes = [{} for _ in range(4)]
    amortissement._repartir(lignes, "x", 0.02, [1, 1, 1, 1])
    assert all(t["x"] >= 0 for t in lignes)
    assert round(sum(t["x"] for t in lignes), 2) == 0.02


def test_h28_cession_meme_convention_que_le_plan():
    """Annuité arrondie au centime PUIS proratisée, en décimal : une vente au
    31 décembre d'une année pleine dote exactement l'annuité du plan."""
    import datetime

    import amortissement
    import cession
    for vb, duree in ((1000.0, 3), (7777.77, 7), (12345.67, 9)):
        dot, _cum = cession._dotation_prorata(
            vb, duree, "2020-01-01", 2022, datetime.date(2022, 12, 31))
        assert dot == amortissement.etat(vb, duree, "2020-01-01", 2022)[0]


def test_h36_lecteur_fec_encodages_et_chiffres(tmp_path):
    import fec_io
    assert fec_io.analyser_montant("١٢٣,٤٥")[0] is None    # chiffres arabes
    assert fec_io.analyser_montant("１２")[0] is None        # pleine largeur
    assert fec_io.analyser_montant("123,45")[0] == 123.45
    p = tmp_path / "u16.txt"
    p.write_bytes("JournalCode\tÉcriture\r\n".encode("utf-16"))
    assert fec_io.lire_texte(str(p)).startswith("JournalCode")
    abime = tmp_path / "abime.txt"
    abime.write_bytes(b"Loyer r\xc3\xa9gl\xc3\xa9\nautre ligne \xe9\n")
    with pytest.raises(ValueError, match="ligne 2"):
        fec_io.lire_texte(str(abime))


def test_h33_regle_retroactive_sur_exercice_clos_refusee(tmp_path):
    import parametres
    conn, _db, _d, _ids = _deux_biens(tmp_path)
    with pytest.raises(ValueError, match="exercice déjà clos"):
        parametres.definir(conn, "seuil_immobilisation", 300.0, "2024-06-01")
    parametres.definir(conn, "seuil_immobilisation", 300.0, "2025-06-01")


@pytest.mark.parametrize("sql", [
    "INSERT INTO deficit_lmnp (annee_origine, montant_initial, solde, "
    "annee_expiration) VALUES (2025, -100, 0, 2035)",
    "INSERT INTO deficit_lmnp (annee_origine, montant_initial, solde, "
    "annee_expiration) VALUES (2025, 100, 200, 2035)",
    "INSERT INTO suivi_39c (exercice_annee, stock_cloture) VALUES (2026, -5)",
    "INSERT INTO ecriture (journal_code, ecriture_num, ecriture_date, "
    "exercice_annee, piece_ref, libelle) VALUES ('OD', 77, '2025-01-01', "
    "2025, NULL, 'x')",
])
def test_h38_contraintes_de_domaine(tmp_path, sql):
    conn, _db, _d, _ids = _deux_biens(tmp_path)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql)


# ── H-39 / H-40 : un succès n'est pas annoncé comme un échec, et l'inverse ──

def test_h39_saisie_enregistree_jamais_annoncee_refusee(tmp_path, monkeypatch):
    conn, db, d = _base(tmp_path, 2026)
    _bien(conn, "Studio fictif", "2026-01-01", 100000)
    conn.close()
    app_mod, c = _client(monkeypatch, db, d)

    vrai = app_mod.gabarits_mod.tous

    def panne(*a, **k):
        k2 = sqlite3.connect(db)
        deja = k2.execute("SELECT COUNT(*) FROM operation").fetchone()[0]
        k2.close()
        if deja:                                  # seulement APRÈS le commit
            raise RuntimeError("panne injectée après le commit")
        return vrai(*a, **k)
    monkeypatch.setattr(app_mod.gabarits_mod, "tous", panne)
    r = c.post("/saisir", data={"annee": "2026", "type": "loyer",
                                "montant": "800", "date_operation": "2026-01-05",
                                "periode": "2026-01", "bien_id": "1"})
    assert _message(r).startswith("OK"), _message(r)
    k = sqlite3.connect(db)
    assert k.execute("SELECT COUNT(*) FROM operation").fetchone()[0] == 1
    k.close()


def test_h40_depot_avec_instantane_incomplet_le_dit(tmp_path, monkeypatch):
    import depots
    conn, db, d, _ids = _deux_biens(tmp_path)
    conn.close()
    app_mod, c = _client(monkeypatch, db, d)

    def panne(*_a, **_k):
        raise RuntimeError("lecture injectée en échec")
    monkeypatch.setattr(liasse, "immobilisations_2033c", panne)
    r = c.post("/depots/enregistrer?annee=2024", data={
        "annee": "2024", "type": "liasse_2031", "nature": "initiale",
        "date_depot": "2025-05-10"})
    assert _message(r).startswith("WARN") and "2033-C" in _message(r)
    assert depots.reserve_instantane({"_formulaires_manquants": ["2033-C"]})


def test_h41_restes_d_un_arret_brutal(tmp_path):
    import perennite
    conn, db, _d, _ids = _deux_biens(tmp_path)
    conn.close()
    dossier = perennite.dossier_sauvegardes(db)
    os.makedirs(dossier, exist_ok=True)
    vide = os.path.join(dossier, "compta-20260101-000000-manuel.db")
    open(vide, "w").close()
    reste = db + ".abcd.restauration-en-cours"
    open(reste, "w").close()
    effaces = perennite.nettoyer_restes(db)
    assert not os.path.exists(vide) and not os.path.exists(reste)
    assert len(effaces) == 2


# ── H-49 / C-14 : divers ────────────────────────────────────────────────────

def test_h49_sauvegarde_telechargeable(tmp_path, monkeypatch):
    import perennite
    conn, db, d = _base(tmp_path, 2026)
    conn.close()
    _app, c = _client(monkeypatch, db, d)
    sv = perennite.sauvegarder(db, "manuel")
    r = c.get(f"/sauvegardes/telecharger/{os.path.basename(sv)}")
    assert r.status_code == 200 and r.data == open(sv, "rb").read()
    assert "même disque" in c.get("/dossiers").get_data(as_text=True)


def test_h49_reprise_d_un_bilan_nul_sans_ecriture_vide(tmp_path):
    conn, _db, _d = _base(tmp_path, 2025)
    fiscal.cloturer(conn, 2025, forcer=True)
    reprise.ouvrir_exercice(conn, 2026)
    assert conn.execute("SELECT COUNT(*) FROM ecriture e WHERE "
                        "exercice_annee=2026 AND NOT EXISTS (SELECT 1 FROM "
                        "ligne l WHERE l.ecriture_id=e.id)").fetchone()[0] == 0


# ── H-37 : droits du locataire ──────────────────────────────────────────────

def test_h37_rectification_et_effacement_du_locataire(tmp_path):
    import quittances
    conn, _db, _d = _base(tmp_path, 2020)
    b = _bien(conn, "Studio fictif", "2020-01-01", 50000)
    lid = quittances.ajouter_locataire(conn, bien_id=b, nom="Locataire Fictif",
                                       date_entree="2020-01-01",
                                       date_sortie="2021-06-30",
                                       loyer_mensuel=500)
    quittances.rectifier_locataire(conn, lid, nom="Locataire Fictif-Corrigé")
    assert conn.execute("SELECT nom FROM locataire WHERE id=?", (lid,)
                        ).fetchone()[0] == "Locataire Fictif-Corrigé"
    with pytest.raises(ValueError, match="conservent"):
        quittances.effacer_locataire(conn, lid, aujourd_hui="2023-01-01")
    pseudo = quittances.effacer_locataire(conn, lid, aujourd_hui="2025-01-01")
    assert conn.execute("SELECT nom FROM locataire WHERE id=?", (lid,)
                        ).fetchone()[0] == pseudo
    lid2 = quittances.ajouter_locataire(conn, bien_id=b, nom="Bail en cours",
                                        date_entree="2022-01-01")
    with pytest.raises(ValueError, match="court encore"):
        quittances.effacer_locataire(conn, lid2)
