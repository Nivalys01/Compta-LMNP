# Compta LMNP — Copyright © 2026 Sylvain FAURE et les contributeurs.
# SPDX-License-Identifier: AGPL-3.0-or-later

"""
Moteur de contrôles de cohérence — amorce.

Pendant « mou » du validateur FEC (qui, lui, est binaire et structurel) : ici on
produit des AVERTISSEMENTS à relever avant de figer la liasse, reproduisant la
logique des « Observations » des acteurs payants actuels. Trois niveaux : BLOQUANT, AVERTISSEMENT,
INFO.

Cette première salve couvre les familles directement observées dans tes liasses :
doublons, articles « Autres » à requalifier, dépenses immobilisables, complétude
des loyers, sens comptable, et équilibre par écriture.
"""
from __future__ import annotations
import sqlite3

import gabarits as _g
import amortissement
import fiscal
import parametres
import plan_immo
from collections import defaultdict
from dataclasses import dataclass


BLOQUANT = "BLOQUANT"
AVERTISSEMENT = "AVERTISSEMENT"
INFO = "INFO"


@dataclass
class Anomalie:
    niveau: str
    code: str
    message: str


# --- Contrôles individuels --------------------------------------------------

def _non_verifie(controle: str, objet: str, exc: Exception) -> Anomalie:
    """Une vérification qui n'a pas pu se faire pour UN objet d'un contrôle.

    Les contrôles qui parcourent plusieurs comptes ou composants rendaient
    `continue` sur une erreur de calcul : l'objet en échec disparaissait du
    rapport, et son silence se lisait « rien à signaler » (audit holistique
    H-14, classe D). L'échec est désormais une anomalie BLOQUANTE qui le
    nomme, sans priver les autres objets de leur verdict.
    """
    return Anomalie(BLOQUANT, "CONTROLE_IMPOSSIBLE",
        f"Le contrôle « {controle} » n'a pas pu être exécuté pour {objet} "
        f"({type(exc).__name__} : {exc}). Ce qu'il vérifie n'est donc PAS "
        "vérifié — ne clôturez pas sans avoir compris pourquoi.")


def c_equilibre_ecritures(conn, annee) -> list[Anomalie]:
    """BLOQUANT — toute écriture doit être équilibrée."""
    rows = conn.execute(
        "SELECT e.ecriture_num, ROUND(SUM(l.debit),2), ROUND(SUM(l.credit),2) "
        "FROM ligne l JOIN ecriture e ON e.id=l.ecriture_id "
        "WHERE e.exercice_annee=? GROUP BY e.ecriture_num", (annee,)
    ).fetchall()
    out = []
    for num, d, c in rows:
        if abs((d or 0) - (c or 0)) > 0.005:
            out.append(Anomalie(BLOQUANT, "EQUILIBRE",
                                f"Écriture {num} déséquilibrée : {d:.2f} ≠ {c:.2f}."))
    return out


def c_numerotation_fec(conn, annee) -> list[Anomalie]:
    """BLOQUANT — numérotation continue et aucune écriture sans ligne.

    La numérotation du FEC est celle que ce logiciel PRODUIT : elle lui
    appartient, et il peut donc en exiger la continuité stricte — ce qu'un
    validateur ne peut pas faire sur un fichier externe, où un trou peut
    s'expliquer par la validation d'un brouillard.

    Une écriture sans ligne compte comme un trou : elle occupe un numéro et
    ne produira aucune ligne dans le fichier remis.
    """
    nums = [n for (n,) in conn.execute(
        "SELECT ecriture_num FROM ecriture WHERE exercice_annee=? "
        "ORDER BY ecriture_num", (annee,))]
    out = []
    if nums:
        manquants = sorted(set(range(min(nums), max(nums) + 1)) - set(nums))
        if manquants:
            out.append(Anomalie(BLOQUANT, "NUMEROTATION",
                                "Numérotation des écritures non continue : "
                                f"n° {', '.join(map(str, manquants))} "
                                "manquant(s) dans l'exercice."))
    vides = [n for (n,) in conn.execute(
        "SELECT e.ecriture_num FROM ecriture e "
        "LEFT JOIN ligne l ON l.ecriture_id = e.id "
        "WHERE e.exercice_annee=? AND l.id IS NULL "
        "ORDER BY e.ecriture_num", (annee,))]
    if vides:
        out.append(Anomalie(BLOQUANT, "ECRITURE_VIDE",
                            "Écriture(s) sans aucune ligne : "
                            f"n° {', '.join(map(str, vides))}."))
    orphelines = [c for (c,) in conn.execute(
        "SELECT DISTINCT l.compte_num FROM ligne l "
        "JOIN ecriture e ON e.id = l.ecriture_id "
        "LEFT JOIN compte c ON c.numero = l.compte_num "
        "WHERE e.exercice_annee=? AND c.numero IS NULL", (annee,))]
    if orphelines:
        out.append(Anomalie(BLOQUANT, "COMPTE_ABSENT",
                            "Compte(s) utilisé(s) mais absent(s) du plan : "
                            f"{', '.join(map(str, orphelines))}. Le FEC ne "
                            "pourrait pas en donner le libellé."))
    return out


def c_doublons(conn, annee) -> list[Anomalie]:
    """AVERTISSEMENT — opérations de même type, même période, même montant."""
    # Le groupement ignorait le BIEN et le TIERS : deux logements loués au
    # même prix — deux studios identiques, le cas le plus banal d'un
    # investisseur — étaient signalés comme un doublon chaque mois. Deux
    # opérations ne sont soupçonnables que si elles portent sur le même
    # bien et le même tiers.
    rows = conn.execute(
        "SELECT type, periode, ROUND(montant,2), COUNT(*), "
        "       COALESCE(bien_id,0), COALESCE(tiers,'') "
        "FROM operation WHERE COALESCE(annulee,0)=0 AND exercice_annee=? "
        "GROUP BY type, periode, ROUND(montant,2), COALESCE(bien_id,0), "
        "         COALESCE(tiers,'') HAVING COUNT(*) > 1", (annee,)
    ).fetchall()
    libelles = dict(conn.execute("SELECT id, libelle FROM bien"))
    out = []
    for t, per, m, n, bien_id, tiers in rows:
        ou = f" sur « {libelles[bien_id]} »" if bien_id in libelles else ""
        qui = f", tiers « {tiers} »" if tiers else ""
        out.append(Anomalie(AVERTISSEMENT, "DOUBLON",
                   f"Doublon potentiel : {n}× '{t}' pour {per} à "
                   f"{m:.2f} €{ou}{qui}."))
    return out


def c_autres_a_requalifier(conn, annee) -> list[Anomalie]:
    """AVERTISSEMENT — opérations tombées dans un compte 'fourre-tout'."""

    types = [t for t, g in _g.tous(conn).items() if g.get("requalifier")]
    if not types:
        return []
    ph = ",".join("?" * len(types))
    rows = conn.execute(
        f"SELECT id, periode, montant, libelle FROM operation "
        f"WHERE exercice_annee=? AND type IN ({ph})", (annee, *types)
    ).fetchall()
    return [Anomalie(AVERTISSEMENT, "REQUALIFIER",
                     f"Article « Autres » à valider (op. {oid}, {per}, {m:.2f} €) : "
                     f"« {lib} » — à reclasser dans un compte dédié.")
            for oid, per, m, lib in rows]


def c_depense_immobilisable(conn, annee) -> list[Anomalie]:
    """AVERTISSEMENT — charge unitaire au-dessus du seuil d'immobilisation.
    Le seuil est une RÈGLE FISCALE VERSIONNÉE (menu Réglementation) : chaque
    exercice est contrôlé avec la valeur en vigueur à son millésime."""

    seuil_regle = parametres.valeur(conn, "seuil_immobilisation", annee, defaut=500.0)
    out = []
    for t, g in _g.tous(conn).items():
        if "seuil_immo" not in g:
            continue
        seuil = seuil_regle
        # `COALESCE(annulee,0)=0` : une opération contre-passée n'existe
        # plus comptablement, et l'alerte qui continue de la viser apprend
        # à l'utilisateur à ignorer les suivantes. Trois contrôles
        # l'oubliaient encore — celui-ci, le doublon annuel, et la seconde
        # requête des loyers atypiques, dont la première excluait pourtant
        # bien les annulations.
        rows = conn.execute(
            "SELECT id, periode, montant FROM operation "
            "WHERE exercice_annee=? AND type=? AND montant > ? "
            "AND COALESCE(annulee,0)=0", (annee, t, seuil)
        ).fetchall()
        out += [Anomalie(AVERTISSEMENT, "IMMOBILISABLE",
                         f"Dépense potentiellement immobilisable (op. {oid}, {per}) : "
                         f"{m:.2f} € > seuil {seuil:.0f} € — charge ou immobilisation ?")
                for oid, per, m in rows]
    return out


def types_de_loyer(conn) -> list[str]:
    """Les gabarits qui portent un LOYER, quel que soit leur nom.

    Les contrôles de complétude et d'écart cherchaient le type écrit en
    dur, `'loyer'`. Un gabarit personnalisé créé par l'utilisateur — même
    compte, même nature, même périodicité — sortait donc de leur couverture
    sans que rien ne l'annonce : une erreur de saisie de 720 € sur un loyer
    n'était plus signalée, alors que les recettes étaient bien
    comptabilisées.

    La périodicité seule ne suffit pas à reconnaître un loyer : une
    provision pour charges est mensuelle elle aussi. On retient donc les
    gabarits de PRODUIT, mensuels, dont le compte est celui des loyers —
    et le type standard, qui fait foi.
    """
    types = {"loyer"}
    compte_loyer = (_g.tous(conn).get("loyer") or {}).get("compte")
    for cle, g in _g.tous(conn).items():
        if (g.get("nature") == "produit" and g.get("periodicite") == "mensuel"
                and compte_loyer and g.get("compte") == compte_loyer):
            types.add(cle)
    return sorted(types)


def _mois_de_l_exercice(conn, annee) -> list[str]:
    """Les mois réellement couverts par l'exercice.

    Douze mois étaient attendus quelle que soit sa durée. Un bien acquis en
    novembre donnait donc dix « loyers manquants » pour des mois antérieurs
    à l'ouverture de l'exercice — des mois où l'activité n'existait pas.
    """
    row = conn.execute("SELECT date_debut, date_fin FROM exercice WHERE annee=?",
                       (annee,)).fetchone()
    premier, dernier = 1, 12
    if row and row[0] and row[1]:
        try:
            premier = max(1, int(str(row[0])[5:7]))
            dernier = min(12, int(str(row[1])[5:7]))
        except ValueError:
            premier, dernier = 1, 12
    return [f"{annee}-{m:02d}" for m in range(premier, dernier + 1)]


