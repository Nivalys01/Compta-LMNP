# Compta LMNP — Copyright © 2026 Sylvain FAURE et les contributeurs.
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Non-régression des constats de la passe W (transactions, entrées, web,
distribution).

W-01 : trois mutations — renommer un prêt, rétablir une échéance écartée,
générer des échéances — validaient ou annulaient la transaction de LEUR
APPELANT. Un loyer que l'appelant croyait avoir annulé survivait.

W-02 : un échec du report des dépôts, pendant une restauration, laissait
la base active déjà remplacée par la sauvegarde.

W-03 : un manifeste d'installation vide donnait le verdict « ok » sans
avoir contrôlé un seul fichier.

W-04 : un CSV UTF-16, ou une cellule de mille chiffres, faisaient
répondre 500 à l'import du tableau de la banque.

W-05 : la garde de session des paquets ne relevait que taille et date du
premier niveau de dist/ : deux changements de contenu passaient.

W-06 : la découverte des modules de routes acceptait deux routes servant
le même chemin et la même méthode sous deux endpoints ; la seconde était
masquée sans un mot.

Aucune donnée réelle : bases blanches, identités fictives, fichiers
temporaires.

Lancer :  pytest -q tests/test_passe_w.py
"""
import importlib
import io
import json
import os
import sqlite3
import sys
from datetime import date
from urllib.parse import parse_qs, urlparse

import conftest  # noqa: F401  (insère la racine et modules/ dans sys.path)

import pytest

import echeancier
import depots
import ecritures
import emprunts
import fiscal
import integrite
import init_db
import operations
import perennite

DU, AU = date(2026, 1, 1), date(2026, 12, 31)


@pytest.fixture(autouse=True)
def horloge(monkeypatch):
    monkeypatch.setattr(echeancier, "_aujourd_hui", lambda: AU)


@pytest.fixture()
def chemin(tmp_path):
    p = str(tmp_path / "compta.db")
    c = init_db.init(p, "blanc", annee_cible=2026)
    c.execute("INSERT INTO exploitant(nom,siren,adresse) VALUES "
              "('AUDIT FICTIF','000000000','Adresse fictive')")
    c.execute("INSERT INTO bien(exploitant_id,libelle,date_acquisition,"
              "prix_total) VALUES (1,'Bien fictif','2021-01-01',12000)")
    c.commit()
    c.close()
    return p


@pytest.fixture()
def conn(chemin):
    c = sqlite3.connect(chemin)
    c.execute("PRAGMA foreign_keys = ON")
    yield c
    c.close()


def _pret(conn):
    return emprunts.creer(
        conn, bien_id=1, preteur="Banque fictive", capital="1200", taux="12",
        nb_echeances=12, periodicite="mensuelle", date_deblocage="2025-12-15",
        date_premiere_echeance="2026-01-31", assurance="2.50")


def _loyers(conn):
    return conn.execute("SELECT COALESCE(SUM(montant),0) FROM operation "
                        "WHERE type='loyer'").fetchone()[0]


def _ouvrir_avec_loyer(conn):
    """La transaction de l'APPELANT : un loyer de 123 € non validé."""
    conn.execute("BEGIN")
    operations.saisir(conn, type="loyer", montant=123,
                      date_operation="2026-01-05", periode="2026-01",
                      bien_id=1, commit=False)


def _ecarter_janvier(conn):
    a = emprunts.apercu(conn, DU, AU, aujourd_hui=AU)
    emprunts.generer(conn, DU, AU, set(), ecarter={a[0].cle},
                     aujourd_hui=AU)
    return a[0].cle


# ═══ W-01 — la transaction de l'appelant lui appartient ════════════════

def _geste(conn, nom, contexte):
    if nom == "renommer":
        emprunts.renommer(conn, contexte["eid"], preteur="Autre fictive")
    elif nom == "retablir":
        echeancier.retablir(conn, contexte["ecartee"])
    else:
        a = emprunts.apercu(conn, DU, AU, aujourd_hui=AU)
        emprunts.generer(conn, DU, AU,
                         {x.cle for x in a if x.cochee_par_defaut},
                         aujourd_hui=AU)


