# Compta LMNP — Copyright © 2026 Sylvain FAURE et les contributeurs.
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Non-régression de l'audit comptable LMNP du 28 septembre 2026
(docs/AUDIT_COMPTABLE_LMNP_20260928.md), scénarios particuliers.

Le fil commun de 02, 03, 07 et 09 : une dotation déjà passée dans
l'exercice (au semestre, au trimestre) et le cumul d'OUVERTURE étaient
mesurés d'un bloc, par le solde courant du compte 28. Selon le lecteur, la
dotation intermédiaire était ajoutée deux fois, absorbée par un seuil de
tolérance, ou prise pour toute l'annuité. 04 : la marge d'un logement se
lisait au sens des opérations, et un emprunt y comptait comme une recette.
08 : la trace d'un exercice clos se lisait selon l'état ACTUEL du composant.
05 : une déduction extra-comptable afférente au bien ne réduisait pas le
plafond 39 C ; elle se saisit désormais à part.
06 : une durée révisée par changement d'estimation se recalculait depuis
l'origine ; elle s'applique désormais prospectivement.
01 et 10 : toute la classe de cession (775 / 675) était neutralisée, et
elle seule — la vente d'un logement aux comptes du PCG 2025 (757 / 657)
restait imposée, celle d'un mobilier vendu seul était effacée.

Aucune donnée réelle : bases blanches, identités fictives.

