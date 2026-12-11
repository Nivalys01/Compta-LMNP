# Compta LMNP — Copyright © 2026 Sylvain FAURE et les contributeurs.
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Non-régression des constats de la passe U (fonctions comptables 8.54 à 8.59).

U-04 et U-05 : le verrou d'écriture se prenait APRÈS la lecture des
données qui autorisaient l'action. Chaque garde était juste isolément ;
c'est une validation intercalée par une autre connexion, entre la lecture
et le verrou, qui la rendait périmée.

Comme en passe T, un test séquentiel ne verrait rien. Ces tests
intercalent donc un appel métier réel sur une DEUXIÈME connexion à la
frontière exacte où l'ancien code avait déjà lu, puis laissent reprendre
l'appel initial — le protocole des preuves de l'audit.

U-02 et U-03 : supprimer un composant ne défaisait pas exactement ce qui
lui revenait — trop (l'acquisition d'un homonyme) ou pas assez (sa part
de la reprise des amortissements antérieurs).

U-01 : une échéance d'emprunt n'était reconnue à la duplication que par
son nombre de parts ; sans assurance, elle n'en a qu'une.

U-07 : un tableau d'emprunt vide ou absent faisait taire le contrôle des
intérêts au lieu de le signaler.

U-06 : l'assurance déjà générée pour un prêt faisait décocher, comme
doublon, l'échéance distincte d'un autre prêt du même bien.

Aucune donnée réelle : bases blanches, identités fictives, fichiers
temporaires.