@pytest.mark.parametrize("nom", ["renommer", "retablir", "generer"])
def test_w01_un_succes_ne_valide_pas_la_transaction_de_l_appelant(conn, nom):
    contexte = {"eid": _pret(conn)}
    if nom == "retablir":
        contexte["ecartee"] = _ecarter_janvier(conn)
    _ouvrir_avec_loyer(conn)
    _geste(conn, nom, contexte)
    assert conn.in_transaction
    conn.rollback()
    assert _loyers(conn) == 0
    # Et le geste lui-même a suivi le rollback de son appelant.
    assert emprunts.emprunt(conn, contexte["eid"])["preteur"] == \
        "Banque fictive"
    assert conn.execute("SELECT COUNT(*) FROM ecriture").fetchone()[0] == 0


def test_w01_un_echec_n_annule_pas_le_travail_de_l_appelant(conn):
    _pret(conn)
    _ouvrir_avec_loyer(conn)
    with pytest.raises(ValueError, match="pas écartée"):
        echeancier.retablir(conn, "emprunt:1:2026-01-31")
    assert conn.in_transaction
    assert _loyers(conn) == 123              # toujours là, non validé
    conn.commit()
    assert _loyers(conn) == 123


def test_w01_sans_appelant_le_geste_reste_autonome(conn):
    eid = _pret(conn)
    emprunts.renommer(conn, eid, preteur="Autre fictive")
    assert not conn.in_transaction
    autre = sqlite3.connect(conn.execute("PRAGMA database_list"
                                         ).fetchone()[2])
    assert autre.execute("SELECT preteur FROM emprunt").fetchone()[0] == \
        "Autre fictive"
    autre.close()


def test_w01_verrou_pris_meme_sous_un_begin_differe(conn, chemin,
                                                    monkeypatch):
    """L'appelant n'a ouvert qu'un BEGIN différé. Au moment où la
    génération lit sa source, une autre connexion ne doit plus pouvoir
    écrire : sans cela, l'aperçu « sous verrou » ne l'était pas."""
    _pret(conn)
    a = emprunts.apercu(conn, DU, AU, aujourd_hui=AU)
    autre = sqlite3.connect(chemin, timeout=0)
    tentatives = []
    lire = emprunts.echeances

    def echeances_sous_verrou(*args, **kw):
        try:
            autre.execute("UPDATE emprunt SET preteur='Intruse'")
            autre.commit()
            tentatives.append("écrit")
        except sqlite3.OperationalError:
            tentatives.append("bloqué")
        return lire(*args, **kw)
    monkeypatch.setattr(emprunts, "echeances", echeances_sous_verrou)
    conn.execute("BEGIN")
    emprunts.generer(conn, DU, AU, {x.cle for x in a if x.cochee_par_defaut},
                     aujourd_hui=AU)
    conn.commit()
    autre.close()
    assert tentatives == ["bloqué"]


def test_w01_gestionnaire_imbrique(conn):
    """Deux niveaux : l'échec du niveau interne n'emporte que lui."""
    conn.execute("BEGIN")
    conn.execute("INSERT INTO meta(cle, valeur) VALUES ('w01-externe','1')")
    with ecritures.transaction(conn, "externe"):
        conn.execute("INSERT INTO meta(cle, valeur) VALUES ('w01-a','1')")
        with pytest.raises(RuntimeError):
            with ecritures.transaction(conn, "interne"):
                conn.execute("INSERT INTO meta(cle, valeur) "
                             "VALUES ('w01-b','1')")
                raise RuntimeError("panne fictive")
    assert conn.in_transaction
    cles = {c for (c,) in conn.execute(
        "SELECT cle FROM meta WHERE cle LIKE 'w01-%'")}
    assert cles == {"w01-externe", "w01-a"}
    conn.rollback()


# ═══ W-02 — une restauration qui échoue ne touche pas la base active ═══

def _etat(chemin):
    c = sqlite3.connect(chemin)
    try:
        return {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in ("ecriture", "ligne", "operation",
                          "depot_declaration")} | {
            "loyers": _loyers(c),
            "statut": c.execute("SELECT statut FROM exercice "
                                "WHERE annee=2026").fetchone()[0]}
    finally:
        c.close()