Lancer :  pytest -q tests/test_audit_lmnp_20260928.py
"""
import importlib

import conftest  # noqa: F401  (insère la racine et modules/ dans sys.path)

import pytest

import amortissement
import cession
import controles
import ecritures
import fiscal
import init_db
import liasse
import operations


@pytest.fixture()
def conn(tmp_path):
    c = init_db.init(str(tmp_path / "compta.db"), "blanc", annee_cible=2026)
    c.execute("PRAGMA foreign_keys = ON")
    c.execute("INSERT INTO exploitant(nom,siren,adresse) VALUES "
              "('AUDIT FICTIF','000000000','Fictive')")
    c.execute("INSERT INTO bien(exploitant_id,libelle,date_acquisition,"
              "prix_total) VALUES (1,'A','2026-01-01',12000)")
    c.commit()
    yield c
    c.close()


def _bien(conn, libelle, acquisition="2026-01-01"):
    bid = conn.execute("INSERT INTO bien(exploitant_id,libelle,"
                       "date_acquisition,prix_total) VALUES (1,?,?,12000)",
                       (libelle, acquisition)).lastrowid
    conn.commit()
    return bid


def _immo(conn, vb=12000, duree=10, dms="2026-01-01", bien=1,
          immo="218400", amort="281840"):
    cid = conn.execute(
        "INSERT INTO composant(bien_id,libelle,valeur_brute,duree_annees,"
        "date_mise_service,compte_immo,compte_amort,amortissable) "
        "VALUES (?,?,?,?,?,?,?,1)",
        (bien, f"Mobilier {bien}", vb, duree, dms, immo, amort)).lastrowid
    conn.commit()
    return cid


def _od(conn, lignes, piece="AUDIT", journal="OD", date="2026-01-01"):
    return ecritures.inserer(conn, journal=journal, date=date,
                             annee=int(date[:4]), piece_ref=piece,
                             libelle=piece, lignes=lignes)


def _solde(conn, compte):
    return conn.execute("SELECT ROUND(COALESCE(SUM(debit-credit),0),2) "
                        "FROM ligne WHERE compte_num=?",
                        (compte,)).fetchone()[0]


# ═══ 02 — dotation intermédiaire : simulation, clôture et 2033-C ═══════

def test_02_dotation_semestrielle_simulee_generee_et_tracee(conn):
    _immo(conn)
    _od(conn, [("218400", 12000, 0), ("108000", 0, 12000)])
    _od(conn, [("681120", 600, 0), ("281840", 0, 600)],
        piece="DOTATION-SEMESTRE")
    s = fiscal.simuler(conn, 2026)
    assert s["agregats"]["dotation"] == 1200           # 1 800 avant
    assert s["dotation_previsionnelle"] == 600
    g = amortissement.generer_cloture(conn, 2026)
    assert g["total"] == 600
    assert fiscal.agregats(conn, 2026)["dotation"] == 1200
    assert liasse.immobilisations_2033c(conn, 2026)["totaux"]["dotation"] \
        == 1200                                          # 600 avant


def test_02_annuite_deja_entierement_passee_reste_tracee(conn):
    cid = _immo(conn)
    _od(conn, [("218400", 12000, 0), ("108000", 0, 12000)])
    _od(conn, [("681120", 1200, 0), ("281840", 0, 1200)], piece="DOT")
    assert amortissement.generer_cloture(conn, 2026)["total"] == 0
    assert conn.execute("SELECT dotation FROM plan_amortissement "
                        "WHERE composant_id=?", (cid,)).fetchone()[0] == 1200


# ═══ 03 — le seuil de tolérance n'absorbe plus une dotation réelle ═════

def test_03_dotation_intermediaire_sous_le_seuil_non_doublee(conn):
    """Structure de 100 000 € sur 50 ans, 1 000 € déjà dotés : le seuil
    (1 % du brut = 1 000 €) faisait générer 2 000 € de plus."""
    _immo(conn, vb=100000, duree=50, immo="213150", amort="281315")
    _od(conn, [("213150", 100000, 0), ("108000", 0, 100000)])
    _od(conn, [("681120", 1000, 0), ("281315", 0, 1000)],
        piece="DOTATION-SEMESTRE")
    r = fiscal.cloturer(conn, 2026)
    assert r["agregats"]["dotation"] == 2000              # 3 000 avant
    assert _solde(conn, "281315") == -2000


def test_03_la_tolerance_d_historique_tient_toujours(conn):
    """Un écart d'ARRONDI hérité des à-nouveaux reste toléré : le plan
    fait foi en deçà du seuil."""
    _immo(conn, vb=100000, duree=50, dms="2021-01-01", immo="213150",
          amort="281315")
    _od(conn, [("213150", 100000, 0), ("281315", 0, 9997),
               ("108000", 0, 90003)], journal="AN")
    d = amortissement.dotations_exercice(conn, 2026, a_comptabiliser=True)
    assert [x["dotation"] for x in d] == [2000]


# ═══ 04 — un emprunt ne déplace pas le report 39 C ═════════════════════

def test_04_deblocage_d_emprunt_sans_effet_sur_la_ventilation(conn):
    b = _bien(conn, "B")
    for bien in (1, b):
        operations.saisir(conn, type="loyer", montant=1000,
                          date_operation="2026-06-01", bien_id=bien)
        _immo(conn, duree=6, bien=bien)
    _od(conn, [("218400", 24000, 0), ("108000", 0, 24000)])
    avant = fiscal._insuffisances_par_bien(conn, 2026, {1: 2000, b: 2000})
    operations.saisir(conn, type="emprunt_recu", montant=10000,
                      date_operation="2026-06-01", bien_id=1)
    apres = fiscal._insuffisances_par_bien(conn, 2026, {1: 2000, b: 2000})
    assert avant == apres == {1: 1000, b: 1000}
    fiscal.cloturer(conn, 2026)
    reports = {x["bien_id"]: x["report_bien"]
               for x in fiscal.suivi_39c_par_bien(conn, 2026)}
    assert reports == {1: 1000, b: 1000}                  # 0 / 2 000 avant


def test_04_une_charge_de_structure_ne_reduit_pas_la_marge_d_un_bien(conn):
    """Même qualification que le plafond global : la CFE, charge de
    structure exclue du plafond, n'entame pas la marge du bien."""
    operations.saisir(conn, type="loyer", montant=1000,
                      date_operation="2026-06-01", bien_id=1)
    operations.saisir(conn, type="cfe", montant=400,
                      date_operation="2026-06-01", bien_id=1)
    assert fiscal._insuffisances_par_bien(conn, 2026, {1: 2000}) == {1: 1000}


# ═══ 07 — la cession ne rajoute pas la dotation intermédiaire ══════════