Lancer :  pytest -q tests/test_passe_u.py
"""
import sqlite3
from datetime import date
from decimal import Decimal as D

import conftest  # noqa: F401  (insère la racine et modules/ dans sys.path)

import pytest

import controles
import echeancier
import emprunts
import init_db
import liasse
import operations
import recurrentes

DU, AU = date(2026, 1, 1), date(2026, 12, 31)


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


def _connexion(chemin):
    c = sqlite3.connect(chemin)
    c.execute("PRAGMA foreign_keys = ON")
    return c


@pytest.fixture()
def conn(chemin):
    c = _connexion(chemin)
    yield c
    c.close()


@pytest.fixture()
def autre(chemin):
    """La deuxième connexion : un autre onglet, un autre processus."""
    c = _connexion(chemin)
    yield c
    c.close()


def _pret(conn, **kw):
    d = dict(bien_id=1, preteur="Banque fictive", capital="1200", taux="12",
             nb_echeances=12, periodicite="mensuelle",
             date_deblocage="2025-12-15", date_premiere_echeance="2026-01-31",
             assurance="2.50")
    d.update(kw)
    return emprunts.creer(conn, **d)


def _generer(conn):
    a = emprunts.apercu(conn, DU, AU, aujourd_hui=AU)
    return emprunts.generer(conn, DU, AU,
                            {x.cle for x in a if x.cochee_par_defaut},
                            aujourd_hui=AU)


def _solde(conn, compte):
    return conn.execute("SELECT ROUND(COALESCE(SUM(debit-credit),0),2) "
                        "FROM ligne WHERE compte_num=?",
                        (compte,)).fetchone()[0]


def _compteurs(conn):
    return [conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in ("ecriture", "ligne", "operation", "echeance_generee")]


def _intercaler(monkeypatch, module, nom, geste):
    """Exécute `geste` une seule fois, juste avant `module.nom`."""
    original = getattr(module, nom)
    fait = []

    def enveloppe(*a, **kw):
        if not fait:
            fait.append(True)
            geste()
        return original(*a, **kw)
    monkeypatch.setattr(module, nom, enveloppe)


# ═══ U-04 — la source se lit sous le verrou de génération ══════════════

def test_u04_tableau_modifie_avant_le_verrou_genere_le_tableau_valide(
        conn, autre, monkeypatch):
    """A a construit ses échéances ; B change le taux et valide avant
    l'entrée dans le moteur. Ce qui est comptabilisé doit être le tableau
    ENREGISTRÉ (6 %), pas celui lu avant le verrou (12 %) : l'audit
    trouvait 79,42 € au lieu de 39,32 €."""
    eid = _pret(conn)
    a = emprunts.apercu(conn, DU, AU, aujourd_hui=AU)
    _intercaler(monkeypatch, echeancier, "generer",
                lambda: emprunts.modifier(autre, eid, taux="6"))
    emprunts.generer(conn, DU, AU, {x.cle for x in a if x.cochee_par_defaut},
                     aujourd_hui=AU)
    enregistre = sum(x.interets for x in emprunts.tableau(conn, eid))
    assert enregistre == D("39.32")
    assert D(str(_solde(conn, "661100"))) == enregistre
    assert _compteurs(conn) == [12, 36, 24, 12]


def test_u04_modele_suspendu_avant_le_verrou_ne_genere_rien(
        conn, autre, monkeypatch):
    """Contre-épreuve des récurrentes : un modèle suspendu par B après la
    lecture de A ne doit produire aucune charge."""
    mid = recurrentes.creer(conn, type="assurance", bien_id=1, montant=25,
                            periodicite="mensuelle", jour=31,
                            date_debut="2026-01-01")
    fin = date(2026, 1, 31)
    a = recurrentes.apercu(conn, DU, fin, aujourd_hui=AU)
    assert [x.statut for x in a] == [echeancier.A_GENERER]
    _intercaler(monkeypatch, echeancier, "generer",
                lambda: recurrentes.activer(autre, mid, False))
    r = recurrentes.generer(conn, DU, fin, {x.cle for x in a},
                            aujourd_hui=AU)
    assert r["creees"] == []
    assert len(r["non_generees"]) == 1
    assert _compteurs(conn) == [0, 0, 0, 0]


def test_u04_une_liste_deja_construite_reste_acceptee(conn):
    """Le moteur accepte toujours une liste : les appelants qui n'ont pas
    de source en base (tests, outils) ne changent pas."""
    _pret(conn)
    ech = emprunts.echeances(conn, DU, AU)
    r = echeancier.generer(conn, ech, {e.cle for e in ech}, aujourd_hui=AU)
    assert len(r["creees"]) == 12


# ═══ U-05 — le verrou se relit dans la transaction de suppression ══════

def test_u05_generation_concurrente_empeche_la_suppression(
        conn, autre, monkeypatch):
    """A passe le contrôle de verrou (rien de généré) ; B génère les douze
    échéances et valide ; A reprend. Le tableau justifie désormais des
    écritures : la suppression doit être refusée et rien perdu."""
    eid = _pret(conn)
    _intercaler(monkeypatch, emprunts, "_transaction",
                lambda: _generer(autre))
    with pytest.raises(ValueError, match="ne peut plus être supprimé"):
        emprunts.supprimer(conn, eid)
    assert conn.execute("SELECT COUNT(*) FROM emprunt").fetchone()[0] == 1
    assert len(emprunts.tableau(conn, eid)) == 12
    assert _compteurs(conn) == [12, 36, 24, 12]


def test_u05_suppression_nominale_toujours_possible(conn):
    eid = _pret(conn)
    emprunts.supprimer(conn, eid)
    assert conn.execute("SELECT COUNT(*) FROM emprunt").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM emprunt_ligne"
                        ).fetchone()[0] == 0


# ═══ Même défaut, autres gestes du tableau ═════════════════════════════
#
# Pas des constats de l'audit, mais la même forme : une garde lue avant
# `_transaction`. `_ecrire_tableau` protégeait déjà les rangs verrouillés ;
# ce qui restait exposé, c'était d'écraser une ligne de la banque saisie
# entre-temps par une autre connexion.

def test_modifier_ne_recalcule_pas_une_ligne_de_banque_saisie_entre_temps(
        conn, autre, monkeypatch):
    eid = _pret(conn)
    x = emprunts.tableau(conn, eid)[4]
    _intercaler(monkeypatch, emprunts, "_transaction",
                lambda: emprunts.remplacer_ligne(
                    autre, eid, 5, date_echeance=x.date.isoformat(),
                    capital=str(x.capital), interets="9.99",
                    assurance=str(x.assurance)))
    with pytest.raises(ValueError, match="lignes saisies ou importées"):
        emprunts.modifier(conn, eid, taux="6")
    cinq = emprunts.tableau(conn, eid)[4]
    assert (cinq.origine, cinq.interets) == ("saisie", D("9.99"))
    assert emprunts.emprunt(conn, eid)["taux"] == D("0.12")


def test_remplacer_ligne_n_ecrase_pas_une_autre_ligne_saisie_entre_temps(
        conn, autre, monkeypatch):
    """Ancien code : A recalculait la suite à partir du tableau lu avant le
    verrou, et effaçait la ligne 5 que B venait de saisir."""
    eid = _pret(conn)
    t = emprunts.tableau(conn, eid)
    x2, x5 = t[1], t[4]
    _intercaler(monkeypatch, emprunts, "_transaction",
                lambda: emprunts.remplacer_ligne(
                    autre, eid, 5, date_echeance=x5.date.isoformat(),
                    capital=str(x5.capital), interets="9.99",
                    assurance=str(x5.assurance)))
    try:
        emprunts.remplacer_ligne(conn, eid, 2,
                                 date_echeance=x2.date.isoformat(),
                                 capital=str(x2.capital), interets="11",
                                 assurance=str(x2.assurance))
    except ValueError:
        pass                     # refus explicite : acceptable aussi
    cinq = emprunts.tableau(conn, eid)[4]
    assert (cinq.origine, cinq.interets) == ("saisie", D("9.99"))


# ═══ U-02 — une fiche en double ne contre-passe pas l'acquisition ══════

def _composant(conn, nom="Mobilier fictif", acquisition=True,
               compte_amort="281840"):
    cid = conn.execute(
        "INSERT INTO composant(bien_id,libelle,valeur_brute,duree_annees,"
        "date_mise_service,compte_immo,compte_amort,amortissable) "
        "VALUES (1,?,1200,10,'2021-01-01','218400',?,1)",
        (nom, compte_amort)).lastrowid
    conn.commit()
    if acquisition:
        operations.saisir_acquisition(conn, compte_immo="218400",
                                      montant=1200,
                                      date_operation="2026-01-01",
                                      libelle=nom)
    return cid


def _bilan(conn):
    b = liasse.bilan_2033a(conn, 2026)
    t = liasse.immobilisations_2033c(conn, 2026)["totaux"]
    return (b["immo_corporelles_brut_028"], abs(b["amortissements_030"]),
            t["brut_fin"])


def test_u02_supprimer_le_doublon_sans_ecriture_garde_l_acquisition(conn):
    """Scénario de l'audit : une fiche valable avec son acquisition, une
    seconde identique saisie par erreur SANS écriture. Supprimer la
    seconde ne doit rien contre-passer."""
    _composant(conn)
    doublon = _composant(conn, acquisition=False)
    r = operations.supprimer_composant(conn, doublon)
    assert r["ecriture_annulation"] is None
    assert _solde(conn, "218400") == 1200
    assert conn.execute("SELECT COUNT(*) FROM composant").fetchone()[0] == 1
    brut_bilan, _, brut_2033c = _bilan(conn)
    assert brut_bilan == brut_2033c == 1200


def test_u02_le_dernier_homonyme_contrepasse_bien_l_acquisition(conn):
    """Contre-épreuve : une fois le doublon retiré, supprimer la fiche
    restante contre-passe l'unique acquisition."""
    a = _composant(conn)
    b = _composant(conn, acquisition=False)
    operations.supprimer_composant(conn, b)
    assert operations.supprimer_composant(conn, a)["ecriture_annulation"]
    assert _solde(conn, "218400") == 0