def _mois_de_detention(conn, bien_id, annee) -> set[str]:
    """Mois de l'exercice pendant lesquels le bien est DÉTENU : de son
    acquisition (ou, à défaut, de sa première mise en service) à sa cession.
    Un loyer était réclamé avant l'acquisition et après la vente (constats
    C-12 / H-35)."""
    mois = set(_mois_de_l_exercice(conn, annee))
    b = conn.execute("SELECT * FROM bien WHERE id=?", (bien_id,)).fetchone()
    cles = b.keys() if hasattr(b, "keys") else []
    debut = (b["date_acquisition"] if "date_acquisition" in cles else None)
    if not debut:
        r = conn.execute("SELECT MIN(date_mise_service) FROM composant "
                         "WHERE bien_id=?", (bien_id,)).fetchone()
        debut = r[0] if r else None
    fin = b["date_cession"] if "date_cession" in cles else None
    return {m for m in mois
            if (not debut or m >= str(debut)[:7])
            and (not fin or m <= str(fin)[:7])}


def c_completude_loyers(conn, annee) -> list[Anomalie]:
    """AVERTISSEMENT — un loyer mensuel attendu par mois de DÉTENTION, BIEN
    PAR BIEN ; signale les mois manquants.

    Le contrôle se tenait au niveau du dossier : avec deux logements, le
    loyer de l'un masquait l'absence de celui de l'autre (constat H-35)."""
    types = types_de_loyer(conn)
    ph = ",".join("?" * len(types))
    par_bien: dict = {}
    for bien_id, periode in conn.execute(
            f"SELECT bien_id, periode FROM operation WHERE COALESCE(annulee,0)=0 "
            f"AND exercice_annee=? AND type IN ({ph})", (annee, *types)):
        if periode:
            par_bien.setdefault(bien_id, set()).add(periode)
    if not par_bien:
        return []   # aucune saisie de loyer encore : on ne signale rien
    sans_bien = par_bien.pop(None, set())
    ancien = conn.row_factory
    conn.row_factory = sqlite3.Row
    try:
        biens = conn.execute("SELECT id, libelle FROM bien ORDER BY id"
                             ).fetchall()
        out = []
        for b in biens:
            presents = par_bien.get(b["id"], set()) | sans_bien
            if not presents:
                continue                      # aucun loyer saisi pour ce bien
            manquants = sorted(_mois_de_detention(conn, b["id"], annee)
                               - presents)
            if manquants:
                quoi = (f" — {b['libelle']}" if len(biens) > 1 else "")
                out.append(Anomalie(AVERTISSEMENT, "LOYER_MANQUANT",
                    f"Loyers manquants ({len(manquants)} mois){quoi} : "
                    f"{', '.join(manquants)}."))
        return out
    finally:
        conn.row_factory = ancien


def c_sens_comptable(conn, annee) -> list[Anomalie]:
    """AVERTISSEMENT — charge au crédit ou produit au débit (hors annulation)."""
    rows = conn.execute(
        "SELECT e.ecriture_num, l.compte_num, c.classe, l.debit, l.credit "
        "FROM ligne l JOIN ecriture e ON e.id=l.ecriture_id "
        "JOIN compte c ON c.numero=l.compte_num "
        "WHERE e.exercice_annee=? AND e.journal_code='BQ'", (annee,)
    ).fetchall()
    out = []
    for num, compte, classe, d, cr in rows:
        if classe == 6 and (cr or 0) > 0.005:
            out.append(Anomalie(AVERTISSEMENT, "SENS",
                                f"Écriture {num} : charge {compte} au crédit ({cr:.2f}) — annulation ?"))
        if classe == 7 and (d or 0) > 0.005:
            out.append(Anomalie(AVERTISSEMENT, "SENS",
                                f"Écriture {num} : produit {compte} au débit ({d:.2f}) — annulation ?"))
    return out


# --- Seconde salve : structurels bloquants ----------------------------------

def c_dates_hors_exercice(conn, annee) -> list[Anomalie]:
    """BLOQUANT — écriture datée hors des bornes de l'exercice (FEC invalide)."""
    ex = conn.execute("SELECT date_debut, date_fin FROM exercice WHERE annee=?",
                      (annee,)).fetchone()
    if not ex:
        return []
    rows = conn.execute(
        "SELECT ecriture_num, ecriture_date FROM ecriture "
        "WHERE exercice_annee=? AND (ecriture_date < ? OR ecriture_date > ?)",
        (annee, ex[0], ex[1])).fetchall()
    return [Anomalie(BLOQUANT, "DATE_HORS_EXERCICE",
                     f"Écriture {num} datée du {d}, hors exercice "
                     f"[{ex[0]} → {ex[1]}].") for num, d in rows]


def c_compte_attente(conn, annee) -> list[Anomalie]:
    """BLOQUANT — un compte d'attente encore mouvementé : à apurer avant
    clôture, sinon le bilan est faux.

    Deux corrections de la passe M, et la seconde est la plus instructive.

    1. Le compte était désigné par égalité avec `472000`. Un cabinet
       numérote en 4720000, et la reprise d'un FEC crée ce compte tel quel :
       800 € non classés pouvaient alors être figés sans aucun signal. Toute
       la racine 47 est un compte d'attente, subdivisions comprises.

    2. Le solde était sommé algébriquement, et deux flux opposés ENCORE EN
       ATTENTE — un encaissement et un décaissement de 800 € qu'on n'a pas
       eu le temps d'identifier — donnent un solde nul. Le contrôle
       concluait « apuré », et 800 € de recette potentielle étaient figés
       sans décision.

       Mais le mouvement du compte ne peut pas servir de signal : un compte
       d'attente correctement APURÉ porte justement, par construction,
       l'écriture d'origine et sa reclassification — soit un aller-retour
       de montants égaux pour un solde nul. Le dossier de référence en
       compte 287 847,78 €, tous régulièrement reclassés. C'est donc du
       côté des OPÉRATIONS qu'il faut regarder : celles dont le gabarit dit
       encore « à identifier » n'ont pas reçu de décision, quel que soit
       l'état du compte.
    """
    solde = conn.execute(
        "SELECT ROUND(SUM(l.debit - l.credit),2) FROM ligne l "
        "JOIN ecriture e ON e.id=l.ecriture_id "
        "WHERE e.exercice_annee=? AND l.compte_num LIKE '47%'", (annee,)
    ).fetchone()[0] or 0.0
    if abs(solde) > 0.005:
        return [Anomalie(BLOQUANT, "COMPTE_ATTENTE",
                         f"Compte d'attente (47) non soldé : {solde:.2f} € — "
                         "reclasser avant la clôture.")]
    attente = [t for t, g in _g.tous(conn).items()
               if str(g.get("compte", "")).startswith("47")]
    if not attente:
        return []
    ph = ",".join("?" * len(attente))
    rows = conn.execute(
        f"SELECT COUNT(*), ROUND(COALESCE(SUM(montant),0),2) FROM operation "
        f"WHERE exercice_annee=? AND COALESCE(annulee,0)=0 "
        f"AND type IN ({ph})", (annee, *attente)).fetchone()
    if rows and rows[0]:
        return [Anomalie(BLOQUANT, "COMPTE_ATTENTE",
                f"{rows[0]} opération(s) encore « à identifier » "
                f"({rows[1]:.2f} €) : leur compte d'attente est soldé, mais "
                "un solde nul n'est pas un apurement — deux flux opposés "
                "jamais reclassés se compensent tout aussi bien. Donnez à "
                "chacune sa vraie nature avant de clôturer : tant qu'elles "
                "sont en attente, leur effet sur le résultat reste inconnu.")]
    return []


def c_montants_invalides(conn, annee) -> list[Anomalie]:
    """BLOQUANT — opération à montant nul ou négatif (import corrompu)."""
    rows = conn.execute(
        "SELECT id, type, montant FROM operation "
        "WHERE exercice_annee=? AND montant <= 0", (annee,)).fetchall()
    return [Anomalie(BLOQUANT, "MONTANT_INVALIDE",
                     f"Opération {oid} ({t}) : montant {m:.2f} € ≤ 0.")
            for oid, t, m in rows]


# --- Seconde salve : plausibilité et périodicité -----------------------------

def c_duree_allongee(conn, annee) -> list[Anomalie]:
    """
    AVERTISSEMENT — le cumul comptabilisé dépasse le plan théorique, signe
    d'une durée d'amortissement ALLONGÉE après coup.

    L'article 39 B du CGI impose un amortissement minimum : à la clôture de
    chaque exercice, la somme des amortissements pratiqués depuis la mise
    en service ne peut être inférieure au cumul linéaire calculé sur la
    durée retenue à l'origine. Allonger la durée réduit l'annuité, fait
    décrocher le cumul de ce minimum, et l'écart constitue un
    amortissement IRRÉGULIÈREMENT DIFFÉRÉ — définitivement perdu, à la
    différence du report de l'article 39 C.

    Une exception mérite d'être connue, et le message la rappelle : si la
    durée avait été RÉDUITE auparavant pour un motif particulier
    (obsolescence prévue, sinistre) et que ce motif a disparu, revenir à
    une durée plus longue est légitime. Le logiciel ne peut pas trancher —
    il signale.

    Le logiciel ne conservant pas la durée d'origine, l'allongement se
    déduit de sa SIGNATURE : le cumul réellement en compte dépasse ce que
    le plan actuel prévoyait à l'ouverture de l'exercice.
    """
    import actifs
    import amortissement as _am
    out = []
    # Le raisonnement se tient par COMPTE d'amortissement : c'est lui qui
    # est observable, et plusieurs composants peuvent le partager. On
    # compare donc le cumul du compte à la somme des cumuls prévus par les
    # composants qui l'alimentent — comparer composant par composant
    # accuserait chacun du cumul de tous. Seuls comptent les composants
    # DÉTENUS à l'ouverture (accès unique, audit holistique classe B).
    groupes: dict[str, list] = {}
    for c in actifs.composants_detenus(conn, actifs.ouverture(annee),
                                       amortissables=True):
        cid, lib, vb, duree, dms, c_amort = (
            c["id"], c["libelle"], c["valeur_brute"], c["duree_annees"],
            c["date_mise_service"], c["compte_amort"])
        if not duree or not c_amort:
            continue
        groupes.setdefault(c_amort, []).append(
            (lib, vb, duree, dms, _am.revisions(conn).get(cid)))
    for c_amort, membres in groupes.items():
        # Le cumul à l'OUVERTURE de l'exercice : celui de la clôture
        # comprendrait la dotation de l'année, et tout exercice doté
        # paraîtrait alors avoir vu sa durée allongée.
        deja = _am.cumul_ouverture(conn, c_amort, annee)
        if deja is None:                 # lecture impossible : indécidable
            continue
        lib = " / ".join(x[0] for x in membres)
        vb = sum(float(x[1]) for x in membres)
        try:
            cumul_prevu = round(sum(_am.etat(x[1], x[2], x[3], annee - 1, x[4])[1]
                                    for x in membres), 2)
        except Exception as exc:         # noqa: BLE001
            out.append(_non_verifie("c_duree_allongee", f"« {lib} »", exc))
            continue
        ecart = round(deja - cumul_prevu, 2)
        if ecart <= max(1.0, 0.01 * float(vb)):
            continue
        out.append(Anomalie(AVERTISSEMENT, "DUREE_ALLONGEE",
            f"« {lib} » : {deja:.2f} € d'amortissements sont comptabilisés, "
            f"alors que le plan actuel n'en prévoyait que {cumul_prevu:.2f} € "
            f"à l'ouverture de {annee} ({ecart:+.2f} €). La durée a "
            "probablement été ALLONGÉE après coup. L'article 39 B du CGI "
            "impose un amortissement minimum linéaire calculé sur la durée "
            "retenue à l'origine : allonger la durée fait décrocher le "
            "cumul de ce minimum, et l'écart est définitivement perdu — il "
            "ne se reporte pas, à la différence de l'article 39 C. "
            "L'allongement n'est admis que s'il ramène à la durée normale "
            "une durée précédemment RÉDUITE pour un motif particulier "
            "(obsolescence prévue, sinistre) désormais disparu. Sinon, "
            "revenez à la durée d'origine."))
    return out