def test_07_cession_apres_dotation_trimestrielle(conn):
    _immo(conn)
    _od(conn, [("218400", 12000, 0), ("108000", 0, 12000)])
    _od(conn, [("681120", 300, 0), ("281840", 0, 300)],
        piece="DOTATION-TRIMESTRE", date="2026-03-31")
    r = cession.ceder_bien(conn, 1, "2026-06-30", 15000)
    assert r["dotation_complementaire"] == 295.07
    assert r["vnc_sortie"] == 11404.93                   # 11 104,93 avant
    assert fiscal.agregats(conn, 2026)["dotation"] == 595.07
    assert _solde(conn, "281840") == 0
    assert _solde(conn, "218400") == 0


# ═══ 08 — l'exercice clos garde son 2033-C ═════════════════════════════

def test_08_duree_mise_a_zero_apres_cloture(conn):
    cid = _immo(conn)
    _od(conn, [("218400", 12000, 0), ("108000", 0, 12000)])
    fiscal.cloturer(conn, 2026)
    avant = liasse.immobilisations_2033c(conn, 2026)["totaux"]
    conn.execute("UPDATE composant SET duree_annees=NULL, amortissable=0, "
                 "compte_amort=NULL WHERE id=?", (cid,))
    conn.commit()
    apres = liasse.immobilisations_2033c(conn, 2026)["totaux"]
    assert avant["amort_fin"] == apres["amort_fin"] == 1200
    assert apres["dotation"] == 1200


# ═══ 09 — la simulation après une vente sur compte partagé ═════════════

def test_09_simulation_apres_cession_sur_compte_commun(conn):
    b = _bien(conn, "B", "2025-01-01")
    _immo(conn, dms="2025-01-01", bien=1)
    _immo(conn, dms="2025-01-01", bien=b)
    _od(conn, [("218400", 24000, 0), ("281840", 0, 2400),
               ("108000", 0, 21600)], journal="AN")
    cession.ceder_bien(conn, 1, "2026-06-30", 15000)
    s = fiscal.simuler(conn, 2026)
    assert s["dotation_previsionnelle"] == 1200          # 0 avant
    assert amortissement.generer_cloture(conn, 2026)["total"] == 1200


def test_sans_dotation_intermediaire_rien_ne_change(conn):
    """Contre-épreuve : le cas ordinaire garde ses chiffres."""
    _immo(conn)
    _od(conn, [("218400", 12000, 0), ("108000", 0, 12000)])
    assert fiscal.simuler(conn, 2026)["dotation_previsionnelle"] == 1200
    assert amortissement.generer_cloture(conn, 2026)["total"] == 1200
    assert liasse.immobilisations_2033c(conn, 2026)["totaux"]["dotation"] \
        == 1200


# ═══ 01 — cession d'un logement aux comptes du PCG 2025 ════════════════

def _comptes_pcg_2025(conn):
    for n, lib, t, cl in (("657000", "VNC cession", "charge", 6),
                          ("757000", "Produit cession", "produit", 7)):
        conn.execute("INSERT OR IGNORE INTO compte(numero,libelle,type,"
                     "classe) VALUES (?,?,?,?)", (n, lib, t, cl))
    conn.commit()


def test_01_vente_de_logement_en_657_757_neutralisee(conn):
    _comptes_pcg_2025(conn)
    _od(conn, [("213150", 80000, 0), ("108000", 0, 80000)], journal="AN",
        piece="AN-1")
    _od(conn, [("657000", 80000, 0), ("213150", 0, 80000)], piece="VENTE")
    _od(conn, [("108000", 100000, 0), ("757000", 0, 100000)], piece="VENTE")
    r = fiscal.simuler(conn, 2026)
    assert r["agregats"]["loyers_acquis"] == 0             # 100 000 avant
    assert r["agregats"]["produits_cession"] == 100000
    assert r["agregats"]["vnc_cession"] == 80000
    assert r["resultat_fiscal"] == 0                        # 20 000 avant
    assert "CESSION_HORS_LOGEMENT" not in [
        a.code for a in controles.controler(conn, 2026)]


def test_01_la_cession_native_reste_neutralisee(conn):
    _immo(conn)
    _od(conn, [("218400", 12000, 0), ("108000", 0, 12000)])
    cession.ceder_bien(conn, 1, "2026-06-30", 15000)
    ag = fiscal.agregats(conn, 2026)
    assert ag["produits_cession"] == 15000
    assert ag["cessions_hors_logement"] == {"produits": 0, "vnc": 0}