# ═══ U-03 — la reprise d'amortissements suit le composant supprimé ═════

def test_u03_supprimer_apres_reprise_remet_brut_et_amortissements_a_zero(
        conn):
    """Scénario de l'audit : acquisition, reprise de 600 €, suppression.
    L'actif net passait à −600 € sans aucune anomalie."""
    cid = _composant(conn)
    assert operations.reprendre_amortissements_anterieurs(
        conn, 2026)["total"] == 600
    r = operations.supprimer_composant(conn, cid)
    assert r["reprise_annulee"] == 600
    assert "reprise des amortissements" in operations.message_suppression(r)
    assert _solde(conn, "281840") == 0
    assert _solde(conn, "218400") == 0
    assert _bilan(conn) == (0, 0, 0)
    assert operations.amortissements_anterieurs_manquants(
        conn, 2026)["total"] == 0
    assert [a.code for a in controles.controler(conn, 2026)
            if a.code == "AMORT_ANTERIEURS"] == []


def test_u03_seule_la_part_du_composant_supprime_est_contrepassee(conn):
    """Deux composants sur le même compte 28, une reprise commune de
    1 200 € : supprimer l'un ne défait que ses 600 €."""
    _composant(conn, "Mobilier fictif A")
    b = _composant(conn, "Mobilier fictif B")
    operations.reprendre_amortissements_anterieurs(conn, 2026)
    assert _solde(conn, "281840") == -1200
    operations.supprimer_composant(conn, b)
    assert _solde(conn, "281840") == -600
    assert operations.amortissements_anterieurs_manquants(
        conn, 2026)["total"] == 0


def test_u03_un_compte_28_sans_composant_reste_visible_et_corrigeable(conn):
    """Filet de sécurité : sans acquisition à contre-passer (fiche venue
    des à-nouveaux), la reprise reste — mais le contrôle la voit désormais,
    et la reprise la débite. Avant : aucun contrôle, aucune correction."""
    cid = _composant(conn, acquisition=False)
    operations.reprendre_amortissements_anterieurs(conn, 2026)
    assert operations.supprimer_composant(conn, cid)["reprise_annulee"] == 0
    m = operations.amortissements_anterieurs_manquants(conn, 2026)
    assert m["par_compte"] == {"281840": -600}
    [a] = [a for a in controles.controler(conn, 2026)
           if a.code == "AMORT_ANTERIEURS"]
    assert "excèdent le plan" in a.message
    operations.reprendre_amortissements_anterieurs(conn, 2026)
    assert _solde(conn, "281840") == 0
    assert operations.amortissements_anterieurs_manquants(
        conn, 2026)["par_compte"] == {}