def c_retraitement_manuel_majore_le_plafond(conn, annee, *,
                                           manuel_saisi=None) -> list[Anomalie]:
    """
    AVERTISSEMENT — un retraitement saisi à la main majore le plafond 39 C.

    Un retraitement positif neutralise une charge comptabilisée mais non
    déductible ; quand cette charge est AFFÉRENTE AU BIEN — le fonds de
    travaux ALUR, cas d'école —, le plafond d'amortissement déductible est
    légitimement majoré d'autant, et c'est ce que montrent les liasses
    réelles qui servent d'étalon au projet.

    Mais le logiciel ne peut pas savoir si la charge retraitée est
    afférente au bien. Si elle ne l'est pas — honoraires comptables, CFE,
    que le calcul du plafond exclut justement —, la majoration est
    indue et fait déduire plus d'amortissement que l'article 39 C ne
    l'autorise. Signalé plutôt que deviné.
    """
    # Ni `except` local ni liste vide : une lecture ou un calcul en échec
    # remonte à `controler()`, qui le dit (H-14). La table `cloture_fiscale`
    # fait partie du schéma complet depuis le palier 12 (H-17).
    import fiscal as _fiscal
    r = conn.execute(
        "SELECT COALESCE(retraitements, 0) FROM cloture_fiscale "
        "WHERE exercice_annee=?", (annee,)).fetchone()
    total = float(r[0]) if r else 0.0
    auto = round(_fiscal.retraitement_automatique(conn, annee), 2)
    # `manuel_saisi` : le montant EN COURS DE SOUMISSION, que la table
    # `cloture_fiscale` ne contient pas encore. Le contrôle ne lisait que
    # les retraitements DÉJÀ ENREGISTRÉS : il ne pouvait donc parler
    # qu'après la clôture, sur un exercice déjà figé — l'avertissement
    # arrivait une fois l'effet produit. La clôture le consulte maintenant
    # avec la valeur soumise, avant de figer quoi que ce soit.
    if manuel_saisi is not None:
        manuel = round(float(manuel_saisi), 2)
    else:
        if total <= 0.5:
            return []
        manuel = round(total - auto, 2)
    if manuel <= 0.5:
        return []
    return [Anomalie(AVERTISSEMENT, "RETRAITEMENT_MANUEL_PLAFOND",
            f"{manuel:.2f} € de retraitement ont été saisis à la main, en "
            f"plus des {auto:.2f} € réintégrés automatiquement. Ce montant "
            "majore aussi le PLAFOND d'amortissement déductible (art. 39 C) "
            "— ce qui est correct si la charge retraitée est afférente au "
            "bien loué (fonds de travaux ALUR), mais indu s'il s'agit d'une "
            "charge de structure (honoraires comptables, CFE). Vérifiez ce "
            "point : dans le second cas, vous déduiriez plus "
            "d'amortissement que la loi ne l'autorise.")]


def c_regles_retablies(conn, annee) -> list[Anomalie]:
    """AVERTISSEMENT — des règles fiscales ont été recréées à leur valeur
    livrée après avoir disparu de la configuration.

    Le logiciel ressème ses cinq règles dès qu'une clé manque. C'est le
    bon comportement à la première ouverture ; c'en est un mauvais après
    une perte, car la valeur rétablie n'est pas nécessairement celle qui
    s'appliquait — un seuil d'immobilisation abaissé à 300 € revenait à
    500 €, et l'avertissement sur une dépense de 400 € disparaissait avec
    lui. La valeur perdue n'est pas récupérable ; le seul service honnête
    est de dire qu'elle l'a été.
    """
    del annee
    retablies = parametres.regles_retablies(conn)
    if not retablies:
        return []
    noms = ", ".join(parametres.LIBELLES.get(c, c) for c in retablies)
    return [Anomalie(AVERTISSEMENT, "REGLE_RETABLIE",
            f"Règle(s) fiscale(s) recréée(s) à leur valeur livrée : {noms}. "
            "Elles avaient disparu de la configuration, et le logiciel les a "
            "réinsérées avec leur valeur d'origine — qui n'est pas forcément "
            "celle que vous aviez enregistrée. Vérifiez-les dans le menu "
            "« Réglementation » avant de clôturer.")]


def c_ventilation_39c_incomplete(conn, annee) -> list[Anomalie]:
    """AVERTISSEMENT — le stock 39 C d'ouverture n'a pas de ventilation par
    bien, ou celle-ci ne provient pas du même exercice que lui.

    Le suivi par bien décide qui emporte quoi lors d'une cession : une part
    attribuée par défaut sort ensuite définitivement avec un bien qui ne
    l'a jamais produite. Deux situations le provoquaient en silence :

      - un dossier MIGRÉ depuis une version qui ne ventilait pas : le stock
        global existe, le détail non, et tout était porté sur le bien le
        plus ancien — fût-il déjà cédé ;
      - un historique INCOMPLET : le détail le plus récent datait de 2024
        alors que le stock global venait de 2025, et l'écart entre les deux
        n'avait tout simplement pas de propriétaire.

    Le logiciel rattache désormais ce qui manque à un bien conservé, pour
    que la somme des stocks locaux égale toujours le stock global. Mais
    c'est un PIS-ALLER, et il doit se dire : seul l'utilisateur sait à quel
    logement ce report historique se rapporte.
    """
    import fiscal as _fiscal
    global_ouv = round(_fiscal._stock_39c_ouverture(conn, annee), 2)
    if global_ouv <= 0.5:
        return []
    source = _fiscal._annee_stock_ouverture(conn, annee)
    if not _fiscal._table_existe(conn, "suivi_39c_bien"):
        source = None                    # lecture : rien à créer ici (H-17)
    detail = dict(conn.execute(
        "SELECT bien_id, stock_cloture FROM suivi_39c_bien "
        "WHERE exercice_annee=?", (source,))) if source is not None else {}
    somme = round(sum(detail.values()), 2)
    ecart = round(global_ouv - somme, 2)
    if abs(ecart) <= 0.5:
        return []
    biens = conn.execute("SELECT COUNT(*) FROM bien").fetchone()[0]
    if biens <= 1:
        return []          # un seul bien : l'affectation ne fait pas de doute
    if not detail:
        motif = (f"aucune ventilation par bien n'existe pour {source}"
                 if source is not None else
                 "aucune ventilation par bien n'a jamais été enregistrée")
    else:
        motif = (f"la ventilation de {source} ne totalise que {somme:.2f} €")
    return [Anomalie(AVERTISSEMENT, "VENTILATION_39C",
            f"Stock 39 C d'ouverture de {global_ouv:.2f} € pour {annee}, mais "
            f"{motif} : {ecart:.2f} € n'ont pas de logement désigné. Le "
            "logiciel les rattache par défaut au premier bien NON CÉDÉ, "
            "pour que la somme par bien reste égale au total — mais ce "
            "n'est qu'un pis-aller. Ce report se perd définitivement avec "
            "le bien auquel il est attaché le jour où celui-ci est vendu : "
            "vérifiez cette affectation avant de céder un logement, à "
            "partir de vos liasses des exercices antérieurs.")]


def c_deficit_menace_par_le_39c(conn, annee) -> list[Anomalie]:
    """
    AVERTISSEMENT — un déficit près d'expirer n'a pas pu s'imputer parce
    que le report d'amortissement a absorbé le bénéfice avant lui.

    Les deux reports n'ont PAS la même durée de vie : les amortissements
    reportés au titre de l'article 39 C s'imputent sans limite de temps,
    tandis qu'un déficit LMNP se périme dix ans après sa naissance. Quand
    le bénéfice ne suffit pas à absorber les deux, l'ordre décide donc de
    ce qui sera perdu — et le logiciel impute le 39 C en premier, par
    construction : sa reprise entre dans le calcul du résultat fiscal, sur
    lequel les déficits s'imputent ensuite.

    Le logiciel ne CHANGE PAS cet ordre de lui-même : savoir si la reprise
    du 39 C peut être différée à volonté est une question qui se discute,
    et la trancher en silence dans un sens favorable serait exactement le
    genre de décision qu'un logiciel ne doit pas prendre à la place de son
    utilisateur. Il signale la situation, chiffrée, pour que celui-ci
    puisse la porter à un professionnel.
    """
    # Sur un exercice OUVERT, la table de suivi n'existe pas encore : le
    # contrôle se taisait donc jusqu'à la clôture — c'est-à-dire jusqu'au
    # moment où il n'est plus temps d'agir. Or le rapport de contrôles se
    # lit AVANT de figer la liasse, et `fiscal.simuler()` connaît déjà la
    # reprise qui sera faite. On l'interroge quand la table est muette.
    # Les tables `suivi_39c` et `deficit_lmnp` font partie du schéma
    # complet (H-17). Une lecture ou une simulation en échec n'est plus
    # lue comme « aucune reprise » : elle remonte à `controler()` (H-14).
    ligne = conn.execute(
        "SELECT COALESCE(utilisation_annee, 0) FROM suivi_39c "
        "WHERE exercice_annee=?", (annee,)).fetchone()
    utilise_39c = ligne[0] if ligne else 0
    if not utilise_39c:
        import fiscal as _fiscal
        projection = _fiscal.simuler(conn, annee)
        utilise_39c = projection["suivi_39c"]["utilisation_annee"]
    if not utilise_39c or utilise_39c < 1:
        return []
    menaces = conn.execute(
        "SELECT annee_origine, solde, annee_expiration FROM deficit_lmnp "
        "WHERE solde > 1 AND annee_expiration IS NOT NULL "
        "AND annee_expiration - ? <= 3 ORDER BY annee_expiration",
        (annee,)).fetchall()
    if not menaces:
        return []
    total = round(sum(m[1] for m in menaces), 2)
    detail = ", ".join(f"{m[1]:.2f} € né en {m[0]} (expire fin {m[2]})"
                       for m in menaces[:3])
    return [Anomalie(AVERTISSEMENT, "DEFICIT_MENACE_PAR_39C",
            f"{utilise_39c:.2f} € d'amortissements reportés ont été repris "
            f"cette année, alors que {total:.2f} € de déficits approchent de "
            f"leur péremption ({detail}). Les deux reports n'ont pas la même "
            "durée de vie : le report d'amortissement (art. 39 C) s'impute "
            "sans limite de temps, un déficit LMNP se périme à dix ans. "
            "Si le bénéfice ne suffit pas à absorber les deux, c'est le "
            "déficit qui se perd. Ce point mérite d'être posé à un "
            "professionnel avant le dépôt.")]