# ═══ 10 — la vente séparée d'un mobilier reste au BIC ══════════════════

def test_10_mobilier_vendu_seul_par_ecritures(conn):
    _immo(conn, duree=5, dms="2020-01-01")
    _od(conn, [("218400", 12000, 0), ("281840", 0, 12000)], journal="AN",
        piece="AN-1")
    cession.assurer_schema(conn)
    conn.commit()
    _od(conn, [("281840", 12000, 0), ("218400", 0, 12000)],
        piece="SORTIE-MOBILIER", date="2026-06-30")
    _od(conn, [("108000", 1000, 0), ("775000", 0, 1000)],
        piece="VENTE-MOBILIER", date="2026-06-30")
    r = fiscal.simuler(conn, 2026)
    assert r["resultat_fiscal"] == 1000                     # 0 avant
    assert r["agregats"]["loyers_acquis"] == 0
    [a] = [a for a in controles.controler(conn, 2026)
           if a.code == "CESSION_HORS_LOGEMENT"]
    assert "1000.00" in a.message


def test_10_ceder_un_composant_seul(conn):
    """La sortie individuelle : prorata, sortie, prix — et la plus-value
    reste au BIC ; le logement et ses autres composants restent."""
    mob = _immo(conn)
    _immo(conn, vb=50000, duree=50, immo="213150", amort="281315")
    _od(conn, [("218400", 12000, 0), ("213150", 50000, 0),
               ("108000", 0, 62000)])
    r = cession.ceder_composant(conn, mob, "2026-06-30", 13000)
    assert r["dotation_complementaire"] == 595.07
    assert r["vnc_sortie"] == 11404.93
    assert _solde(conn, "218400") == 0 and _solde(conn, "281840") == 0
    s = fiscal.simuler(conn, 2026)
    assert s["agregats"]["produits_cession"] == 0           # non neutralisé
    assert s["agregats"]["cessions_hors_logement"]["produits"] == 13000
    t = liasse.immobilisations_2033c(conn, 2026)["totaux"]
    assert t["diminutions"] == 12000
    assert t["amort_diminutions"] == 595.07
    assert amortissement.generer_cloture(conn, 2026)["total"] == 1000
    with pytest.raises(ValueError, match="déjà sorti"):
        cession.ceder_composant(conn, mob, "2026-07-01", 1)


def test_10_les_locaux_ne_se_vendent_pas_seuls(conn):
    cid = _immo(conn, vb=50000, duree=50, immo="213150", amort="281315")
    with pytest.raises(ValueError, match="locaux"):
        cession.ceder_composant(conn, cid, "2026-06-30", 60000)


def test_10_vente_d_un_composant_par_la_page_immobilisations(conn, tmp_path,
                                                             monkeypatch):
    mob = _immo(conn)
    _od(conn, [("218400", 12000, 0), ("108000", 0, 12000)])
    monkeypatch.setenv("COMPTA_DB", str(tmp_path / "compta.db"))
    monkeypatch.setenv("COMPTA_DB_BAC_A_SABLE", str(tmp_path / "bac.db"))
    import app as app_mod
    importlib.reload(app_mod)
    monkeypatch.setattr(app_mod, "HERE", str(tmp_path))
    try:
        client = app_mod.app.test_client()
        assert "Vendre seul" in client.get(
            "/immobilisations?annee=2026").get_data(as_text=True)
        r = client.post(f"/immobilisations/composant/{mob}/vendre",
                        data={"annee": "2026", "date_cession": "2026-06-30",
                              "prix_cession": "1000"})
        assert r.status_code == 302 and "ok=" in r.headers["Location"]
        assert "Vendu le 2026-06-30" in client.get(
            "/immobilisations?annee=2026").get_data(as_text=True)
    finally:
        monkeypatch.delenv("COMPTA_DB")
        importlib.reload(app_mod)


# ═══ 05 — déduction extra-comptable afférente au bien ══════════════════