def _scenario_restauration(chemin):
    """Sauvegarde à 1 000 € ; puis 200 € de plus, clôture et deux dépôts."""
    c = sqlite3.connect(chemin)
    operations.saisir(c, type="loyer", montant=1000,
                      date_operation="2026-01-05", periode="2026-01",
                      bien_id=1)
    c.commit()
    c.close()
    sauvegarde = perennite.sauvegarder(chemin, "avant-fictif")
    c = sqlite3.connect(chemin)
    c.execute("PRAGMA foreign_keys = ON")
    operations.saisir(c, type="loyer", montant=200,
                      date_operation="2026-02-05", periode="2026-02",
                      bien_id=1)
    c.commit()
    fiscal.cloturer(c, 2026, forcer=True)
    for type_ in ("liasse_2031", "2042_c_pro"):
        depots.enregistrer(c, annee=2026, type=type_, nature="initiale",
                           date_depot="2027-05-01",
                           aujourd_hui=date(2027, 5, 2))
    c.close()
    return sauvegarde


def test_w02_echec_du_report_des_depots_base_active_intacte(chemin):
    """Scénario de l'audit : dans la sauvegarde, un trigger refuse la
    deuxième insertion de dépôt. Avant : 200 € de recettes, la clôture et
    les deux dépôts disparaissaient malgré l'exception."""
    sauvegarde = _scenario_restauration(chemin)
    s = sqlite3.connect(sauvegarde)
    s.execute("CREATE TRIGGER panne_fictive BEFORE INSERT ON "
              "depot_declaration WHEN (SELECT COUNT(*) FROM "
              "depot_declaration) >= 1 BEGIN SELECT RAISE(ABORT, "
              "'panne fictive'); END")
    s.commit()
    s.close()
    # Copie retouchée À DESSEIN : son empreinte la ferait refuser d'emblée
    # (H-12). On la traite en sauvegarde antérieure aux empreintes, pour
    # éprouver la garde suivante.
    os.remove(sauvegarde + ".sha256")
    avant = _etat(chemin)
    assert avant["loyers"] == 1200 and avant["depot_declaration"] == 2
    with pytest.raises(ValueError, match="base courante est intacte"):
        perennite.restaurer(chemin, sauvegarde)
    assert _etat(chemin) == avant
    dossier = perennite.dossier_sauvegardes(chemin)
    assert not [n for n in os.listdir(dossier) if "avant-restauration" in n]
    assert not [n for n in os.listdir(os.path.dirname(chemin))
                if "restauration-en-cours" in n]


def test_w02_restauration_nominale_reporte_les_depots(chemin):
    sauvegarde = _scenario_restauration(chemin)
    perennite.restaurer(chemin, sauvegarde)
    apres = _etat(chemin)
    assert apres["loyers"] == 1000
    assert apres["statut"] == "ouvert"
    assert apres["depot_declaration"] == 2      # faits du monde réel
    assert not [n for n in os.listdir(os.path.dirname(chemin))
                if "restauration-en-cours" in n]


# ═══ W-03 — un manifeste vide ne vaut pas approbation ══════════════════

def _installation(tmp_path, manifeste):
    racine = tmp_path / "installation"
    (racine / "modules").mkdir(parents=True)
    (racine / "app.py").write_bytes(b"# faux point d'entree\n")
    (racine / integrite.MANIFESTE).write_text(json.dumps(manifeste),
                                              encoding="utf-8")
    return str(racine)


EMPREINTE_APP = integrite.empreinte(b"# faux point d'entree\n")


@pytest.mark.parametrize("manifeste", [
    {"version": "8.59.0", "fichiers": {}},                  # cas de l'audit
    {"version": "8.59.0", "fichiers": []},
    {"version": "8.59.0", "fichiers": {"schema.sql": "0" * 64}},
    {"version": "8.59.0", "fichiers": {"app.py": "pas une empreinte"}},
    {"version": "8.59.0", "fichiers": {"app.py": EMPREINTE_APP,
                                       "../hors.py": "0" * 64}},
    ["pas", "un", "objet"],
], ids=["vide", "liste-vide", "sans-point-d-entree", "empreinte-invalide",
        "remontee", "pas-un-objet"])
def test_w03_manifeste_inutilisable_n_est_jamais_ok(tmp_path, manifeste):
    r = integrite.verifier(_installation(tmp_path, manifeste))
    assert r["statut"] == integrite.INUTILISABLE
    assert "INUTILISABLE" in integrite.message(r)
    assert "AUCUN fichier" in integrite.message(r)


