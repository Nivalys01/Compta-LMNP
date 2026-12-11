# Compta LMNP — Copyright © 2026 Sylvain FAURE et les contributeurs.
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Non-régression des constats de la passe V (effets fiscaux 8.54 à 8.59).

V-01 : des intérêts saisis à la main dans un autre compte (628800) PUIS
générés depuis le tableau (661100) échappaient au rapprochement, qui ne
lisait que 661100.

V-02 : l'instantané d'un dépôt de liasse ne gardait que deux résultats ; un
reclassement entre lignes, à résultat égal, passait sans signalement.

V-03 : la page Liasse, celle qui sert au report, affichait « CONFORME » sur
ses seules vérifications internes et taisait les anomalies du moteur que
le PDF, rendu depuis le même objet, montrait.

Aucune donnée réelle : bases blanches, identités fictives, fichiers
temporaires.

Lancer :  pytest -q tests/test_passe_v.py
"""
import html
import importlib
import sqlite3
from datetime import date

import conftest  # noqa: F401  (insère la racine et modules/ dans sys.path)

import pytest

import controles
import depots
import echeancier
import fiscal
import emprunts
import init_db
import liasse
import operations
import perennite

AU = date(2026, 12, 31)


@pytest.fixture(autouse=True)
def horloge(monkeypatch):
    monkeypatch.setattr(echeancier, "_aujourd_hui", lambda: AU)


@pytest.fixture()
def chemin(tmp_path):
    p = str(tmp_path / "compta.db")
    c = init_db.init(p, "blanc", annee_cible=2026)
    c.execute("INSERT INTO exploitant(nom,siren,adresse) VALUES "
              "('EXEMPLE AUDIT','000000000','Adresse fictive')")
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


def _pret(conn, **kw):
    d = dict(bien_id=1, preteur="Banque fictive", capital="1200", taux="12",
             nb_echeances=12, periodicite="mensuelle",
             date_deblocage="2025-12-15", date_premiere_echeance="2026-01-31",
             assurance="0")
    d.update(kw)
    return emprunts.creer(conn, **d)


def _loyer(conn, montant=1000):
    operations.saisir(conn, type="loyer", montant=montant,
                      date_operation="2026-12-31", periode="2026-12",
                      bien_id=1)
    conn.commit()


# ═══ V-03 — la page Liasse restitue les anomalies du moteur ════════════

def test_v03_la_page_liasse_montre_les_interets_manquants(conn, client):
    """Scénario de l'audit : échéances oubliées, 79,42 € d'intérêts non
    comptabilisés. Le PDF le disait, la page non."""
    _loyer(conn)
    _pret(conn)
    L = liasse.generer(conn, 2026)
    conn.commit()
    assert "EMPRUNT_INTERETS" in [a["code"] for a in L["anomalies"]]
    r = client.get("/liasse?annee=2026")
    assert r.status_code == 200
    page = html.unescape(r.get_data(as_text=True))
    # Même objet, mêmes anomalies : chacune avec son code ET son message.
    for a in L["anomalies"]:
        assert a["code"] in page
        assert a["message"] in page
    assert "Contrôles de cohérence du dossier" in page


def test_v03_sans_anomalie_la_page_le_dit(conn, client, monkeypatch):
    monkeypatch.setattr(liasse, "_anomalies_du_moteur", lambda c, a: [])
    page = html.unescape(client.get("/liasse?annee=2026")
                         .get_data(as_text=True))
    assert "aucune anomalie ✓" in page


# ═══ V-01 — la double charge 628800 + 661100 est rapprochée ════════════

def _generer_tout(conn):
    a = emprunts.apercu(conn, date(2026, 1, 1), AU, aujourd_hui=AU)
    return emprunts.generer(conn, date(2026, 1, 1), AU, {x.cle for x in a},
                            aujourd_hui=AU)


def _interets_en_628800(conn, montant=79.42):
    operations.saisir(conn, type="autres_charges", montant=montant,
                      date_operation="2026-12-31", bien_id=1,
                      libelle="Intérêts emprunt")
    conn.commit()


def test_v01_double_charge_apres_passage_outre_signalee(conn):
    """Scénario de l'audit : saisie annuelle en 628800, puis génération
    des douze échéances malgré l'alerte de l'aperçu."""
    _loyer(conn)
    _pret(conn)
    _interets_en_628800(conn)
    a = emprunts.apercu(conn, date(2026, 1, 1), AU, aujourd_hui=AU)
    assert not any(x.cochee_par_defaut for x in a)      # garde préalable
    _generer_tout(conn)
    r = emprunts.ecart_interets(conn, 2026)
    assert (r["prevus"], r["en_661100"], r["hors_661100"], r["ecart"]) == (
        emprunts.Decimal("79.42"), emprunts.Decimal("79.42"),
        emprunts.Decimal("79.42"), emprunts.Decimal("79.42"))
    [ano] = [x for x in controles.controler(conn, 2026)
             if x.code == "EMPRUNT_INTERETS"]
    assert "comptés deux fois" in ano.message
    assert "dans d'autres comptes" in ano.message


def test_v01_interets_ranges_ailleurs_sans_generation_ne_sont_pas_omis(conn):
    """Les mêmes 79,42 € en 628800 seulement : les intérêts sont bien
    comptabilisés (mal classés, ce que dit INTERETS_MAL_CLASSES) — il n'y a
    pas d'omission à annoncer."""
    _loyer(conn)
    _pret(conn)
    _interets_en_628800(conn)
    codes = [x.code for x in controles.controler(conn, 2026)]
    assert "EMPRUNT_INTERETS" not in codes
    assert "INTERETS_MAL_CLASSES" in codes