def _scenario_05(conn):
    operations.saisir(conn, type="loyer", montant=10000,
                      date_operation="2026-06-01", bien_id=1)
    operations.saisir(conn, type="fonds_travaux_alur", montant=1000,
                      date_operation="2026-06-01", bien_id=1)
    _od(conn, [("681120", 9500, 0), ("281840", 0, 9500)])


def test_05_deduction_afferente_reduit_le_plafond(conn):
    _scenario_05(conn)
    r = fiscal._calcul_fiscal(conn, 2026, fiscal.agregats(conn, 2026),
                              deductions_afferentes=3000)
    assert r["plafond_effectif"] == 7000                  # 9 000 avant
    assert r["suivi_39c"]["report_annee"] == 2500         # 500 avant
    assert r["resultat_fiscal"] == 0                      # −2 000 avant


def test_05_meme_resultat_que_la_charge_comptable(conn):
    """Contre-épreuve de l'audit : la même charge passée en comptabilité
    donne le même résultat nul."""
    _scenario_05(conn)
    operations.saisir(conn, type="maintenance", montant=3000,
                      date_operation="2026-06-01", bien_id=1)
    r = fiscal._calcul_fiscal(conn, 2026, fiscal.agregats(conn, 2026))
    assert r["resultat_fiscal"] == 0


def test_05_le_retraitement_libre_garde_son_comportement(conn):
    _scenario_05(conn)
    r = fiscal._calcul_fiscal(conn, 2026, fiscal.agregats(conn, 2026),
                              autres_retraitements=-3000)
    assert r["plafond_effectif"] == 9000 and r["resultat_fiscal"] == -2000


@pytest.mark.parametrize("valeur", [-1, float("nan"), "abc"])
def test_05_deduction_negative_ou_invalide_refusee(conn, valeur):
    _scenario_05(conn)
    with pytest.raises(ValueError, match="afférente"):
        fiscal._calcul_fiscal(conn, 2026, fiscal.agregats(conn, 2026),
                              deductions_afferentes=valeur)


def test_05_cloture_web_avec_deduction_afferente(conn, tmp_path,
                                                  monkeypatch):
    _scenario_05(conn)
    monkeypatch.setenv("COMPTA_DB", str(tmp_path / "compta.db"))
    monkeypatch.setenv("COMPTA_DB_BAC_A_SABLE", str(tmp_path / "bac.db"))
    import app as app_mod
    importlib.reload(app_mod)
    monkeypatch.setattr(app_mod, "HERE", str(tmp_path))
    try:
        client = app_mod.app.test_client()
        assert "deductions_afferentes" in client.get(
            "/cloture?annee=2026").get_data(as_text=True)
        client.post("/cloturer", data={"annee": "2026", "forcer": "1",
                                       "deductions_afferentes": "3000"})
    finally:
        monkeypatch.delenv("COMPTA_DB")
        importlib.reload(app_mod)
    ex = conn.execute("SELECT statut, resultat_fiscal FROM exercice "
                      "WHERE annee=2026").fetchone()
    assert ex == ("clos", 0.0)


def test_sources_de_l_audit_au_corpus():
    import veille_fiscale
    refs = " ".join(r for r, *_ in veille_fiscale.CORPUS)
    effets = " ".join(e for _, _, e, _ in veille_fiscale.CORPUS)
    assert "BOI-BIC-CHAMP-40-20, § 270 à 280" in refs
    assert "39 duodecies" in refs
    assert "version 2025" in refs
    assert "Art. 214-14 du PCG" in refs and "Art. 39 B du CGI" in refs
    assert "§ 60" in effets and "657" in effets and "757" in effets


# ═══ 06 — révision prospective d'une durée ═════════════════════════════

def _scenario_06(conn):
    """12 000 € sur 10 ans depuis 2021, 6 000 € amortis fin 2025."""
    cid = _immo(conn, dms="2021-01-01")
    _od(conn, [("218400", 12000, 0), ("281840", 0, 6000),
               ("108000", 0, 6000)], journal="AN", piece="AN-1")
    return cid


def _codes(conn, annee=2026):
    return [a.code for a in controles.controler(conn, annee)]