def c_postes_habituels_absents(conn, annee) -> list[Anomalie]:
    """
    INFO — postes que presque tout dossier LMNP comporte, et qui manquent.

    Le contrôle de plausibilité compare à l'an dernier : sur un dossier
    NEUF il n'a rien à comparer et se tait. L'utilisateur d'un premier
    exercice n'était donc averti de rien, alors que c'est lui qui a le
    plus besoin d'une liste (retour d'usage). Ce contrôle-ci ne regarde
    que l'exercice courant, et ne parle que de postes quasi certains.
    """
    saisies = conn.execute(
        "SELECT COUNT(*) FROM operation WHERE exercice_annee=? "
        "AND COALESCE(annulee,0)=0", (annee,)).fetchone()[0]
    if saisies < 3:
        return []          # dossier à peine commencé : rien à reprocher
    presents = {r[0] for r in conn.execute(
        "SELECT DISTINCT type FROM operation WHERE exercice_annee=? "
        "AND COALESCE(annulee,0)=0", (annee,))}

    attendus = [
        ("interets_emprunt",
         "Aucun intérêt d'emprunt",
         "Si le bien a été financé à crédit, les intérêts et l'assurance "
         "emprunteur sont déductibles — c'est souvent le poste de charge "
         "le plus élevé. Ignorez si l'achat était comptant."),
        ("assurance",
         "Aucune assurance",
         "L'assurance propriétaire non occupant (PNO) est due, et souvent "
         "prélevée automatiquement : elle passe alors inaperçue."),
        ("taxe_fonciere",
         "Aucune taxe foncière",
         "Elle est due chaque année par le propriétaire. Pensez aussi à "
         "la TEOM, sur le même avis."),
        ("cfe",
         "Aucune CFE",
         "La cotisation foncière des entreprises s'applique à la location "
         "meublée, sauf exonération, et n'est généralement pas due la "
         "première année."),
        ("charge_copro",
         "Aucune charge de copropriété",
         "Si le bien est en copropriété, les appels de charges sont "
         "déductibles — ventilez-les depuis la page Saisie."),
    ]
    out = []
    for type_op, titre, pourquoi in attendus:
        if type_op in presents:
            continue
        out.append(Anomalie(INFO, "POSTE_HABITUEL_ABSENT",
                   f"{titre} sur {annee}. {pourquoi}"))
    return out


def c_plausibilite_n1(conn, annee) -> list[Anomalie]:
    """AVERTISSEMENT — total d'un type variant fortement vs N-1 (>50 % et
    >100 €). Ne joue que si l'exercice précédent est clos."""
    # Une année à peine ouverte n'a rien à comparer : au 2 janvier, TOUTES
    # les charges de l'an dernier sont « manquantes ». Signaler cela
    # reviendrait à noyer l'utilisateur d'alertes chaque début d'exercice —
    # et c'est exactement ce qui arrivait sur le dossier de démonstration,
    # dont l'exercice courant ne porte que ses à-nouveaux.
    saisies = conn.execute(
        "SELECT COUNT(*) FROM operation WHERE exercice_annee=? "
        "AND COALESCE(annulee,0)=0", (annee,)).fetchone()[0]
    if saisies < 3:
        return []
    prec = conn.execute("SELECT 1 FROM exercice WHERE annee=? AND statut='clos'",
                        (annee - 1,)).fetchone()
    if not prec:
        return []
    # Exercice précédent migré par FEC (à-nouveaux seuls, pas d'opérations) :
    # comparer à zéro serait du bruit, on passe.
    n_ops_n1 = conn.execute("SELECT COUNT(*) FROM operation WHERE COALESCE(annulee,0)=0 AND exercice_annee=?",
                            (annee - 1,)).fetchone()[0]
    if n_ops_n1 == 0:
        return []
    q = ("SELECT type, ROUND(SUM(montant),2) FROM operation "
         "WHERE exercice_annee=? GROUP BY type")
    n  = dict(conn.execute(q, (annee,)).fetchall())
    n1 = dict(conn.execute(q, (annee - 1,)).fetchall())
    out = []
    for t in sorted(set(n) | set(n1)):
        a, b = n.get(t, 0.0), n1.get(t, 0.0)
        ecart = abs(a - b)
        base = max(abs(b), 1.0)
        if ecart > 100.0 and ecart / base > 0.5:
            out.append(Anomalie(AVERTISSEMENT, "PLAUSIBILITE_N1",
                f"'{t}' : {a:.2f} € en {annee} vs {b:.2f} € en {annee-1} "
                f"({'+' if a>b else '−'}{ecart:.0f} €) — évolution à justifier."))
    return out