def test_v01_generation_seule_reste_muette(conn):
    _loyer(conn)
    _pret(conn)
    _generer_tout(conn)
    assert "EMPRUNT_INTERETS" not in [
        x.code for x in controles.controler(conn, 2026)]


def test_v01_une_annulation_sort_du_rapprochement(conn):
    _loyer(conn)
    _pret(conn)
    _interets_en_628800(conn)
    oid = conn.execute("SELECT id FROM operation WHERE type='autres_charges'"
                       ).fetchone()[0]
    operations.annuler(conn, oid)
    _generer_tout(conn)
    assert emprunts.ecart_interets(conn, 2026)["hors_661100"] == 0


# ═══ V-02 — le dépôt mémorise toutes les cases de la liasse ════════════

def _deposer(conn):
    depots.enregistrer(conn, annee=2026, type="liasse_2031",
                       nature="initiale", date_depot="2027-05-01",
                       aujourd_hui=date(2027, 5, 2))


def _rouvrir(chemin, sauvegarde):
    perennite.restaurer(chemin, sauvegarde)
    c = sqlite3.connect(chemin)
    c.execute("PRAGMA foreign_keys = ON")
    return c


def test_v02_reclassement_242_vers_294_signale_a_resultat_egal(chemin):
    """Scénario de l'audit : 100 € d'intérêts d'abord en 628800 (ligne
    242), déposés ; réouverture, reclassement en 661100 (ligne 294),
    reclôture. Même résultat, mais deux cases déclarées ont changé."""
    c = sqlite3.connect(chemin)
    _loyer(c)
    operations.saisir(c, type="autres_charges", montant=100,
                      date_operation="2026-12-31", bien_id=1,
                      libelle="Intérêts emprunt")
    c.commit()
    c.close()
    sauvegarde = perennite.sauvegarder(chemin, "avant-cloture")
    c = sqlite3.connect(chemin)
    fiscal.cloturer(c, 2026, forcer=True)
    _deposer(c)
    c.close()
    c = _rouvrir(chemin, sauvegarde)
    try:
        oid = c.execute("SELECT id FROM operation WHERE type='autres_charges'"
                        ).fetchone()[0]
        operations.annuler(c, oid)
        operations.saisir(c, type="interets_emprunt", montant=100,
                          date_operation="2026-12-31", bien_id=1)
        c.commit()
        fiscal.cloturer(c, 2026, forcer=True)
        declare = depots.lister(c, 2026)["liasse_2031"][0]["chiffres"]
        diff = {e["cle"]: e for e in depots.ecarts(
            declare, depots.chiffres_actuels(c, 2026, "liasse_2031"))}
        assert diff["2033-B/charges_externes_242"]["ecart"] == -100
        assert diff["2033-B/charges_financieres_294"]["ecart"] == 100
        assert "resultat_fiscal" not in diff
        [ano] = [a for a in depots.controler(c, 2026)
                 if a.code != "DEPOT_ABSENT"]      # 2042 non notée ici
        assert ano.code == "DEPOT_ECART"
        assert "2033-B ligne 242 (charges externes)" in ano.message
        assert "2033-B ligne 294 (charges financieres)" in ano.message
    finally:
        c.close()