def test_06_revision_prospective_amortit_la_vnc_sur_la_duree_restante(conn):
    cid = _scenario_06(conn)
    r = amortissement.reviser_duree(conn, cid, 20, 2026)
    assert (r["cumul_effet"], r["vnc_effet"], r["dotation_effet"]) == \
        (6000, 6000, 400)
    d = amortissement.dotations_exercice(conn, 2026, a_comptabiliser=True)
    assert [x["dotation"] for x in d] == [400]            # 0 avant
    codes = _codes(conn)
    assert "AMORT_ANTERIEURS" not in codes                # bloquant avant
    assert "DUREE_ALLONGEE" not in codes
    assert "REVISION_DUREE" in codes                      # 39 B rappelé
    fiscal.cloturer(conn, 2026, forcer=True)
    assert _solde(conn, "281840") == -6400
    t = liasse.immobilisations_2033c(conn, 2026)["totaux"]
    assert (t["amort_debut"], t["dotation"], t["amort_fin"]) == \
        (6000, 400, 6400)


def test_06_l_exercice_suivant_garde_l_annuite_revisee(conn):
    cid = _scenario_06(conn)
    amortissement.reviser_duree(conn, cid, 20, 2026)
    assert amortissement.etat(12000, 20, "2021-01-01", 2027,
                              (2026, 6000, 10)) == (400, 6800, 5200)
    assert amortissement.etat(12000, 20, "2021-01-01", 2040,
                              (2026, 6000, 10)) == (400, 12000, 0)
    assert amortissement.etat(12000, 20, "2021-01-01", 2025,
                              (2026, 6000, 10)) == (1200, 6000, 6000)


def test_06_la_correction_d_erreur_garde_son_comportement(conn):
    """Sans révision déclarée, un changement de durée reste une correction :
    le plan se recalcule depuis l'origine et l'écart est signalé."""
    _scenario_06(conn)
    conn.execute("UPDATE composant SET duree_annees=20")
    conn.commit()
    assert amortissement.dotations_exercice(conn, 2026,
                                            a_comptabiliser=True) == []
    # L'écart est signalé — mais comme un excédent DÉJÀ DÉDUIT, sans remède
    # par 108000 qui le ferait déduire deux fois (audit holistique, H-04).
    codes = _codes(conn)
    assert "AMORT_EXCEDENT_DEDUIT" in codes
    assert "AMORT_ANTERIEURS" not in codes


def test_06_cession_apres_revision_au_prorata_revise(conn):
    cid = _scenario_06(conn)
    amortissement.reviser_duree(conn, cid, 20, 2026)
    r = cession.ceder_bien(conn, 1, "2026-06-30", 8000)
    assert r["dotation_complementaire"] == round(400 * 181 / 365, 2)
    assert _solde(conn, "281840") == 0


@pytest.mark.parametrize("annee_effet,motif", [(2025, "pas ouvert"),
                                                (2027, "pas ouvert")])
def test_06_revision_refusee_hors_exercice_ouvert(conn, annee_effet, motif):
    cid = _scenario_06(conn)
    with pytest.raises(ValueError, match=motif):
        amortissement.reviser_duree(conn, cid, 20, annee_effet)


def test_06_revision_par_la_page_immobilisations(conn, tmp_path,
                                                 monkeypatch):
    cid = _scenario_06(conn)
    monkeypatch.setenv("COMPTA_DB", str(tmp_path / "compta.db"))
    monkeypatch.setenv("COMPTA_DB_BAC_A_SABLE", str(tmp_path / "bac.db"))
    import app as app_mod
    importlib.reload(app_mod)
    monkeypatch.setattr(app_mod, "HERE", str(tmp_path))
    try:
        client = app_mod.app.test_client()
        page = client.get("/immobilisations?annee=2026").get_data(
            as_text=True)
        assert "Nouvelle estimation" in page
        r = client.post(f"/immobilisations/composant/{cid}/duree?annee=2026",
                        data={"duree_annees": "20", "motif": "estimation"})
        assert "ok=" in r.headers["Location"]
    finally:
        monkeypatch.delenv("COMPTA_DB")
        importlib.reload(app_mod)
    assert amortissement.revisions(conn)[cid][:2] == (2026, 6000)