def test_u03_un_dossier_sans_composants_n_est_pas_signale(conn):
    """Un dossier tenu en comptes seulement (rejeu de FEC) porte des 28
    sans aucun composant : ce n'est pas un reliquat de suppression."""
    import ecritures
    ecritures.inserer(conn, journal="AN", annee=2026, date="2026-01-01",
                      libelle="Ouverture fictive", piece_ref="AN-FICTIF",
                      lignes=[("281840", 0, 900), ("108000", 900, 0)])
    assert operations.amortissements_anterieurs_manquants(
        conn, 2026)["par_compte"] == {}


# ═══ U-01 — une échéance d'emprunt ne se duplique pas, même à une part ═

def test_u01_echeance_sans_assurance_ne_se_duplique_pas(conn):
    _pret(conn, assurance="0")
    a = emprunts.apercu(conn, DU, date(2026, 1, 31), aujourd_hui=AU)
    emprunts.generer(conn, DU, date(2026, 1, 31), {x.cle for x in a},
                     aujourd_hui=AU)
    [oid] = [r[0] for r in conn.execute("SELECT id FROM operation")]
    with pytest.raises(ValueError, match="ne se duplique pas"):
        operations.dupliquer(conn, oid)
    assert _compteurs(conn) == [1, 2, 1, 1]
    assert _solde(conn, "661100") == 12


def test_u01_une_operation_ordinaire_se_duplique_toujours(conn):
    r = operations.saisir(conn, type="interets_emprunt", montant=12,
                          date_operation="2026-01-31", bien_id=1)
    conn.commit()
    operations.dupliquer(conn, r["operation_id"])
    assert _solde(conn, "661100") == 24


# ═══ U-07 — un tableau perdu ne fait pas taire le contrôle ═════════════

@pytest.mark.parametrize("panne", ["DELETE FROM emprunt_ligne",
                                   "DROP TABLE emprunt_ligne"])
def test_u07_tableau_vide_ou_absent_bloque_explicitement(conn, panne):
    _pret(conn)
    avant = [a.code for a in controles.controler(conn, 2026)]
    assert "EMPRUNT_INTERETS" in avant
    conn.execute(panne)
    conn.commit()
    anos = [a for a in controles.controler(conn, 2026)
            if a.code.startswith("EMPRUNT")
            or a.code == "CONTROLE_IMPOSSIBLE"]
    assert [(a.code, a.niveau) for a in anos] == [
        ("EMPRUNT_TABLEAU_ABSENT", controles.BLOQUANT)]
    assert "Banque fictive" in anos[0].message


def test_u07_base_sans_fonction_emprunt_reste_muette(conn):
    """Une base antérieure aux emprunts n'a rien perdu : pas d'alerte."""
    conn.execute("DROP TABLE emprunt_ligne")
    conn.execute("DROP TABLE emprunt")
    conn.commit()
    assert emprunts.tableaux_indisponibles(conn) == []
    assert [a.code for a in controles.controler(conn, 2026)
            if a.code.startswith("EMPRUNT")] == []


# ═══ U-06 — l'échéance d'un autre prêt n'est pas un doublon ════════════

def _generer_janvier(conn, eid):
    fin = date(2026, 1, 31)
    a = emprunts.apercu(conn, DU, fin, aujourd_hui=AU, emprunt_ids={eid})
    emprunts.generer(conn, DU, fin, {x.cle for x in a if x.cochee_par_defaut},
                     aujourd_hui=AU, emprunt_ids={eid})
    return a


def test_u06_assurance_d_un_autre_emprunt_n_est_pas_un_doublon(conn):
    premier = _pret(conn)
    second = _pret(conn, capital="2400", preteur="Autre banque fictive")
    _generer_janvier(conn, premier)
    [ligne] = _generer_janvier(conn, second)
    assert ligne.doublons == []
    assert ligne.cochee_par_defaut
    assert _solde(conn, "661100") == 12 + 24
    assert _solde(conn, "616110") == 2.5 + 2.5


def test_u06_la_meme_charge_saisie_a_la_main_reste_soupconnee(conn):
    """Le soupçon tient toujours pour une opération sans origine connue."""
    import operations
    eid = _pret(conn)
    operations.saisir(conn, type="assurance_emprunteur", montant=2.50,
                      date_operation="2026-01-31", bien_id=1)
    conn.commit()
    [ligne] = emprunts.apercu(conn, DU, date(2026, 1, 31), aujourd_hui=AU,
                              emprunt_ids={eid})
    assert len(ligne.doublons) == 1
    assert not ligne.cochee_par_defaut