def test_v02_un_ancien_depot_n_est_compare_que_sur_ce_qu_il_a_garde(conn):
    """Instantané de structure 1 (8.54 à 8.59) : deux résultats. Les cases
    ajoutées depuis n'y sont pas — ce n'est pas un écart."""
    _loyer(conn)
    fiscal.cloturer(conn, 2026, forcer=True)
    actuels = depots.chiffres_actuels(conn, 2026, "liasse_2031")
    ancien = {k: actuels[k]
              for k in ("resultat_fiscal", "resultat_fiscal_cloture")}
    assert depots.ecarts(ancien, actuels) == []
    ancien["resultat_fiscal"] += 50
    assert [e["cle"] for e in depots.ecarts(ancien, actuels)] == [
        "resultat_fiscal"]


def test_v02_instantane_complet_et_versionne(conn):
    _loyer(conn)
    fiscal.cloturer(conn, 2026, forcer=True)
    _deposer(conn)
    ch = depots.lister(conn, 2026)["liasse_2031"][0]["chiffres"]
    assert ch["_structure"] == depots.STRUCTURE_LIASSE
    b = liasse.resultat_2033b(conn, 2026)
    assert ch["2033-B/produits_218"] == b["produits_218"] == 1000
    for prefixe in ("2031/", "2033-A/", "2033-C/", "39C/"):
        assert any(k.startswith(prefixe) for k in ch), prefixe
    assert [a.code for a in depots.controler(conn, 2026)] == [
        "DEPOT_ABSENT"]                              # la 2042, seulement


def test_v02_un_formulaire_illisible_ne_perd_pas_l_instantane(conn,
                                                              monkeypatch):
    """Avant V-02, seul le 2033-B pouvait empêcher de mémoriser les
    chiffres ; les formulaires ajoutés ne doivent pas en devenir autant de
    causes. Le dépôt garde ses résultats, et dit ce qui manque."""
    _loyer(conn)
    fiscal.cloturer(conn, 2026, forcer=True)

    def panne(*a, **k):
        raise RuntimeError("2033-C illisible (fictif)")
    with monkeypatch.context() as m:
        m.setattr(liasse, "immobilisations_2033c", panne)
        _deposer(conn)
    ch = depots.lister(conn, 2026)["liasse_2031"][0]["chiffres"]
    assert "_indisponible" not in ch
    assert ch["_formulaires_manquants"] == ["2033-C"]
    assert "resultat_fiscal" in ch and "2033-B/produits_218" in ch
    assert [a.code for a in depots.controler(conn, 2026)] == ["DEPOT_ABSENT"]


# ═══ Compléments de l'audit : ANNUEL_MULTIPLE et corpus ════════════════

def test_annuel_multiple_impot_mensualise_rapproche_de_l_avis(conn):
    """Dix prélèvements de CFE ne sont pas neuf doublons : le message
    invite à rapprocher le total de l'avis, pas à supprimer."""
    for m in range(1, 11):
        operations.saisir(conn, type="cfe", montant=10,
                          date_operation=f"2026-{m:02d}-15", bien_id=1)
    conn.commit()
    [a] = [x for x in controles.controler(conn, 2026)
           if x.code == "ANNUEL_MULTIPLE"]
    assert "100.00 € au total" in a.message
    assert "avis d'imposition annuel" in a.message
    assert "ne supprimez aucun acompte" in a.message


def test_annuel_multiple_hors_impot_garde_le_message_de_doublon(conn):
    for d in ("2026-03-01", "2026-04-01"):
        operations.saisir(conn, type="cotisations_pro", montant=50,
                          date_operation=d, bien_id=1)
    conn.commit()
    [a] = [x for x in controles.controler(conn, 2026)
           if x.code == "ANNUEL_MULTIPLE"]
    assert "doublon ou rattrapage" in a.message
    assert "avis d'imposition" not in a.message


def test_sources_verifiees_par_l_audit_au_corpus():
    import veille_fiscale
    refs = " ".join(r for r, *_ in veille_fiscale.CORPUS)
    for attendu in ("Art. 39, 1 du CGI", "§ 20", "BOI-BIC-CHG-50-20-10",
                    "prélèvement mensuel"):
        assert attendu in refs
    effets = " ".join(e for _, _, e, _ in veille_fiscale.CORPUS)
    assert "compte 167" in effets