def test_w03_le_bandeau_s_affiche(tmp_path, monkeypatch):
    racine = _installation(tmp_path, {"version": "8.59.0", "fichiers": {}})
    monkeypatch.setattr(integrite, "_ETAT", integrite.verifier(racine))
    assert "INUTILISABLE" in integrite.banniere()


def test_w03_un_manifeste_valide_reste_ok(tmp_path):
    racine = _installation(tmp_path, {"version": "8.59.0",
                                      "fichiers": {"app.py": EMPREINTE_APP}})
    assert integrite.verifier(racine)["statut"] == integrite.OK


# ═══ W-04 — un CSV refusable est refusé, jamais un 500 ═════════════════

@pytest.fixture()
def client(chemin, tmp_path, monkeypatch):
    monkeypatch.setenv("COMPTA_DB", chemin)
    monkeypatch.setenv("COMPTA_DB_BAC_A_SABLE", str(tmp_path / "bac.db"))
    import app as app_mod
    importlib.reload(app_mod)
    monkeypatch.setattr(app_mod, "HERE", str(tmp_path))
    yield app_mod.app.test_client()
    monkeypatch.delenv("COMPTA_DB")
    importlib.reload(app_mod)


def _instantane(conn, eid):
    return [(x.rang, x.date, x.capital, x.interets, x.assurance, x.crd)
            for x in emprunts.tableau(conn, eid)]


def _importer(client, contenu):
    return client.post("/emprunts/1/importer", data={
        "tableau": (io.BytesIO(contenu), "tableau.csv")},
        content_type="multipart/form-data")


def _erreur(reponse):
    assert reponse.status_code == 302
    return parse_qs(urlparse(reponse.headers["Location"]).query).get(
        "err", [""])[0]


def test_w04_csv_utf16_avec_bom_est_lu(conn, client):
    """Scénario de l'audit (a) : l'export officiel, réencodé en UTF-16 avec
    BOM. Plus de 500 — et même mieux qu'un refus : il est lu."""
    eid = _pret(conn)
    avant = _instantane(conn, eid)
    texte = emprunts.exporter_csv(conn, eid)
    r = _importer(client, texte.encode("utf-16"))
    assert _erreur(r) == ""
    assert _instantane(conn, eid) == avant      # mêmes données, relues


def test_w04_assurance_de_mille_chiffres_refusee_avec_sa_ligne(conn, client):
    """Scénario de l'audit (b) : colonne 5 de la ligne CSV 8 remplacée par
    mille « 9 ». InvalidOperation remontait en 500."""
    eid = _pret(conn)
    avant = _instantane(conn, eid)
    lignes = emprunts.exporter_csv(conn, eid).split("\r\n")
    cellules = lignes[7].split(";")
    cellules[4] = "9" * 1000
    lignes[7] = ";".join(cellules)
    r = _importer(client, "\r\n".join(lignes).encode("utf-8"))
    err = _erreur(r)
    assert "Ligne 8" in err and "démesuré" in err
    assert _instantane(conn, eid) == avant


def test_w04_octets_nul_refuses_proprement(conn, client):
    eid = _pret(conn)
    avant = _instantane(conn, eid)
    err = _erreur(_importer(client, b"Date;Echeance\x00;x\n\x00\x00"))
    assert "illisible" in err
    assert _instantane(conn, eid) == avant


def test_w04_montant_borne_aussi_hors_csv():
    with pytest.raises(ValueError, match="démesuré"):
        emprunts.lire_montant("1000000000")
    assert emprunts.lire_montant("999999999,99") == \
        emprunts.Decimal("999999999.99")


# ═══ W-05 — la garde des paquets relève le contenu ═════════════════════

class _Config:
    def __init__(self):
        self.pluginmanager = self

    def get_plugin(self, _nom):
        return None


class _Session:
    def __init__(self):
        self.config = _Config()
        self.exitstatus = 0