def c_loyer_atypique(conn, annee) -> list[Anomalie]:
    """AVERTISSEMENT — loyer d'un mois s'écartant de plus de 15 % de la
    médiane annuelle DU MÊME BIEN (erreur de saisie ou changement de loyer
    à documenter).

    Le contrôle se tenait au niveau du dossier, comme LOYER_MANQUANT avant
    lui (constat H-35) : avec deux logements loués 900 € et 500 €, les douze
    loyers du second étaient « atypiques ». Et il jugeait chaque opération
    isolément : un loyer de 900 € réglé en deux fois sortait deux fois, à
    450 €. On compare donc, bien par bien, le TOTAL encaissé pour chaque
    mois. Une période qui n'est pas un mois (annuelle, trimestrielle) n'a
    pas de médiane mensuelle à laquelle se comparer : elle est laissée de
    côté.
    """
    types = types_de_loyer(conn)
    ph = ",".join("?" * len(types))
    par_bien: dict = {}
    for bien_id, per, total in conn.execute(
            f"SELECT bien_id, periode, ROUND(SUM(montant), 2) FROM operation "
            f"WHERE COALESCE(annulee,0)=0 AND exercice_annee=? "
            f"AND type IN ({ph}) AND LENGTH(COALESCE(periode,''))=7 "
            f"GROUP BY bien_id, periode ORDER BY bien_id, periode",
            (annee, *types)):
        par_bien.setdefault(bien_id, []).append((per, float(total or 0)))
    libelles = dict(conn.execute("SELECT id, libelle FROM bien"))
    plusieurs = len(par_bien) > 1 or len(libelles) > 1
    out = []
    for bien_id, mois in par_bien.items():
        if len(mois) < 3:
            continue
        montants = sorted(m for _, m in mois)
        mediane = montants[len(montants) // 2]
        if mediane <= 0:
            continue
        quoi = ""
        if plusieurs:
            quoi = (f" — {libelles[bien_id]}" if bien_id in libelles
                    else " — sans bien rattaché")
        for per, m in mois:
            if abs(m - mediane) / mediane > 0.15 and abs(m - mediane) > 20:
                out.append(Anomalie(AVERTISSEMENT, "LOYER_ATYPIQUE",
                    f"Loyer {per}{quoi} : {m:.2f} € vs médiane annuelle "
                    f"{mediane:.2f} € — erreur de saisie ou changement de "
                    "loyer ?"))
    return out


def c_annuel_multiple(conn, annee) -> list[Anomalie]:
    """AVERTISSEMENT — un type à périodicité ANNUELLE saisi plusieurs fois
    (CFE ×2, deux taxes foncières…)."""

    gabarits_ = _g.tous(conn)
    annuels = [t for t, g in gabarits_.items()
               if g.get("periodicite") == "annuel"]
    if not annuels:
        return []
    ph = ",".join("?" * len(annuels))
    # Les intérêts générés depuis un tableau d'emprunt sont MENSUELS par
    # construction (une écriture par échéance) : ils ne sont pas comptés.
    # Le contrôle EMPRUNT_INTERETS confronte leur total au tableau.
    rows = conn.execute(
        f"SELECT type, COUNT(*), ROUND(SUM(montant), 2) FROM operation "
        f"WHERE exercice_annee=? AND type IN ({ph}) "
        f"AND COALESCE(annulee,0)=0 AND COALESCE(source,'')<>'emprunt' "
        f"GROUP BY type HAVING COUNT(*) > 1", (annee, *annuels)).fetchall()
    out = []
    for t, n, total in rows:
        message = (f"'{t}' (périodicité annuelle) saisi {n} fois, "
                   f"{total:.2f} € au total")
        if str(gabarits_[t].get("compte", "")).startswith("63"):
            # Un impôt ANNUEL se paie souvent en plusieurs fois : la DGFiP
            # prélève la CFE et les taxes foncières mensualisées dix fois,
            # de janvier à octobre, puis régularise éventuellement. Ces
            # acomptes ne sont pas des doublons, et inviter à en supprimer
            # onze fausserait la charge (audit passe V, C12).
            message += (" — prélèvements mensuels ? Rapprochez ce total de "
                        "l'avis d'imposition annuel, régularisation "
                        "comprise, et ne supprimez aucun acompte réellement "
                        "prélevé. Sinon : doublon ou rattrapage à "
                        "documenter.")
        else:
            message += " — doublon ou rattrapage à documenter."
        out.append(Anomalie(AVERTISSEMENT, "ANNUEL_MULTIPLE", message))
    return out


def c_periode_incoherente(conn, annee) -> list[Anomalie]:
    """AVERTISSEMENT — période déclarée ≠ mois de la date d'opération.

    Ni une opération ANNULÉE, ni une charge à périodicité ANNUELLE (taxe
    foncière, CFE…), dont la période est l'année et non un mois : elles
    étaient signalées à tort (constat H-35)."""
    import gabarits as _g
    annuels = {t for t, g in _g.tous(conn).items()
               if g.get("periodicite") == "annuel"}
    rows = conn.execute(
        "SELECT id, type, periode, date_operation FROM operation "
        "WHERE exercice_annee=? AND periode IS NOT NULL "
        "AND COALESCE(annulee, 0) = 0 "
        "AND periode <> SUBSTR(date_operation,1,7)", (annee,)).fetchall()
    return [Anomalie(AVERTISSEMENT, "PERIODE_INCOHERENTE",
                     f"Opération {oid} ({t}) : période {per} ≠ mois de la date "
                     f"{d} — décalage volontaire (rattrapage) ou erreur ?")
            for oid, t, per, d in rows
            if t not in annuels and not (len(str(per)) == 4
                                         and str(per) == str(d)[:4])]


def c_an_absents(conn, annee) -> list[Anomalie]:
    """AVERTISSEMENT — l'exercice précédent est clos mais aucun à-nouveau
    n'a été repris : le bilan de l'exercice sera faux."""
    prec = conn.execute("SELECT 1 FROM exercice WHERE annee=? AND statut='clos'",
                        (annee - 1,)).fetchone()
    if not prec:
        return []
    an = conn.execute("SELECT COUNT(*) FROM ecriture WHERE exercice_annee=? "
                      "AND journal_code='AN'", (annee,)).fetchone()[0]
    if an:
        return []
    # BLOQUANT, et non plus avertissement, DÈS LORS qu'il y a quelque chose
    # à reprendre. Clôturer sans à-nouveaux fige un bilan dont on sait déjà
    # qu'il est faux : dans un cas reproduit, un actif net de −1 200 € au
    # lieu de 9 600 €. L'erreur est déterminée, pas soupçonnée — et la
    # liasse la signale ensuite, mais après une clôture autorisée, quand
    # l'exercice ne peut plus être corrigé.
    #
    # Un exercice précédent dont tous les soldes de bilan sont nuls ne
    # laisse rien à reprendre : le signaler bloquerait pour rien.
    import reprise as _reprise
    # Une balance illisible ne vaut pas « rien à reprendre » : l'erreur
    # remonte à `controler()`, qui bloque en la nommant (H-14).
    bal = _reprise.lire_balance_interne(conn, annee - 1)
    a_reprendre = round(sum(abs(v) for n, v in bal.items()
                            if n[:1] in "12345"), 2)
    if a_reprendre <= 0.005:
        return []
    return [Anomalie(BLOQUANT, "AN_ABSENTS",
            f"L'exercice {annee-1} est clos et laisse {a_reprendre:.2f} € de "
            f"soldes de bilan à reprendre, mais {annee} n'a aucun à-nouveau. "
            "Clôturer maintenant figerait un bilan faux — actif, "
            "amortissements et compte de l'exploitant partiraient de zéro. "
            "Reprenez le bilan avant de clôturer : page « Nouvel "
            f"exercice », bouton « Reprendre le bilan dans {annee} ».")]


def c_an_egaux_cloture(conn, annee) -> list[Anomalie]:
    """BLOQUANT — les à-nouveaux de N ne restituent pas la clôture de N−1.

    Rien ne le vérifiait (constat H-14) : une écriture AN modifiée, une
    reprise faite depuis un autre fichier que la clôture en base, ou une
    clôture de N−1 rouverte et modifiée après la reprise laissaient un bilan
    d'ouverture faux sans un mot. On compare, compte par compte, les soldes
    de clôture de N−1 (classes 2 à 5) et ce que les à-nouveaux de N et l'OD
    d'affectation y portent ; la classe 1 est comparée en TOTAL, le résultat
    passant de 120000 à 108000 par l'affectation. La reprise des
    amortissements antérieurs (pièce AN-AMORT), qui COMPLÈTE les
    à-nouveaux, n'en fait pas partie."""
    import operations as _ops
    import reprise as _reprise
    prec = conn.execute("SELECT 1 FROM exercice WHERE annee=? AND statut='clos'",
                        (annee - 1,)).fetchone()
    if not prec:
        return []
    an = conn.execute(
        "SELECT l.compte_num, ROUND(SUM(l.debit - l.credit), 2) FROM ligne l "
        "JOIN ecriture e ON e.id = l.ecriture_id WHERE e.exercice_annee=? "
        "AND ((e.journal_code='AN' AND e.piece_ref <> ?) OR "
        "     (e.journal_code='OD' AND e.libelle=?)) GROUP BY l.compte_num",
        (annee, _ops.PIECE_REPRISE_AMORT, _reprise.LIBELLE_AFFECTATION)
    ).fetchall()
    if not an:
        return []                              # AN_ABSENTS s'en charge
    ouverture = {c: float(v) for c, v in an}
    cloture = _reprise.lire_balance_interne(conn, annee - 1)
    if not cloture:
        # N−1 clos SANS écriture : une simple amorce portant les reports
        # fiscaux d'un dossier repris ailleurs. Il n'y a pas de clôture en
        # base à laquelle comparer.
        return []
    ecarts = []
    for c in sorted(set(ouverture) | set(cloture)):
        if c[:1] not in "2345":
            continue
        e = round(ouverture.get(c, 0.0) - float(cloture.get(c, 0.0) or 0.0), 2)
        if abs(e) > 0.01:
            ecarts.append((c, e))
    classe1 = round(sum(v for c, v in ouverture.items() if c[:1] == "1")
                    - sum(float(v or 0.0) for c, v in cloture.items()
                          if c[:1] in "167"), 2)
    if abs(classe1) > 0.01:
        ecarts.append(("classe 1 (capitaux)", classe1))
    if not ecarts:
        return []
    detail = ", ".join(f"{c} : {e:+.2f} €" for c, e in ecarts[:4])
    return [Anomalie(BLOQUANT, "AN_EGAUX_CLOTURE",
            f"Les à-nouveaux de {annee} ne restituent pas les soldes de "
            f"clôture de {annee - 1} ({detail}). Le bilan d'ouverture est "
            "faux : vérifiez qu'aucune écriture d'à-nouveaux n'a été "
            f"modifiée, et que {annee - 1} n'a pas été modifié après la "
            "reprise.")]


def c_integrite_exercices_clos(conn, annee) -> list[Anomalie]:
    """BLOQUANT — un exercice clos ne correspond plus à son instantané de
    clôture, la chaîne des instantanés est rompue, ou l'intégrité d'un
    exercice clos ne peut pas être prouvée (constat H-12, classe D : un
    verdict « impossible » bloque comme un écart)."""
    del annee
    import intangibilite
    out = []
    for v in intangibilite.verifier(conn):
        if v["verdict"] == "ok":
            continue
        quand = f"Exercice {v['annee']} : " if v["annee"] else ""
        out.append(Anomalie(BLOQUANT, "INTEGRITE_EXERCICE_CLOS",
            quand + v["motif"] + ". Restaurez la dernière sauvegarde "
            "antérieure à la modification, ou faites examiner le dossier : "
            "un exercice clos ne se modifie pas."))
    return out


def c_dotation_vs_plan(conn, annee) -> list[Anomalie]:
    """AVERTISSEMENT — dotation comptabilisée (681120) ≠ plan d'amortissement
    théorique. Ne joue que si une dotation a été passée."""
    # La dotation de CESSION est passée hors clôture et n'apparaît pas au
    # plan théorique, qui exclut les composants sortis. La compter ici
    # garantissait un écart — donc un avertissement alarmant et faux à
    # CHAQUE cession, égal au montant de cette dotation.
    # SUM(debit - credit), et non SUM(debit) : une dotation CONTRE-PASSÉE
    # porte son montant au crédit de 681120. En ne totalisant que les
    # débits, le contrôle voyait une dotation là où l'effet comptable était
    # nul — et, symétriquement, accusait un double amortissement quand une
    # dotation erronée avait été proprement annulée puis refaite : 24 000 €
    # de débits pour un effet net de 12 000 €. Le compte de charge se lit
    # par son SOLDE, dans un sens comme dans l'autre.
    # Reconnaissance par RACINE et non par égalité : une dotation reprise
    # d'un cabinet arrive en 6811200, et le contrôle ne la voyait pas.
    comptab = conn.execute(
        "SELECT ROUND(SUM(l.debit - l.credit),2) FROM ligne l "
        "JOIN ecriture e ON e.id=l.ecriture_id "
        "WHERE e.exercice_annee=? AND l.compte_num LIKE ? "
        "AND COALESCE(l.libelle,'') NOT LIKE 'DAA cession%'",
        (annee, fiscal.PREFIXE_DOTATION + "%")).fetchone()[0] or 0.0
    theorique_tot = round(sum(d["dotation"] for d in
                              amortissement.dotations_exercice(conn, annee)), 2)
    if comptab < 0.005:
        # Une dotation ramenée à zéro par une contre-passation n'est pas
        # une absence de dotation : la pièce d'origine est toujours là, et
        # la clôture la croira faite. Il faut le dire.
        annulations = conn.execute(
            "SELECT ROUND(SUM(l.credit),2) FROM ligne l "
            "JOIN ecriture e ON e.id=l.ecriture_id "
            "WHERE e.exercice_annee=? AND l.compte_num LIKE ?",
            (annee, fiscal.PREFIXE_DOTATION + "%")).fetchone()[0] or 0.0
        if annulations > 0.005:
            return [Anomalie(AVERTISSEMENT, "DOTATION_ANNULEE",
                    f"La dotation aux amortissements de {annee} a été "
                    f"contre-passée : {annulations:.2f} € portés au crédit "
                    f"de 681120 ramènent son effet à {comptab:.2f} €, alors "
                    f"que le plan prévoit {theorique_tot:.2f} €. L'écriture "
                    "d'origine subsiste et la clôture la tiendra pour "
                    "faite : reprenez la dotation, ou supprimez aussi la "
                    "pièce annulée.")]
        return []
    theorique = theorique_tot
    if abs(comptab - theorique) > 0.01:
        return [Anomalie(AVERTISSEMENT, "DOTATION_PLAN",
                f"Dotation comptabilisée {comptab:.2f} € ≠ plan théorique "
                f"{theorique:.2f} € — dotation en double ou composant modifié "
                "après clôture ?")]
    return []


def c_amortissement_vs_plan_cumul(conn, annee) -> list[Anomalie]:
    """Écart entre le CUMUL réellement comptabilisé et celui du plan.

    `DOTATION_PLAN` compare les dotations d'une ANNÉE ; il ne voit rien
    quand l'écart s'est installé dans le cumul — une dotation omise lors
    d'une clôture, ou un plan raccourci qui s'achève alors que les comptes
    portent encore une valeur nette.

    Or le moteur ne rattrape jamais de lui-même un cumul en retard, et
    c'est délibéré : l'article 39 B du CGI tient l'amortissement
    insuffisant pour IRRÉGULIÈREMENT DIFFÉRÉ, c'est-à-dire définitivement
    perdu — le rattraper d'office déduirait l'année N une charge qui
    n'était déductible qu'en N-1. L'écart doit donc se voir, et se
    traiter.

    Deux niveaux, selon ce qui peut encore arriver :
      - le plan prévoit encore des annuités → AVERTISSEMENT ;
      - le plan est épuisé → BLOQUANT : plus aucune dotation ne viendra,
        la valeur nette restante sortirait de tout programme.
    """
    import actifs
    import amortissement as _am
    # Les composants détenus à la CLÔTURE de l'exercice examiné. Exclure un
    # bien cédé de tous les exercices faussait ceux où il était encore là ;
    # ne pas exclure un composant vendu seul rendait AMORT_CUMUL_FIN
    # bloquant chaque année après sa vente (audit holistique, classe B).
    groupes: dict[str, list] = {}
    for c in actifs.composants_detenus(conn, actifs.cloture(annee),
                                       amortissables=True):
        cid, lib, vb, duree, dms, c_amort = (
            c["id"], c["libelle"], c["valeur_brute"], c["duree_annees"],
            c["date_mise_service"], c["compte_amort"])
        if not duree or not c_amort:
            continue
        groupes.setdefault(c_amort, []).append(
            (lib, vb, duree, dms, _am.revisions(conn).get(cid)))
    # Tant que l'exercice est OUVERT, sa dotation reste à venir : la compter
    # évite de signaler comme un retard ce qui n'est qu'une clôture pas
    # encore faite. Une fois l'exercice clos, plus rien ne viendra, et
    # l'écart devient un fait.
    statut = conn.execute("SELECT statut FROM exercice WHERE annee=?",
                          (annee,)).fetchone()
    a_venir: dict[str, float] = {}
    if not statut or statut[0] != "clos":
        for d in _am.dotations_exercice(conn, annee, a_comptabiliser=True):
            a_venir[d["compte_amort"]] = round(
                a_venir.get(d["compte_amort"], 0.0) + d["dotation"], 2)
    out = []
    for c_amort, membres in groupes.items():
        reel = _am._cumul_comptabilise(conn, c_amort, annee)
        if reel is None and _am.ouverture_certaine([x[3] for x in membres],
                                                   annee):
            reel = 0.0              # rien ne précède la mise en service
        if reel is None:            # historique inconnu : rien à conclure
            continue
        reel = round(reel + a_venir.get(c_amort, 0.0), 2)
        brut = round(sum(float(x[1]) for x in membres), 2)
        try:
            prevu = round(min(sum(_am.etat(x[1], x[2], x[3], annee, x[4])[1]
                                  for x in membres), brut), 2)
            futur = round(sum(_am.etat(x[1], x[2], x[3], annee + 1, x[4])[0]
                              for x in membres), 2)
        except Exception as exc:         # noqa: BLE001
            out.append(_non_verifie(
                "c_amortissement_vs_plan_cumul",
                "« " + " / ".join(x[0] for x in membres) + " »", exc))
            continue
        retard = round(prevu - reel, 2)
        if retard <= max(5.0, 0.01 * brut):     # matérialité, comme la liasse
            continue
        lib = " / ".join(x[0] for x in membres)
        commun = (f"« {lib} » : {reel:.2f} € d'amortissements sont "
                  f"comptabilisés fin {annee}, contre {prevu:.2f} € au plan "
                  f"({retard:.2f} € de retard). ")
        if futur > 0.005:
            out.append(Anomalie(AVERTISSEMENT, "AMORT_CUMUL", commun +
                "L'article 39 B du CGI impose un amortissement minimum : "
                "l'insuffisance constatée à la clôture est irrégulièrement "
                "différée, donc perdue — le logiciel ne la rattrape pas de "
                "lui-même dans les annuités à venir. Vérifiez la dotation "
                "de cet exercice avant de clôturer."))
        else:
            out.append(Anomalie(BLOQUANT, "AMORT_CUMUL_FIN", commun +
                "Le plan est ÉPUISÉ : plus aucune dotation ne sera "
                "proposée, et cette valeur nette resterait au bilan sans "
                "jamais être amortie. C'est la signature d'une durée "
                "raccourcie après coup. Reprenez la durée du composant "
                "pour qu'elle couvre la valeur restante, ou traitez ce "
                "reliquat explicitement."))
    return out


def c_seuil_lmp(conn, annee) -> list[Anomalie]:
    """AVERTISSEMENT — recettes au-dessus du seuil LMP (règle versionnée) :
    le statut LMNP peut basculer, à vérifier au niveau du foyer."""
    seuil = parametres.valeur(conn, "seuil_lmp_recettes", annee, defaut=23000.0)

    # Même assiette comptable pour les saisies et les FEC rejoués.
    # Ne pas additionner les opérations aux écritures qui les représentent.
    import fiscal
    ca = fiscal.agregats(conn, annee)["loyers_acquis"]
    if ca > seuil:
        return [Anomalie(AVERTISSEMENT, "SEUIL_LMP",
                f"Recettes {ca:.2f} € > seuil LMP {seuil:.0f} € (art. 155 IV CGI) : "
                "vérifier le critère de prépondérance au niveau du foyer — "
                "le statut LMP changerait le régime des déficits et plus-values.")]
    return []


def c_interets_mal_classes(conn, annee) -> list[Anomalie]:
    """AVERTISSEMENT — libellé évoquant un emprunt saisi ailleurs qu'en
    charges financières (cas réel constaté : intérêts en « frais de tenue de
    compte » et « autres charges » dans les exercices 2023-2025)."""
    rows = conn.execute(
        "SELECT id, type, montant, libelle FROM operation "
        "WHERE exercice_annee=? AND type NOT IN "
        "('interets_emprunt','assurance_emprunteur','frais_dossier_emprunt') "
        "AND (LOWER(COALESCE(libelle,'')) LIKE '%intér%' "
        "  OR LOWER(COALESCE(libelle,'')) LIKE '%interet%' "
        "  OR LOWER(COALESCE(libelle,'')) LIKE '%emprunt%' "
        "  OR LOWER(COALESCE(libelle,'')) LIKE '%échéance%')", (annee,)
    ).fetchall()
    return [Anomalie(AVERTISSEMENT, "INTERETS_MAL_CLASSES",
                     f"Opération {oid} ({t}, {m:.2f} €) : « {lib} » — des intérêts "
                     "d'emprunt ? Utiliser le gabarit dédié (compte 661100, "
                     "ligne 294 du 2033-B).") for oid, t, m, lib in rows]


def c_emprunt_interets(conn, annee) -> list[Anomalie]:
    """AVERTISSEMENT — intérêts des échéances échues selon les tableaux
    d'emprunt ≠ intérêts comptabilisés, en 661100 ou ailleurs sous un
    libellé d'intérêts. Muet sans emprunt décrit.

    Trouve les échéances non générées, les intérêts rangés ailleurs (cas
    réel : 628800, 627810) et les intérêts comptés deux fois (saisie
    annuelle à la main PLUS génération)."""
    import emprunts
    perdus = emprunts.tableaux_indisponibles(conn)
    if perdus:
        # Sans tableau, zéro intérêt attendu : l'écart disparaissait avec
        # la capacité de le mesurer (constat U-07). Le dire, et bloquer.
        noms = ", ".join(f"n° {x['id']} ({x['preteur']})" for x in perdus)
        return [Anomalie(BLOQUANT, "EMPRUNT_TABLEAU_ABSENT",
                f"Emprunt(s) {noms} : le tableau de remboursement n'est "
                "plus disponible dans ce dossier. Les intérêts de "
                f"{annee} ne peuvent donc pas être rapprochés de la "
                "comptabilité. Réimportez le tableau de la banque (onglet "
                "Emprunts) ou restaurez une sauvegarde (page Dossiers).")]
    r = emprunts.ecart_interets(conn, annee)
    if r is None or not emprunts.materiel(r["ecart"]):
        return []
    f = emprunts.euros_fr
    if r["ecart"] < 0:
        cause = ("des échéances ne sont pas générées (onglet Emprunts), ou "
                 "des intérêts sont rangés dans un autre compte (voir "
                 "INTERETS_MAL_CLASSES)")
    else:
        cause = ("des intérêts sont comptés deux fois (saisie à la main et "
                 "génération), ou viennent d'un emprunt non décrit")
    ou = (f"{f(r['comptabilises'])} € ({f(r['en_661100'])} € en 661100 et "
          f"{f(r['hors_661100'])} € dans d'autres comptes sous un libellé "
          "d'intérêts)" if r.get("hors_661100") else
          f"{f(r['comptabilises'])} € en 661100")
    return [Anomalie(AVERTISSEMENT, "EMPRUNT_INTERETS",
            f"Intérêts d'emprunt {annee} : les tableaux de remboursement en "
            f"prévoient {f(r['prevus'])} € (échéances du "
            f"{r['du'].strftime('%d/%m/%Y')} au "
            f"{r['au'].strftime('%d/%m/%Y')}), la comptabilité en porte "
            f"{ou} sur la même période — écart {f(r['ecart'])} € : {cause}.")]


def c_emprunt_crd(conn, annee) -> list[Anomalie]:
    """AVERTISSEMENT — capital restant dû des tableaux ≠ compte 164000, à
    l'ouverture (à-nouveaux) et à la clôture. Muet si le dossier ne porte
    pas de compte 164000 : le capital n'est pas comptabilisé par la
    génération des échéances, il n'y a alors rien à rapprocher."""
    import emprunts
    r = emprunts.ecart_crd(conn, annee)
    if r is None:
        return []
    f, out = emprunts.euros_fr, []
    ecart = r["compte_ouverture"] - r["theorique_ouverture"]
    if emprunts.materiel(ecart):
        out.append(Anomalie(AVERTISSEMENT, "EMPRUNT_OUVERTURE",
            f"Capital restant dû à l'ouverture de {annee} : "
            f"{f(r['theorique_ouverture'])} € selon les tableaux, "
            f"{f(r['compte_ouverture'])} € dans les à-nouveaux du compte "
            f"164000 — écart {f(ecart)} €."))
    ecart = r["compte_fin"] - r["theorique_fin"]
    if emprunts.materiel(ecart):
        out.append(Anomalie(AVERTISSEMENT, "EMPRUNT_CRD",
            f"Capital restant dû au {r['fin'].strftime('%d/%m/%Y')} : "
            f"{f(r['theorique_fin'])} € selon les tableaux, "
            f"{f(r['compte_fin'])} € au compte 164000 — écart {f(ecart)} €. "
            "La génération des échéances ne comptabilise pas le capital : "
            "si ce dossier suit l'emprunt au bilan, passez le remboursement "
            "(« Remboursement d'emprunt — CAPITAL »)."))
    return out


# --- Seconde salve : charges attendues (INFO) --------------------------------

def c_charges_attendues(conn, annee) -> list[Anomalie]:
    """INFO — charges quasi certaines absentes alors que l'activité tourne
    (loyers présents) : taxe foncière, CFE, assurance. Rappels de fin d'année."""
    loyers = conn.execute("SELECT COUNT(*) FROM operation WHERE COALESCE(annulee,0)=0 AND exercice_annee=? "
                          "AND type='loyer'", (annee,)).fetchone()[0]
    if loyers < 6:
        return []
    attendues = [
        (("taxe_fonciere", "impot_local", "teom"), "taxe foncière / TEOM"),
        (("cfe",), "CFE"),
        (("assurance", "assurance_emprunteur", "assurance_gli"), "assurance PNO"),
    ]
    out = []
    for types, lib in attendues:
        ph = ",".join("?" * len(types))
        n = conn.execute(f"SELECT COUNT(*) FROM operation WHERE COALESCE(annulee,0)=0 AND exercice_annee=? "
                         f"AND type IN ({ph})", (annee, *types)).fetchone()[0]
        if n == 0:
            out.append(Anomalie(INFO, "CHARGE_ATTENDUE",
                       f"Aucune {lib} saisie sur {annee} — oubli probable "
                       "(charge quasi certaine en location meublée)."))
    return out


def c_alur_absent(conn, annee) -> list[Anomalie]:
    """INFO — copropriété présente et fonds ALUR saisi en N-1 mais absent
    en N : la contribution est en général appelée chaque trimestre."""
    copro = conn.execute("SELECT COUNT(*) FROM operation WHERE COALESCE(annulee,0)=0 AND exercice_annee=? "
                         "AND type='charge_copro'", (annee,)).fetchone()[0]
    alur_n = conn.execute("SELECT COUNT(*) FROM operation WHERE COALESCE(annulee,0)=0 AND exercice_annee=? "
                          "AND type='fonds_travaux_alur'", (annee,)).fetchone()[0]
    alur_n1 = conn.execute("SELECT COUNT(*) FROM operation WHERE COALESCE(annulee,0)=0 AND exercice_annee=? "
                           "AND type='fonds_travaux_alur'", (annee - 1,)).fetchone()[0]
    if copro > 0 and alur_n == 0 and alur_n1 > 0:
        return [Anomalie(INFO, "ALUR_ABSENT",
                f"Fonds travaux ALUR saisi en {annee-1} mais absent en {annee} "
                "malgré des charges de copropriété — vérifier la ventilation "
                "des appels (le fonds est réintégré fiscalement, pas déductible).")]
    return []


def c_amortissements_anterieurs(conn, annee) -> list[Anomalie]:
    """
    AVERTISSEMENT — bien entré dans le logiciel alors qu'il était déjà
    amorti depuis des années, sans reprise du cumul antérieur.

    Constaté sur un dossier réel : l'écriture d'entrée portait la valeur
    brute (117 000 €) sans le cumul d'amortissement déjà couru depuis
    2021 (≈ 9 879 €). Le tableau 2033-C, qui déroule le plan depuis la
    mise en service, affichait donc 12 219 € d'amortissements quand le
    bilan n'en connaissait que 2 340 — un écart qui ne se résorbe jamais
    de lui-même et qui fausse la valeur nette comptable, donc la
    plus-value en cas de revente.
    """
    import operations as _ops
    # Pas de `except` qui rende une liste vide : « je n'ai pas pu vérifier »
    # n'est pas « rien à signaler ». L'échec remonte à `controler`, qui
    # l'isole et le NOMME (anomalie CONTROLE_IMPOSSIBLE).
    m = _ops.amortissements_anterieurs_manquants(conn, annee)
    out = []
    deduit = m.get("excedent_deduit") or {}
    if deduit:
        # Excédent DÉJÀ DÉDUIT (dotations d'exercices clos) : il ne se
        # reprend pas par 108000 — ce serait le déduire une seconde fois
        # (constat H-04). Le plan n'amortira plus que la valeur nette
        # restante. Signalé, sans remède en un clic, et sans bloquer.
        montant = round(-sum(deduit.values()), 2)
        out.append(Anomalie(AVERTISSEMENT, "AMORT_EXCEDENT_DEDUIT",
            f"{montant:.2f} € d'amortissements déjà déduits à l'ouverture "
            f"de {annee} excèdent le plan actuel (comptes "
            f"{', '.join(sorted(deduit))}). Une durée a sans doute été "
            "allongée ou corrigée. Cet excédent ne doit PAS être repris par "
            "le compte de l'exploitant : il a été passé en charge et serait "
            "déduit deux fois. Le plan n'amortira plus que la valeur nette "
            "restante. S'il s'agit d'une correction d'erreur, son "
            "traitement fiscal relève d'un expert-comptable."))
    if not m["par_compte"]:
        return out
    noms = ", ".join(d["composant"] for d in m["detail"][:3])
    # BLOQUANT : l'écart est CALCULÉ, pas soupçonné, et il ne se résorbe
    # jamais de lui-même — il fausse la valeur nette comptable, donc la
    # plus-value à la revente. Le geste de correction tient en un clic.
    if m["total"] < 0:
        # Excédent REPRENABLE : il provient d'une reprise passée ici par
        # 108000, jamais passée en résultat — par exemple un amortissement
        # resté sans composant (constat U-03). Le reprendre ne redéduit rien.
        return out + [Anomalie(BLOQUANT, "AMORT_ANTERIEURS",
                f"{-m['total']:.2f} € d'amortissements comptabilisés à "
                f"l'ouverture de {annee} excèdent le plan ({noms}) : "
                "l'actif net est minoré d'autant. Vérifiez d'abord les "
                "durées et les composants, puis alignez les comptes depuis "
                "la page Immobilisations (« Reprendre les amortissements "
                "antérieurs ») — le résultat de l'exercice n'en est pas "
                "affecté.")]
    return out + [Anomalie(BLOQUANT, "AMORT_ANTERIEURS",
            f"{m['total']:.2f} € d'amortissements déjà courus avant "
            f"{annee} ne sont pas comptabilisés ({noms}). Le bilan "
            "présente le bien comme neuf alors que le tableau 2033-C "
            "déroule son plan depuis la mise en service : l'écart "
            "apparaîtra à chaque liasse. Corrigez-le en un clic depuis "
            "la page Immobilisations (« Reprendre les amortissements "
            "antérieurs ») — le résultat de l'exercice n'en est pas "
            "affecté, seul le bilan est remis à l'endroit.")]


def _immobilisations_comptabilisees(conn, annee) -> float:
    """Valeur brute des immobilisations effectivement écrites dans les
    comptes de l'exercice (classe 2, hors amortissements 28/29)."""
    r = conn.execute(
        "SELECT ROUND(COALESCE(SUM(l.debit - l.credit),0),2) FROM ligne l "
        "JOIN ecriture e ON e.id = l.ecriture_id "
        "WHERE e.exercice_annee=? AND l.compte_num LIKE '2%' "
        "AND l.compte_num NOT LIKE '28%' AND l.compte_num NOT LIKE '29%'",
        (annee,)).fetchone()
    return float(r[0] or 0.0)


def c_ventilation_incoherente(conn, annee) -> list[Anomalie]:
    """
    AVERTISSEMENT — somme des composants éloignée du prix d'acquisition.

    On pouvait empiler des composants sans qu'aucun lien ne soit fait avec
    le prix payé. Deux dérives symétriques : sur-ventiler (on amortit plus
    que ce qu'on a payé — redressement assuré) ou sous-ventiler (une part
    du prix n'est jamais amortie, avantage perdu).

    Seule la SOUS-ventilation est signalée en permanence. Un dépassement,
    lui, devient normal dès que des travaux sont immobilisés — et le reste
    définitivement : en faire une alerte permanente reviendrait à crier sur
    tout dossier un peu vivant. Le dépassement est donc signalé au moment
    où il se produit (à la ventilation initiale et à l'ajout d'un
    composant), pas à chaque contrôle.
    """
    out = []
    for bien_id, lib, prix in conn.execute(
            "SELECT id, libelle, prix_total FROM bien"):
        if not prix:
            continue
        total = conn.execute(
            "SELECT COALESCE(SUM(valeur_brute),0) FROM composant "
            "WHERE bien_id=?", (bien_id,)).fetchone()[0]
        if not total:
            # AUCUN composant. Le contrôle s'arrêtait ici — une liste vide
            # ne pouvant pas être « incohérente » — et c'est précisément le
            # cas le plus incomplet qui soit : la totalité du prix échappe
            # à l'amortissement, le tableau des immobilisations est vide, et
            # rien ne le dit avant la liasse. L'absence de donnée n'est pas
            # une preuve de conformité.
            #
            # Mais ce qui fait le préjudice, c'est un actif INSCRIT AUX
            # COMPTES que nul composant n'explique — pas un `prix_total`
            # renseigné. Ce champ est une information de dossier : tant que
            # l'acquisition n'est pas comptabilisée, il n'y a rien au bilan,
            # donc rien qui manque au 2033-C, et bloquer la clôture
            # reviendrait à exiger une ventilation avant même l'achat.
            if _immobilisations_comptabilisees(conn, annee) <= 0.005:
                continue
            out.append(Anomalie(BLOQUANT, "VENTILATION_ABSENTE",
                       f"Bien « {lib} » : {prix:.2f} € d'acquisition et "
                       "AUCUN composant. Rien ne peut donc être amorti, et "
                       "le tableau des immobilisations restera vide alors "
                       "que le bilan porte ce montant. Ventilez le prix "
                       "dans la page Immobilisations — la proposition "
                       "guidée le fait à partir du prix payé et de la "
                       "quote-part de terrain."))
            continue
        manquant = round(prix - total, 2)
        if manquant <= 0.05 * prix:
            continue
        out.append(Anomalie(AVERTISSEMENT, "VENTILATION_INCOMPLETE",
                   f"Bien « {lib} » : la somme des composants "
                   f"({total:.2f} €) reste inférieure de {manquant:.2f} € "
                   f"({manquant / prix * 100:.1f} %) au prix d'acquisition "
                   f"({prix:.2f} €). Cette part n'est donc jamais amortie : "
                   "vérifiez qu'aucun poste n'a été oublié (agencements, "
                   "mobilier, installations techniques). C'est un avantage "
                   "fiscal perdu, silencieusement, chaque année."))
    return out


def c_composant_non_amortissable(conn, annee) -> list[Anomalie]:
    """
    BLOQUANT — composant portant une durée d'amortissement alors que son
    compte n'a pas de contrepartie (terrain).

    Découvert en usage : la saisie était acceptée, puis la clôture échouait
    sur « NOT NULL constraint failed: ligne.compte_num ». Le contrôle
    pré-clôture doit le dire AVANT, en langage compréhensible.
    """
    del annee
    out = []
    rows = conn.execute(
        "SELECT libelle, compte_immo, compte_amort, duree_annees "
        "FROM composant WHERE amortissable=1").fetchall()
    for lib, cpt, c_amort, duree in rows:
        if not (c_amort or "").strip():
            out.append(Anomalie(BLOQUANT, "COMPOSANT_SANS_AMORT",
                       f"Composant « {lib} » (compte {cpt}) : une durée "
                       "d'amortissement est renseignée mais ce compte ne "
                       "s'amortit pas — un terrain ne se déprécie pas. "
                       "Mettez sa durée à 0 dans la page Immobilisations, "
                       "sinon la clôture échouera."))
            continue
        # La PRÉSENCE d'un compte 28 était tenue pour suffisante. Un
        # terrain porteur, par erreur de reprise ou par modification
        # directe de la base, d'un compte d'amortissement de mobilier
        # passait donc tous les contrôles, et la clôture lui générait une
        # dotation en bonne et due forme. Ce qui décide n'est pas qu'un
        # compte 28 soit renseigné, c'est ce que le PLAN dit du compte
        # d'immobilisation.
        attendu = plan_immo.compte_amortissement(cpt)
        if plan_immo.amortissement_coherent(cpt, c_amort):
            continue
        if attendu is None:
            out.append(Anomalie(BLOQUANT, "AMORT_INCOHERENT",
                       f"Composant « {lib} » : le compte {cpt} n'est pas "
                       f"amortissable au plan, et pourtant le compte "
                       f"d'amortissement {c_amort} lui est attaché. La "
                       "dotation qui en découlerait n'aurait aucune base. "
                       "Mettez sa durée à 0, ou corrigez son compte "
                       "d'immobilisation."))
        elif c_amort != attendu:
            out.append(Anomalie(BLOQUANT, "AMORT_INCOHERENT",
                       f"Composant « {lib} » : compte d'immobilisation "
                       f"{cpt}, dont le plan attend l'amortissement en "
                       f"{attendu}, mais c'est {c_amort} qui est "
                       "renseigné. Les amortissements iraient sur un poste "
                       "étranger au bien, et le bilan comme le 2033-C les "
                       "classeraient à tort."))
    # ── H-07, variantes en base : une durée inexploitable ────────────────
    # Un composant déclaré amortissable avec une durée 0 ou NULL ne produit
    # aucun plan : le calcul lève `DivisionByZero` ou `InvalidOperation` en
    # pleine clôture, après que les contrôles ont rendu une liste vide.
    incoherents = conn.execute(
        "SELECT libelle, duree_annees FROM composant "
        "WHERE amortissable=1 AND (duree_annees IS NULL OR duree_annees <= 0)"
    ).fetchall()
    out += [Anomalie(BLOQUANT, "DUREE_INVALIDE",
            f"Composant « {lib} » : déclaré amortissable avec une durée de "
            f"{'aucune valeur' if duree is None else f'{duree} an(s)'}. "
            "Aucun plan d'amortissement ne peut en être tiré, et la "
            "clôture s'interromprait. Indiquez une durée en années, ou "
            "déclarez le composant non amortissable.")
            for lib, duree in incoherents]
    return out


def c_compte_immo_inconnu(conn, annee) -> list[Anomalie]:
    """AVERTISSEMENT — compte d'immobilisation étranger au plan livré.

    Un FEC de cabinet apporte ses propres comptes. Les subdivisions sont
    désormais reconnues (2181000 relève de 218100), mais un compte
    GÉNÉRIQUE comme 2180000 ne dit pas de quelle nature physique relève le
    composant : le logiciel ne l'invente pas. Sans cette alerte, les
    montants tombaient dans « Autres immobilisations corporelles » du
    2033-C sans que rien ne le signale — les totaux concordant, aucun
    contrôle de cohérence ne pouvait le détecter.
    """
    del annee
    out = []
    for lib, cpt, vb in conn.execute(
            "SELECT libelle, compte_immo, valeur_brute FROM composant"):
        if plan_immo.resoudre(cpt) is None:
            out.append(Anomalie(AVERTISSEMENT, "COMPTE_IMMO_INCONNU",
                       f"Composant « {lib} » : le compte {cpt} "
                       f"({vb:.2f} €) ne correspond à aucun poste du plan "
                       "d'immobilisations du logiciel. Il sera rangé dans "
                       "« Autres immobilisations corporelles » du 2033-C, "
                       "ce qui n'est probablement pas sa rubrique. "
                       "Rattachez-le au compte qui décrit sa nature "
                       "(terrain, construction, agencement, mobilier)."))
    return out


def c_revision_duree(conn, annee) -> list[Anomalie]:
    """AVERTISSEMENT — une durée a été ALLONGÉE par changement d'estimation
    à compter de cet exercice. Comptablement, la révision prospective est
    la règle (PCG, art. 214-14) ; fiscalement, l'article 39 B du CGI impose
    un amortissement minimum : l'allongement doit être justifié par un
    changement réel de l'utilisation attendue, sans quoi l'écart au
    minimum est perdu."""
    import amortissement as _am
    out = []
    for cid, (effet, _cumul, precedente) in _am.revisions(conn).items():
        if int(effet) != annee:
            continue
        lib, duree = conn.execute("SELECT libelle, duree_annees FROM "
                                  "composant WHERE id=?", (cid,)).fetchone()
        if precedente and duree and duree > precedente:
            out.append(Anomalie(AVERTISSEMENT, "REVISION_DUREE",
                f"« {lib} » : durée portée de {precedente} à {duree} ans par "
                f"changement d'estimation à compter de {annee}, la valeur "
                "nette s'amortissant sur la durée restante. Conservez la "
                "justification du changement d'utilisation attendue : "
                "l'article 39 B du CGI impose un amortissement minimum, et "
                "un allongement sans motif réel en ferait perdre la part "
                "non déduite."))
    return out


def c_cession_hors_logement(conn, annee) -> list[Anomalie]:
    """AVERTISSEMENT — des produits ou valeurs comptables de cession ne se
    rattachent à aucune vente de LOGEMENT : ils restent dans le résultat
    BIC (plus-value professionnelle d'un mobilier vendu seul, par exemple).
    C'est juste pour un mobilier ; c'est une erreur si c'était la vente
    d'un logement saisie autrement que par la fonction Cession — le prix et
    la sortie des locaux doivent alors partager une même pièce."""
    import fiscal as _fiscal
    h = _fiscal.agregats(conn, annee)["cessions_hors_logement"]
    if abs(h["produits"]) < 0.005 and abs(h["vnc"]) < 0.005:
        return []
    pv = round(h["produits"] - h["vnc"], 2)
    return [Anomalie(AVERTISSEMENT, "CESSION_HORS_LOGEMENT",
            f"Cession hors vente de logement en {annee} : {h['produits']:.2f}"
            f" € de prix et {h['vnc']:.2f} € de valeur comptable restent "
            f"dans le résultat LMNP (plus ou moins-value de {pv:.2f} €, "
            "régime des plus-values professionnelles). C'est le traitement "
            "d'un mobilier ou d'un équipement vendu seul. S'il s'agit de la "
            "vente d'un logement, enregistrez-la par « Céder ce bien », ou "
            "rattachez le prix à la sortie des locaux sous une même pièce : "
            "elle relève alors du régime des particuliers.")]


def c_teom_oubliee(conn, annee) -> list[Anomalie]:
    """
    INFO — taxe foncière saisie sans TEOM.

    L'avis de taxe foncière porte les deux : la taxe elle-même et la
    taxe d'enlèvement des ordures ménagères, qui se récupère sur le
    locataire. Saisir l'une sans l'autre est l'oubli le plus courant du
    dépouillement de l'avis.
    """
    tf = conn.execute("SELECT COUNT(*) FROM operation WHERE COALESCE(annulee,0)=0 "
                      "AND exercice_annee=? AND type='taxe_fonciere'",
                      (annee,)).fetchone()[0]
    if not tf:
        return []
    teom = conn.execute("SELECT COUNT(*) FROM operation WHERE COALESCE(annulee,0)=0 "
                        "AND exercice_annee=? AND type='teom'",
                        (annee,)).fetchone()[0]
    if teom:
        return []
    return [Anomalie(INFO, "TEOM_ABSENTE",
            "Taxe foncière saisie sans TEOM : l'avis porte les deux. La "
            "taxe d'enlèvement des ordures ménagères se saisit à part "
            "(elle se récupère sur le locataire) — vérifiez votre avis.")]


CONTROLES = [
    # structurels (bloquants)
    c_equilibre_ecritures,
    c_numerotation_fec,
    c_dates_hors_exercice,
    c_compte_attente,
    c_montants_invalides,
    # qualité de saisie
    c_doublons,
    c_autres_a_requalifier,
    c_depense_immobilisable,
    c_completude_loyers,
    c_sens_comptable,
    c_annuel_multiple,
    c_periode_incoherente,
    c_interets_mal_classes,
    c_emprunt_interets,
    c_emprunt_crd,
    # plausibilité et cohérence fiscale
    c_plausibilite_n1,
    c_postes_habituels_absents,
    c_deficit_menace_par_le_39c,
    c_ventilation_39c_incomplete,
    c_regles_retablies,
    c_retraitement_manuel_majore_le_plafond,
    c_duree_allongee,
    c_loyer_atypique,
    c_an_absents,
    c_an_egaux_cloture,
    c_integrite_exercices_clos,
    c_dotation_vs_plan,
    c_amortissement_vs_plan_cumul,
    c_amortissements_anterieurs,
    c_composant_non_amortissable,
    c_compte_immo_inconnu,
    c_ventilation_incoherente,
    c_teom_oubliee,
    c_cession_hors_logement,
    c_revision_duree,
    c_seuil_lmp,
    # rappels (info)
    c_charges_attendues,
    c_alur_absent,
]


def controler(conn: sqlite3.Connection, annee: int) -> list[Anomalie]:
    """Exécute tous les contrôles et renvoie la liste agrégée des anomalies.

    Chaque contrôle est ISOLÉ. Un contrôle qui échoue — lecture impossible,
    donnée incohérente en base, plan d'amortissement inexploitable — ne doit
    produire ni l'un ni l'autre des deux comportements observés :

      - être avalé par un `except` local et rendre une liste vide, ce qui
        transforme « je n'ai pas pu vérifier » en « rien à signaler ». Le
        déclarant recevait alors une assurance positive sur un cumul
        d'amortissement de 12 000 € qui n'avait pas été contrôlé ;
      - remonter jusqu'ici et faire échouer TOUS les autres contrôles avec
        lui, ce qui prive l'utilisateur des vingt-six verdicts valides.

    Un contrôle en échec devient une anomalie BLOQUANTE qui le nomme : c'est
    la seule réponse honnête, et elle empêche de clôturer sur une
    vérification qui n'a pas eu lieu.
    """
    import operations as _ops
    _ops.assurer_colonne_annulee(conn)
    anomalies: list[Anomalie] = []
    # Un exercice qui n'existe pas ne peut pas être contrôlé. Le rapport
    # concluait « aucune anomalie ✓ » pour une année absente de la base :
    # il prétendait avoir vérifié ce qu'il n'avait pas pu lire.
    if conn.execute("SELECT COUNT(*) FROM exercice WHERE annee=?",
                    (annee,)).fetchone()[0] == 0:
        return [Anomalie(BLOQUANT, "EXERCICE_INEXISTANT",
                         f"L'exercice {annee} n'existe pas dans ce dossier : "
                         "aucun contrôle n'a pu être exécuté. Vérifiez "
                         "l'année demandée, ou ouvrez cet exercice.")]
    for ctl in CONTROLES:
        try:
            anomalies += ctl(conn, annee)
        except Exception as exc:                     # noqa: BLE001
            anomalies.append(Anomalie(
                BLOQUANT, "CONTROLE_IMPOSSIBLE",
                f"Le contrôle « {ctl.__name__} » n'a pas pu être exécuté "
                f"({type(exc).__name__} : {exc}). Ce qu'il vérifie n'est donc "
                "PAS vérifié — ne clôturez pas sans avoir compris pourquoi."))
    ordre = {BLOQUANT: 0, AVERTISSEMENT: 1, INFO: 2}
    return sorted(anomalies, key=lambda a: ordre[a.niveau])


def rapport(conn: sqlite3.Connection, annee: int) -> str:
    """Rapport texte lisible, à consulter avant de figer la liasse."""
    anos = controler(conn, annee)
    if not anos:
        return f"Contrôles {annee} : aucune anomalie. ✓"
    par_niveau = defaultdict(int)
    lignes = [f"Contrôles de cohérence {annee} :"]
    for a in anos:
        par_niveau[a.niveau] += 1
        lignes.append(f"  [{a.niveau:<13}] {a.code:<13} {a.message}")
    resume = ", ".join(f"{n} {niv.lower()}(s)" for niv, n in par_niveau.items())
    lignes.append(f"\nBilan : {resume}.")
    if par_niveau[BLOQUANT]:
        lignes.append("⛔ Des anomalies BLOQUANTES empêchent la clôture.")
    return "\n".join(lignes)


def bloquants(anos: list[Anomalie]) -> list[Anomalie]:
    return [a for a in anos if a.niveau == BLOQUANT]