def _garde(monkeypatch, tmp_path, alterer):
    """Rejoue le VRAI hook de fin de session sur des dossiers jetables."""
    dist, publies = tmp_path / "dist", tmp_path / "publies"
    (dist / "sous").mkdir(parents=True)
    publies.mkdir()
    for f in (dist / "archive.zip", dist / "sous" / "archive.zip",
              publies / "archive.zip"):
        f.write_bytes(b"AAAA")
    monkeypatch.setattr(conftest, "_DIST_REEL", str(dist))
    monkeypatch.setattr(conftest, "_PAQUETS_PUBLIES", str(publies))
    session = _Session()
    conftest.pytest_sessionstart(session)
    alterer(dist, publies)
    conftest.pytest_sessionfinish(session, 0)
    return session.exitstatus


def _remplacer_meme_date(chemin):
    st = os.stat(chemin)
    chemin.write_bytes(b"BBBB")
    os.utime(chemin, ns=(st.st_atime_ns, st.st_mtime_ns))


@pytest.mark.parametrize("alterer", [
    lambda d, p: (d / "archive.zip").write_bytes(b"BBBB"),
    lambda d, p: _remplacer_meme_date(d / "archive.zip"),
    lambda d, p: (d / "sous" / "archive.zip").write_bytes(b"BBBB"),
    lambda d, p: _remplacer_meme_date(p / "archive.zip"),
], ids=["normale", "meme-taille-meme-date", "sous-repertoire",
        "paquets-publies-meme-date"])
def test_w05_tout_changement_de_contenu_fait_echouer_la_session(
        monkeypatch, tmp_path, alterer):
    assert _garde(monkeypatch, tmp_path, alterer) == \
        pytest.ExitCode.TESTS_FAILED


def test_w05_sans_changement_la_session_reste_verte(monkeypatch, tmp_path):
    assert _garde(monkeypatch, tmp_path, lambda d, p: None) == 0


# ═══ W-06 — une collision de routes arrête le démarrage ════════════════

def _decouvrir(tmp_path, monkeypatch, code):
    """App d'essai avec POST /existant (endpoint « premier »), puis un
    module essai_web.py découvert par le vrai mécanisme."""
    import flask

    import routes
    app = flask.Flask("essai")
    app.add_url_rule("/existant", "premier", lambda: "premier",
                     methods=["POST"])
    dossier = tmp_path / "modules_essai"
    dossier.mkdir()
    (dossier / "essai_web.py").write_text(code, encoding="utf-8")
    monkeypatch.syspath_prepend(str(dossier))
    monkeypatch.delitem(sys.modules, "essai_web", raising=False)
    routes.enregistrer_tous(app, None, dossier=str(dossier))
    return app


def test_w06_collision_chemin_et_methode_refusee(tmp_path, monkeypatch):
    """Scénario de l'audit : même POST /existant, autre endpoint."""
    with pytest.raises(RuntimeError, match="essai_web.py.*POST /existant"):
        _decouvrir(tmp_path, monkeypatch, (
            "def enregistrer_routes(app, ctx):\n"
            "    app.add_url_rule('/existant', 'autre_endpoint',\n"
            "                     lambda: 'second', methods=['POST'])\n"))


def test_w06_variables_de_meme_convertisseur_entrent_en_collision(
        tmp_path, monkeypatch):
    with pytest.raises(RuntimeError, match="déjà servi"):
        _decouvrir(tmp_path, monkeypatch, (
            "def enregistrer_routes(app, ctx):\n"
            "    app.add_url_rule('/x/<int:a>', 'un', lambda a: 'un')\n"
            "    app.add_url_rule('/x/<int:b>', 'deux', lambda b: 'deux')\n"))


def test_w06_autre_methode_ou_convertisseur_n_est_pas_une_collision(
        tmp_path, monkeypatch):
    app = _decouvrir(tmp_path, monkeypatch, (
        "def enregistrer_routes(app, ctx):\n"
        "    app.add_url_rule('/existant', 'lecture', lambda: 'get',\n"
        "                     methods=['GET'])\n"
        "    app.add_url_rule('/y/<int:a>', 'entier', lambda a: 'i')\n"
        "    app.add_url_rule('/y/<path:a>', 'chemin', lambda a: 'p')\n"))
    assert app.test_client().get("/existant").data == b"get"


def test_w06_les_routes_de_production_n_ont_aucune_collision():
    import app as app_mod
    import routes
    vus = {}
    for regle in app_mod.app.url_map.iter_rules():
        for cle in routes._servis(regle):
            assert vus.setdefault(cle, regle.endpoint) == regle.endpoint, cle
