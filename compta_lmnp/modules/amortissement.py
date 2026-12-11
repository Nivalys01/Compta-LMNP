# Compta LMNP — Copyright © 2026 Sylvain FAURE et les contributeurs.
# SPDX-License-Identifier: AGPL-3.0-or-later

"""
Jalon J4 — Moteur d'amortissement par composants.

Pour chaque composant : dotation annuelle = valeur_brute / durée, avec prorata
temporis l'année de mise en service et plafonnement la dernière année (la somme
des dotations ne peut dépasser la valeur brute). Le terrain ne s'amortit pas.

Génère l'écriture OD de clôture au 31/12 : pour chaque composant, une paire
681120 (débit) / 281xxx (crédit), au centime, comme le fait un cabinet.

⚠️ Les durées et la méthode (linéaire par composants) relèvent de choix fiscaux :
à faire valider par un expert-comptable.
"""
from __future__ import annotations
import datetime
import sqlite3

import ecritures
import plan_immo
from decimal import Decimal, ROUND_HALF_UP

CONTREPARTIE_DOTATION = "681120"   # Dotation aux amortissements (charge)


def _d(x) -> Decimal:
    return Decimal(str(x))


def _q(x: Decimal) -> Decimal:
    return x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def fraction_prorata(debut: str, fin: str | None = None) -> Decimal:
    """
    Prorata temporis en JOURS RÉELS, base 365, jour de début inclus.

    Convention établie EMPIRIQUEMENT contre les liasses réelless offres payantes
    2023-2025 : elle reproduit les cumuls d'amortissement déclarés des
    13 composants, y compris les acquisitions en cours de mois (Huisseries
    Est du 11/03/2022, OUEST du 25/05/2022, Porte d'entrée du 26/10/2022)
    — là où un prorata au MOIS se trompait de 2 à 6 € par composant.
    Un prorata au mois surévalue l'amortissement d'une entrée de fin de
    mois : c'est un risque de redressement, pas une simple imprécision.

    `fin` par défaut = 31/12 de l'année de `debut` (année de mise en
    service) ; passer une date pour l'année de sortie (cession).
    Plafonné à 1 (années bissextiles).
    """
    d = datetime.date.fromisoformat(debut)
    f = datetime.date.fromisoformat(fin) if fin else datetime.date(d.year, 12, 31)
    jours = (f - d).days + 1                      # jour de début inclus
    if jours <= 0:
        return _d(0)
    return min(_d(jours) / _d(365), _d(1))


def duree_valide(brut) -> int | None:
    """Durée d'amortissement saisie : None (non amortissable), ou un entier
    strictement positif. Lève ValueError, avec le motif, sinon.

    Le champ était lu par `int(x) if x and x != "0" else None` : « -1 »
    passait donc la garde, le composant était créé `amortissable=1` avec un
    plan impossible, son acquisition était comptabilisée, aucune dotation
    n'était jamais générée et le tableau des immobilisations affichait un
    amortissement NÉGATIF. Une durée est un nombre d'années : ni négative,
    ni fractionnaire, ni démesurée.
    """
    brut = str(brut or "").strip().replace(",", ".")
    if not brut or brut == "0":
        return None
    try:
        duree = int(brut)
    except (TypeError, ValueError):
        raise ValueError(
            f"Durée d'amortissement invalide : « {brut} ». Indiquez un "
            "nombre entier d'années (ou 0 pour un bien non amortissable, "
            "comme un terrain).") from None
    if duree < 0:
        raise ValueError(
            f"Durée d'amortissement négative : {duree} an(s). Un "
            "amortissement se répartit sur des années à venir. Indiquez la "
            "durée d'utilisation prévue, ou 0 si le bien ne s'amortit pas.")
    if duree > 120:
        raise ValueError(
            f"Durée d'amortissement de {duree} ans : au-delà de 120 ans, "
            "c'est très probablement une erreur de saisie. Les durées "
            "usuelles vont de 5 ans (mobilier) à 50 ans (gros œuvre).")
    return duree or None


def plan(valeur_brute: float, duree_annees: int, date_mise_service: str) -> list[tuple[int, float]]:
    """Déroule le plan : liste de (année, dotation), de la mise en service à
    l'épuisement de la valeur brute.

    Deux invariants, que la rédaction précédente ne tenait pas toujours :

    1. **La somme des annuités vaut EXACTEMENT la valeur brute.** L'annuité
       était calculée une fois pour toutes et arrondie au centime ; sur une
       valeur que la durée ne divise pas rond, le reliquat n'était nulle
       part. Pire, une annuité inférieure à un demi-centime — 0,24 € sur
       cinquante ans — s'arrondissait à 0,00 €, la boucle n'avançait plus,
       le garde-fou anti-boucle la coupait, et le plan rendu était vide :
       la valeur n'était JAMAIS amortie, sans le moindre signal. Le plan
       descend donc au centime, et la dernière annuité solde le reste.

    2. **Le plan ne dure pas plus que sa durée** — plus une année lorsque
       l'entrée en cours d'année reporte un reliquat. Le cumul des arrondis
       pouvait ajouter une année de 0,01 € après les cinquante prévues.
    """
    valeur = _d(valeur_brute)
    if valeur <= 0 or not duree_annees or duree_annees <= 0:
        return []                      # plan impossible : rien plutôt que faux
    annuelle = max(_q(valeur / _d(duree_annees)), _d("0.01"))
    fraction = fraction_prorata(date_mise_service)
    an0 = int(date_mise_service[:4])
    # Une mise en service au 1er janvier consomme l'année entière : le plan
    # tient alors dans sa durée. Sinon, la fraction non consommée la
    # première année se retrouve sur une année supplémentaire.
    n_annees = duree_annees + (0 if fraction >= 1 else 1)

    out: list[tuple[int, float]] = []
    cumul = _d("0")
    for i in range(n_annees):
        dot = _q(annuelle * fraction) if i == 0 else annuelle
        if i == n_annees - 1 or cumul + dot >= valeur:
            dot = valeur - cumul       # la dernière annuité solde le plan
        if dot <= 0:
            if i == 0:
                # Une mise en service le 31 décembre d'un petit montant
                # donne une première annuité inférieure au demi-centime :
                # le plan s'arrêtait là, VIDE, et le bien n'était jamais
                # amorti (constat H-29). La première année est simplement
                # nulle ; le plan continue.
                continue
            break
        out.append((an0 + i, float(dot)))
        cumul += dot
        if cumul >= valeur:
            break
    return out


def etat(valeur_brute, duree_annees, date_mise_service, annee,
         revision: tuple | None = None) -> tuple[float, float, float]:
    """Renvoie (dotation_de_l_annee, cumul_fin, vnc_fin) pour une année donnée.

    `revision` : (exercice d'effet, cumul constaté à son ouverture, durée
    précédente) d'un CHANGEMENT D'ESTIMATION (`reviser_duree`). Avant
    l'exercice d'effet, le plan d'origine s'applique ; à partir de lui, la
    valeur nette constatée s'amortit sur les années qui restent au nouveau
    plan — prospectivement (PCG, art. 214-14), sans refaire le passé.
    """
    if revision and revision[0] and annee >= int(revision[0]):
        return _etat_revise(valeur_brute, duree_annees, date_mise_service,
                            annee, revision)
    if revision and revision[0] and revision[2]:
        duree_annees = int(revision[2])          # avant l'effet : l'origine
    cumul = 0.0
    dotation = 0.0
    for a, d in plan(valeur_brute, duree_annees, date_mise_service):
        if a <= annee:
            cumul += d
            if a == annee:
                dotation = d
    vnc = round(float(valeur_brute) - cumul, 2)
    return round(dotation, 2), round(cumul, 2), vnc


def _etat_revise(valeur_brute, duree_annees, date_mise_service, annee,
                 revision) -> tuple[float, float, float]:
    """Plan PROSPECTIF à partir de l'exercice d'effet : la VNC constatée
    à l'ouverture de cet exercice, répartie à parts égales jusqu'à la
    dernière année du nouveau plan ; la dernière annuité solde."""
    effet, cumul_effet = int(revision[0]), float(revision[1] or 0.0)
    valeur = _d(valeur_brute)
    nouveau = plan(valeur_brute, duree_annees, date_mise_service)
    fin = max((a for a, _d_ in nouveau), default=effet)
    restantes = max(1, fin - effet + 1)
    vnc_effet = max(_d("0"), valeur - _d(cumul_effet))
    annuelle = _q(vnc_effet / _d(restantes))
    cumul, dotation = _d(cumul_effet), _d("0")
    for i in range(restantes):
        a = effet + i
        if a > annee:
            break
        dot = annuelle if i < restantes - 1 else valeur - cumul
        dot = max(_d("0"), min(dot, valeur - cumul))
        cumul += dot
        if a == annee:
            dotation = dot
    return (round(float(dotation), 2), round(float(cumul), 2),
            round(float(valeur - cumul), 2))


def dotation_deja_comptabilisee(conn: sqlite3.Connection, annee: int
                                ) -> tuple[int, float] | None:
    """(n° d'écriture, montant net) d'une dotation de clôture DÉJÀ présente
    dans l'exercice — typiquement celle d'un FEC rejoué —, ou None.

    Le verrou anti-doublon regarde l'EFFET COMPTABLE, pas la seule présence
    de la pièce : une DAA contre-passée ne compte pas."""
    deja = conn.execute(
        "SELECT ecriture_num FROM ecriture WHERE exercice_annee=? "
        "AND journal_code='OD' AND piece_ref='DAA'", (annee,)).fetchone()
    if deja is None:
        return None
    net = conn.execute(
        "SELECT ROUND(COALESCE(SUM(l.debit - l.credit),0),2) FROM ligne l "
        "JOIN ecriture e ON e.id = l.ecriture_id "
        "WHERE e.exercice_annee=? AND l.compte_num=? "
        "AND COALESCE(l.libelle,'') NOT LIKE 'DAA cession%'",
        (annee, CONTREPARTIE_DOTATION)).fetchone()[0]
    return (deja[0], float(net)) if net > 0.005 else None


def assurer_colonnes_revision(conn: sqlite3.Connection) -> None:
    """Colonnes d'une révision de durée par changement d'estimation, créées
    à la volée (même approche que les colonnes de cession). Sans commit."""
    for colonne, type_ in (("revision_annee", "INTEGER"),
                           ("revision_cumul", "REAL"),
                           ("duree_initiale", "INTEGER")):
        try:
            conn.execute(f"ALTER TABLE composant ADD COLUMN {colonne} {type_}")
        except sqlite3.OperationalError:
            pass                                # déjà présente


def revisions(conn: sqlite3.Connection) -> dict[int, tuple]:
    """{composant_id: (exercice d'effet, cumul à l'effet, durée précédente)}
    des composants révisés. Vide sur une base sans les colonnes."""
    try:
        return {cid: (an, cumul, prec) for cid, an, cumul, prec in
                conn.execute("SELECT id, revision_annee, revision_cumul, "
                             "duree_initiale FROM composant "
                             "WHERE revision_annee IS NOT NULL")}
    except sqlite3.OperationalError:
        return {}


def reviser_duree(conn: sqlite3.Connection, composant_id: int,
                  nouvelle_duree: int, annee_effet: int,
                  commit: bool = True) -> dict:
    """CHANGEMENT D'ESTIMATION de la durée d'un composant, à compter de
    l'exercice `annee_effet` : la valeur nette constatée à son ouverture
    s'amortit sur la durée qui RESTE, sans toucher aux exercices passés.

    À distinguer de la correction d'une erreur de saisie (route « durée »),
    qui recalcule le plan depuis l'origine. Recalculer ainsi une révision
    justifiée tenait les amortissements passés, exacts, pour un excédent :
    0 € de dotation et une anomalie bloquante invitant à les supprimer
    (constat 06 de l'audit comptable du 28/09/2026).
    """
    assurer_colonnes_revision(conn)
    row = conn.execute(
        "SELECT libelle, valeur_brute, duree_annees, date_mise_service, "
        "compte_amort, amortissable, revision_annee, revision_cumul, "
        "duree_initiale FROM composant WHERE id=?",
        (composant_id,)).fetchone()
    if row is None:
        raise ValueError("Composant introuvable.")
    lib, vb, duree, dms, c_amort, amort, r_an, r_cum, r_prec = row
    if not (amort and duree and c_amort):
        raise ValueError(f"« {lib} » n'est pas amorti : un changement "
                         "d'estimation n'a pas d'objet. Corrigez sa durée.")
    nouvelle = duree_valide(nouvelle_duree)
    if not nouvelle:
        raise ValueError("Une révision prospective porte sur une durée non "
                         "nulle ; pour cesser d'amortir, corrigez la durée.")
    statut = conn.execute("SELECT statut FROM exercice WHERE annee=?",
                          (annee_effet,)).fetchone()
    if statut is None or statut[0] != "ouvert":
        raise ValueError(f"L'exercice {annee_effet} n'est pas ouvert : une "
                         "révision s'applique à un exercice en cours, jamais "
                         "à un exercice clos.")
    if dms and int(str(dms)[:4]) >= annee_effet:
        raise ValueError(f"« {lib} » est mis en service en {str(dms)[:4]} : "
                         "rien n'est encore amorti, corrigez simplement sa "
                         "durée.")
    ancienne = (r_an, r_cum, r_prec) if r_an else None
    # Le cumul À L'OUVERTURE de l'exercice d'effet : celui des comptes quand
    # le compte d'amortissement est propre au composant, sinon celui du
    # plan en vigueur.
    seul = conn.execute("SELECT COUNT(*) FROM composant WHERE compte_amort=? "
                        "AND amortissable=1 AND (date_sortie IS NULL OR "
                        "date_sortie='')", (c_amort,)).fetchone()[0] == 1 \
        if _a_colonne(conn, "composant", "date_sortie") else False
    cumul = None
    if seul:
        cumul, _deja = _ouverture_et_dotations(conn, c_amort, annee_effet,
                                               [dms])
    if cumul is None:
        cumul = etat(vb, duree, dms, annee_effet - 1, ancienne)[1]
    cumul = round(min(max(cumul, 0.0), float(vb)), 2)
    # « Durée précédente » : celle en vigueur avant CETTE révision. Une
    # révision antérieure n'est plus décrite que par elle — les exercices
    # qu'elle couvrait sont clos, et leur 2033-C se lit dans les traces.
    conn.execute("UPDATE composant SET duree_annees=?, revision_annee=?, "
                 "revision_cumul=?, duree_initiale=? WHERE id=?",
                 (nouvelle, annee_effet, cumul, duree, composant_id))
    if commit:
        conn.commit()
    dot = etat(vb, nouvelle, dms, annee_effet,
               (annee_effet, cumul, duree))[0]
    return {"libelle": lib, "ancienne_duree": duree, "nouvelle_duree": nouvelle,
            "annee_effet": annee_effet, "cumul_effet": cumul,
            "vnc_effet": round(float(vb) - cumul, 2), "dotation_effet": dot}


def _a_colonne(conn, table: str, colonne: str) -> bool:
    return any(r[1] == colonne for r in conn.execute(
        f"PRAGMA table_info({table})"))


def dotations_exercice(conn: sqlite3.Connection, annee: int, *,
                       a_comptabiliser: bool = False,
                       inclure_soldees: bool = False) -> list[dict]:
    """Dotation de l'exercice par composant amortissable (dotation > 0 seule).

    DEUX LECTURES, et les confondre a coûté cher :

    - par défaut, **ce que le plan prévoit pour l'exercice**, mesuré depuis
      le cumul à son OUVERTURE. C'est une vue stable : elle donne la même
      réponse avant et après que la dotation ait été passée, ce dont
      dépendent tous les lecteurs — contrôles, liasse, projection fiscale ;
    - avec `a_comptabiliser=True`, **ce qu'il reste à écrire**, mesuré
      depuis le cumul tel qu'il se présente AU MOMENT de clôturer. Seule la
      génération de l'écriture s'en sert : c'est ainsi qu'une dotation déjà
      saisie à la main dans l'exercice n'en fait plus générer une seconde.

    Avant une génération, les deux vues coïncident. Après, la première
    continue de dire ce que l'exercice doit porter, la seconde qu'il ne
    reste rien à écrire.

    Chaque ligne porte aussi `dotation_annuelle` (l'annuité de l'exercice,
    quelle que soit la part déjà passée) et `complement` (ce qu'il reste à
    en écrire). `inclure_soldees=True`, avec `a_comptabiliser`, rend aussi
    les composants dont l'annuité est déjà entièrement passée : la clôture
    en a besoin pour tracer le plan.
    """
    # Les composants SORTIS (bien cédé) ne reçoivent plus de dotation de
    # clôture : leur dotation prorata a été passée à la cession.
    # Les dates sont stockées en TEXT AAAA-MM-JJ : elles se comparent
    # directement comme du texte (l'ordre lexicographique coïncide avec
    # l'ordre chronologique), sans CAST ni extraction — plus simple, et
    # utilisable par un index. Requête défensive : la colonne date_sortie
    # n'existe pas sur les bases antérieures à la fonctionnalité cession.
    # Accès unique aux actifs détenus (audit holistique, classe B).
    import actifs
    rows = [(c["id"], c["libelle"], c["valeur_brute"], c["duree_annees"],
             c["date_mise_service"], c["compte_amort"], c["bien_id"])
            for c in actifs.composants_detenus(conn, actifs.cloture(annee),
                                               amortissables=True)]
    # ── La dotation est un MOUVEMENT, pas une annuité ────────────────────
    #
    # `etat()` recalcule le plan à neuf depuis la mise en service et rend
    # l'annuité théorique de l'exercice. Prendre cette annuité telle quelle
    # revient à supposer que la comptabilité suit exactement le plan — ce
    # qui cesse d'être vrai dès qu'une durée est modifiée, qu'une dotation
    # a été saisie à la main, ou qu'un historique a été repris en
    # à-nouveaux. Trois défauts en découlaient, tous du même genre :
    #
    #   - une durée ALLONGÉE faisait repartir le plan sur une annuité plus
    #     faible sans regarder ce qui était déjà en compte ;
    #   - une dotation déjà PASSÉE dans l'exercice (OD manuelle, ou
    #     amortissements repris en AN) n'empêchait pas d'en générer une
    #     seconde, qui s'y ajoutait ;
    #   - une durée RACCOURCIE épuisait le plan alors que les comptes
    #     portaient encore une VNC, et le reste sortait du programme.
    #
    # La dotation de l'exercice est donc ce qu'il faut écrire pour porter
    # le cumul RÉELLEMENT COMPTABILISÉ au cumul que le plan prévoit à la
    # fin de cet exercice — jamais au-delà de la valeur brute. Le plan
    # redevient ainsi une cible, et la comptabilité sa mesure.
    #
    # Le raisonnement se tient par COMPTE d'amortissement, et non par
    # composant : c'est le compte qui est observable. Plusieurs composants
    # peuvent le partager (les trois postes de bâtiment de la ventilation
    # indicative sont tous sur 213150 / 281315), et l'ancien code
    # renonçait alors à toute borne — c'est précisément le cas où deux
    # composants de 8 000 € pouvaient recevoir 19 600 € d'amortissements.
    groupes: dict[str, list] = {}
    for row in rows:
        groupes.setdefault(row[5], []).append(row)
    revs = revisions(conn)

    out = []
    for c_amort, membres in groupes.items():
        theo = []
        for cid, lib, vb, duree, dms, _ca, bien_id in membres:
            dot, cumul, _vnc = etat(vb, duree, dms, annee, revs.get(cid))
            theo.append({"composant_id": cid, "libelle": lib,
                         "compte_amort": c_amort, "bien_id": bien_id,
                         "valeur_brute": round(float(vb), 2),
                         "dotation_theorique": dot,
                         "cumul_theorique": min(cumul, round(float(vb), 2))})
        brut_groupe = round(sum(t["valeur_brute"] for t in theo), 2)
        vise = round(min(sum(t["cumul_theorique"] for t in theo),
                         brut_groupe), 2)
        total_theo = round(sum(t["dotation_theorique"] for t in theo), 2)
        # DEUX GRANDEURS, qu'on confondait : le cumul à l'OUVERTURE des
        # composants encore au bilan, qui décide de l'annuité, et les
        # dotations DÉJÀ PASSÉES dans l'exercice, qu'on en retranche
        # exactement. Mesurer les deux d'un bloc (le solde courant) laissait
        # le seuil de tolérance absorber une vraie dotation intermédiaire
        # — 1 000 € passés au semestre, 2 000 € générés en plus (constat
        # 03 de l'audit comptable) — et rendait la vue stable fausse après
        # la cession d'un bien partageant le compte (constat 09).
        ouv, deja_annee = _ouverture_et_dotations(
            conn, c_amort, annee, [m[4] for m in membres])
        if ouv is None:
            # Lecture impossible (base incomplète, compte absent) : on
            # retombe sur le plan théorique, comportement d'origine.
            total_retenu = total_theo
        else:
            # Le mouvement qui porterait le cumul d'ouverture au cumul visé
            # par le plan, et le maximum absolu : ce qu'il reste avant la
            # valeur brute. Ce second plafond n'a pas d'exception — un
            # actif ne s'amortit jamais au-delà de ce qu'il a coûté.
            cible = round(max(0.0, vise - ouv), 2)
            plafond = round(max(0.0, brut_groupe - ouv), 2)
            # SEUIL DE MATÉRIALITÉ. Suivre la cible en toute circonstance
            # ferait absorber par la dotation de l'année le moindre écart
            # d'arrondi hérité d'un historique repris — quelques euros sur
            # un cumul de cent mille, qui relèvent du constat, pas de la
            # correction automatique. En deçà du seuil, le plan fait donc
            # foi ; au-delà, c'est la comptabilité. Le seuil est celui
            # déjà retenu ailleurs dans le logiciel pour la matérialité
            # d'un écart d'amortissement : 1 € ou 1 % de la valeur brute.
            # Il ne porte que sur l'HISTORIQUE (l'ouverture) : les
            # dotations de l'exercice se retranchent au centime, plus bas.
            # Les écarts tolérés ici restent signalés par les contrôles
            # AMORT_ANTERIEURS et DOTATION_PLAN.
            seuil = max(1.0, 0.01 * brut_groupe)
            if abs(cible - total_theo) <= seuil:
                total_retenu = total_theo
            else:
                # JAMAIS AU-DELÀ DE L'ANNUITÉ DU PLAN. La dotation peut être
                # réduite par la comptabilité, jamais augmentée par elle :
                # rattraper d'office un cumul en retard reviendrait à
                # déduire l'année N un amortissement qui aurait dû l'être
                # en N-1, alors que l'article 39 B du CGI le tient pour
                # IRRÉGULIÈREMENT DIFFÉRÉ, donc définitivement perdu. Un
                # retard se constate et se traite ; il ne se rattrape pas
                # tout seul. C'est l'objet du contrôle `AMORT_CUMUL`.
                total_retenu = min(total_theo, cible)
            total_retenu = round(min(total_retenu, plafond), 2)

        if abs(total_retenu - total_theo) <= 0.005:
            for t in theo:                       # le plan s'applique tel quel
                t["dotation_annuelle"] = t["dotation_theorique"]
                t["cumul_fin"] = t["cumul_theorique"]
        else:
            # Répartition entre les composants du compte, au prorata de
            # leur annuité théorique — à défaut (plan épuisé pour tous),
            # au prorata de leur valeur brute. Pour un compte à composant
            # UNIQUE, le cas de très loin le plus fréquent, la répartition
            # est l'identité et les chiffres sont exacts.
            base = [t["dotation_theorique"] for t in theo]
            if sum(base) <= 0.005:
                base = [t["valeur_brute"] for t in theo]
            _repartir(theo, "dotation_annuelle", total_retenu, base)
            for t in theo:
                # Part du cumul déjà en compte imputée à ce composant :
                # une ESTIMATION dès que le compte est partagé, exacte
                # sinon. Elle ne sert qu'à la trace du plan (2033-C).
                quote = (t["cumul_theorique"] / vise if vise > 0
                         else t["valeur_brute"] / brut_groupe
                         if brut_groupe > 0 else 0.0)
                t["cumul_fin"] = round(min((ouv or 0.0) * quote
                                           + t["dotation_annuelle"],
                                           t["valeur_brute"]), 2)
        # Ce qu'il RESTE à écrire : l'annuité, moins ce que l'exercice
        # porte déjà — réparti comme elle.
        reste = round(max(0.0, total_retenu - deja_annee), 2)
        _repartir(theo, "complement", reste,
                  [t["dotation_annuelle"] for t in theo])
        for t in theo:
            t["dotation"] = (t["complement"] if a_comptabiliser
                             else t["dotation_annuelle"])
            if t["dotation"] > 0.005 or (a_comptabiliser
                                         and t["dotation_annuelle"] > 0.005):
                t["vnc_fin"] = round(t["valeur_brute"] - t["cumul_fin"], 2)
                out.append(t)
    if a_comptabiliser:
        # La génération a besoin de TOUTES les annuités pour tracer le plan
        # (2033-C), même celles déjà entièrement passées ; ses autres
        # lecteurs, des seules lignes qui restent à écrire.
        return out if inclure_soldees else [
            t for t in out if t["dotation"] > 0.005]
    return out


def _repartir(lignes: list[dict], cle: str, total: float,
              base: list[float]) -> None:
    """Répartit `total` entre `lignes` au prorata de `base`, au centime, par
    PLUS FORT RESTE : la somme retombe exactement sur le total, et aucune
    part n'est négative. La dernière ligne absorbait l'arrondi et pouvait
    valoir −0,01 € (constat H-30) ; `fiscal._repartir` avait été corrigé,
    pas son homonyme."""
    total_base = sum(b for b in base if b > 0)
    if total_base <= 0 or not lignes:
        for t in lignes:
            t[cle] = 0.0
        return
    centimes = int(round(total * 100))
    exacts = [centimes * max(b, 0.0) / total_base for b in base]
    parts = [int(e) if centimes >= 0 else -int(-e) for e in exacts]
    reste = centimes - sum(parts)
    ordre = sorted(range(len(lignes)),
                   key=lambda i: (-(abs(exacts[i]) - abs(parts[i])), i))
    pas = 1 if reste >= 0 else -1
    for i in ordre[:abs(reste)]:
        parts[i] += pas
    for t, p in zip(lignes, parts):
        t[cle] = round(p / 100, 2)


def dotations_de_l_exercice(conn: sqlite3.Connection,
                            compte_amort: str | None, annee: int) -> float:
    """Dotations DÉJÀ passées sur ce compte dans l'exercice : écritures hors
    à-nouveaux portant une charge 68, nettes de leurs contre-passations.
    Les dotations de cession (DAA-CESSION-<bien>, DAA-SORTIE-<composant>)
    n'en sont pas : elles appartiennent au composant sorti, que sa sortie
    solde."""
    if not compte_amort:
        return 0.0
    r = conn.execute(
        "SELECT COALESCE(ROUND(SUM(l.credit - l.debit), 2), 0) FROM ligne l "
        "JOIN ecriture e ON e.id = l.ecriture_id "
        "WHERE l.compte_num = ? AND e.exercice_annee = ? "
        "AND e.journal_code <> 'AN' "
        "AND COALESCE(e.piece_ref, '') NOT LIKE 'DAA-CESSION-%' "
        "AND COALESCE(e.piece_ref, '') NOT LIKE 'DAA-SORTIE-%' "
        "AND EXISTS (SELECT 1 FROM ligne l2 WHERE l2.ecriture_id = e.id "
        "            AND l2.compte_num LIKE '68%')",
        (compte_amort, annee)).fetchone()
    return float(r[0] or 0.0)


def _ouverture_et_dotations(conn, compte_amort, annee: int,
                            dates_mise_service) -> tuple[float | None, float]:
    """(cumul d'ouverture des composants ENCORE au bilan, dotations déjà
    passées dans l'exercice) pour un compte d'amortissement.

    Le solde courant moins les dotations de l'exercice : c'est l'ouverture,
    diminuée de ce qu'une cession de l'exercice a soldé — la part du bien
    vendu ne fait plus partie de ce qui s'amortit. (None, 0) si le compte
    ne se lit pas et que l'ouverture n'est pas certaine."""
    courant = _cumul_comptabilise(conn, compte_amort, annee)
    if courant is None:
        return (0.0 if ouverture_certaine(dates_mise_service, annee)
                else None), 0.0
    deja = dotations_de_l_exercice(conn, compte_amort, annee)
    return round(courant - deja, 2), deja


def cumul_ouverture(conn: sqlite3.Connection, compte_amort: str | None,
                    annee: int) -> float | None:
    """Cumul d'amortissement en compte à l'OUVERTURE de `annee`, c'est-à-dire
    avant toute dotation de cet exercice.

    Distinct de `_cumul_comptabilise`, qui rend le cumul tel qu'il se
    présente AU MOMENT de clôturer — lequel inclut la dotation de l'année
    dès qu'elle est passée. Les contrôles qui comparent l'historique au
    plan ont besoin du premier ; le moteur de dotation, du second.

    Ce sont les à-nouveaux de l'exercice qui portent cette ouverture. À
    défaut d'à-nouveaux, on lit la clôture du dernier exercice clos.
    """
    if not compte_amort:
        return None
    r = conn.execute(
        "SELECT ROUND(SUM(l.credit - l.debit), 2) FROM ligne l "
        "JOIN ecriture e ON e.id = l.ecriture_id "
        "WHERE l.compte_num = ? AND e.exercice_annee = ? "
        "AND e.journal_code = 'AN'", (compte_amort, annee)).fetchone()
    if r is not None and r[0] is not None:
        return float(r[0])
    prec = _dernier_exercice_clos(conn, annee)
    if prec is None:
        return None            # ouverture inconnue : voir ci-dessous
    r = conn.execute(
        "SELECT COALESCE(ROUND(SUM(l.credit - l.debit), 2), 0) FROM ligne l "
        "JOIN ecriture e ON e.id = l.ecriture_id "
        "WHERE l.compte_num = ? AND e.exercice_annee = ?",
        (compte_amort, prec)).fetchone()
    return float(r[0]) if r else 0.0


def ouverture_certaine(dates_mise_service, annee: int) -> bool:
    """Vrai si l'ouverture de `annee` ne peut RIEN porter pour ces
    composants : tous sont mis en service pendant l'exercice ou après.

    Sans cela, un premier exercice sans historique antérieur en base est
    tenu pour « historique inconnu », et toute comparaison au plan est
    abandonnée — y compris quand il n'y a rien à connaître, l'actif
    n'existant pas avant. C'est ce qui faisait taire le contrôle du
    minimum d'amortissement sur une clôture sans dotation.
    """
    annees = [int(str(d)[:4]) for d in dates_mise_service if d]
    return bool(annees) and min(annees) >= annee


def _dernier_exercice_clos(conn: sqlite3.Connection, annee: int) -> int | None:
    return conn.execute(
        "SELECT MAX(e.exercice_annee) FROM ecriture e "
        "JOIN exercice x ON x.annee = e.exercice_annee "
        "WHERE e.exercice_annee < ? AND x.statut = 'clos'",
        (annee,)).fetchone()[0]


def _cumul_comptabilise(conn: sqlite3.Connection, compte_amort: str | None,
                        annee: int) -> float | None:
    """Cumul d'amortissement RÉELLEMENT écrit sur le compte, tel qu'il se
    présente au moment de clôturer `annee`.

    Renvoie None quand la base ne contient pas l'historique (voir plus
    bas). Une lecture en ÉCHEC n'est plus confondue avec ce cas : elle
    lève, au lieu de faire retomber en silence sur le plan théorique
    (audit holistique H-14, classe D).

    Deux pièges de lecture, dans ce schéma :

    1. Ne PAS additionner tous les exercices. Les à-nouveaux de chaque
       année reportent déjà le solde de la précédente : la somme
       doublerait le cumul.
    2. Lire l'exercice COURANT, et non le dernier exercice clos, dès qu'il
       est mouvementé. C'est là que se trouvent les amortissements repris
       en à-nouveaux — y compris sur un tout premier exercice, où il
       n'existe aucun antérieur — et les dotations déjà saisies à la main.
       Les ignorer, c'était en générer une seconde par-dessus.

    L'exercice courant fait donc foi lorsque le compte y est mouvementé,
    ce qui suppose l'exercice ouvert avec ses à-nouveaux — ce que le
    contrôle `AN_ABSENTS` vérifie par ailleurs. À défaut, on se rabat sur
    le dernier exercice clos antérieur.

    ET SURTOUT : « rien n'a été comptabilisé » n'est pas « on ne sait
    pas ». Sans aucun exercice clos antérieur ni mouvement sur le compte,
    la base ne CONTIENT simplement pas l'historique — un dossier repris à
    partir de 2026 pour un bien mis en service en 2020. Rendre 0 dans ce
    cas ferait conclure à six années d'amortissement omises, et le moteur
    les rattraperait toutes d'un coup. On rend donc None : aucune borne,
    le plan s'applique tel quel, comme avant.
    """
    if not compte_amort:
        return None
    def solde(an: int) -> float | None:
        r = conn.execute(
            "SELECT ROUND(SUM(l.credit - l.debit), 2) FROM ligne l "
            "JOIN ecriture e ON e.id = l.ecriture_id "
            "WHERE l.compte_num = ? AND e.exercice_annee = ?",
            (compte_amort, an)).fetchone()
        return None if r is None or r[0] is None else float(r[0])

    courant = solde(annee)
    if courant is not None:
        return courant
    prec = _dernier_exercice_clos(conn, annee)
    return None if prec is None else (solde(prec) or 0.0)


# ── Ventilation initiale d'un bien ─────────────────────────────────────────
# Un prix d'acquisition n'est pas une masse unique : chaque composante se
# déprécie à son rythme, et c'est cette décomposition qui fait tout
# l'intérêt fiscal du réel. Faute de la proposer, le logiciel laissait
# l'utilisateur créer des composants au fil de l'eau, sans garantie que
# leur somme corresponde au prix payé (constat d'usage).
#
# Les PARTS ci-dessous sont des ordres de grandeur usuels, à ajuster : la
# répartition doit refléter la réalité du bien et les pièces de
# l'acquisition. Les DURÉES suivent les usages admis par l'administration
# (BOI-ANNX-000115), qui restent eux aussi indicatifs.
VENTILATION_INDICATIVE = [
    {"cle": "terrain", "libelle": "Terrain", "categorie": "Terrain",
     "part": 0.15, "duree": 0, "compte_immo": "211550",
     "note": "Jamais amortissable. Sa quote-part figure souvent dans "
             "l'acte ou peut s'estimer d'après les valeurs foncières "
             "locales."},
    {"cle": "gros_oeuvre", "libelle": "Gros œuvre / structure",
     "categorie": "Bâtiment", "part": 0.45, "duree": 50,
     "compte_immo": "213150",
     "note": "Murs, planchers, charpente : la part la plus longue à "
             "amortir."},
    {"cle": "facade", "libelle": "Façade / étanchéité / toiture",
     "categorie": "Bâtiment", "part": 0.10, "duree": 25,
     "compte_immo": "213150",
     "note": "Enveloppe du bâtiment, renouvelée plus souvent que la "
             "structure."},
    {"cle": "installations", "libelle": "Installations techniques",
     "categorie": "Bâtiment", "part": 0.15, "duree": 20,
     "compte_immo": "213150",
     "note": "Chauffage, électricité, plomberie, ventilation."},
    {"cle": "agencements", "libelle": "Agencements intérieurs",
     "categorie": "Agencement", "part": 0.10, "duree": 15,
     "compte_immo": "218100",
     "note": "Cloisons, revêtements, cuisine intégrée, salle de bains."},
    {"cle": "mobilier", "libelle": "Mobilier et électroménager",
     "categorie": "Mobilier", "part": 0.05, "duree": 8,
     "compte_immo": "218400",
     "note": "Ce qui fait le « meublé ». Durée courte : 5 à 10 ans selon "
             "la nature. À isoler du bâti, sans quoi il s'amortit sur "
             "des décennies au lieu de quelques années."},
]


# Les postes qui se DÉDOUBLENT. Un logement meublé n'a pas « un » mobilier
# amorti sur une durée unique : un lave-linge se renouvelle en 5 ans, un lit
# en 10, une cuisine intégrée en 15. Tant que la ventilation n'offrait
# qu'une ligne par poste, il fallait choisir une durée moyenne pour
# l'ensemble — c'est-à-dire renoncer à ce que la décomposition apporte.
# L'utilisateur ajoute donc autant de lignes « Mobilier » ou « Agencements »
# qu'il a de durées distinctes à déclarer.
POSTES_DEDOUBLABLES = ("agencements", "mobilier")


def montant_ventilation(brut: str, poste: str) -> float:
    """Lit un montant du formulaire de ventilation, ou dit pourquoi il ne
    l'est pas. Une case vide vaut zéro : le poste est simplement ignoré."""
    brut = (brut or "").strip()
    if not brut:
        return 0.0
    try:
        montant = float(brut.replace(",", ".").replace(" ", ""))
    except ValueError:
        raise ValueError(
            f"« {poste} » : « {brut} » n'est pas un montant. Attendu un "
            "nombre en euros (ex. 52000 ou 52000,50), ou une case vide pour "
            "ignorer ce poste.") from None
    if montant > 1e12:
        raise ValueError(
            f"« {poste} » : montant hors de proportion "
            f"({montant:,.0f} €). Vérifiez la saisie.".replace(",", " "))
    return montant


def postes_ventilation(form) -> list[dict]:
    """
    Les composants à créer, lus dans le formulaire de ventilation initiale.

    Deux familles de champs, et une seule liste en sortie :
      - `montant_<clé>` / `duree_<clé>` — les six postes indicatifs, un par
        clé de VENTILATION_INDICATIVE ;
      - `sup_cle` / `sup_libelle` / `sup_montant` / `sup_duree` — les lignes
        AJOUTÉES par l'utilisateur sur un poste dédoublable, en listes
        parallèles (plusieurs champs de même nom dans le formulaire).

    Chaque poste retourné porte {'libelle', 'categorie', 'compte_immo',
    'montant', 'duree'} — `duree` à None pour ce qui ne s'amortit pas.
    """
    modeles = {x["cle"]: x for x in VENTILATION_INDICATIVE}

    def duree_de(brut):
        brut = (brut or "").strip()
        return int(brut) if brut and brut != "0" else None

    postes = []
    for ligne in VENTILATION_INDICATIVE:
        montant = montant_ventilation(form.get(f"montant_{ligne['cle']}", ""),
                                      ligne["libelle"])
        if montant <= 0:
            continue                  # poste laissé vide : simplement ignoré
        postes.append({"libelle": ligne["libelle"],
                       "categorie": ligne["categorie"],
                       "compte_immo": ligne["compte_immo"],
                       "montant": montant,
                       "duree": duree_de(form.get(f"duree_{ligne['cle']}", ""))})

    listes = getattr(form, "getlist", lambda _nom: [])
    cles, libelles = listes("sup_cle"), listes("sup_libelle")
    montants, durees = listes("sup_montant"), listes("sup_duree")
    for rang, cle in enumerate(cles):
        modele = modeles.get(cle)
        if modele is None or cle not in POSTES_DEDOUBLABLES:
            raise ValueError(f"Poste supplémentaire inconnu : « {cle} ».")
        def rang_ou_vide(liste, rang=rang):
            return liste[rang] if rang < len(liste) else ""
        libelle = (rang_ou_vide(libelles).strip() or modele["libelle"])
        montant = montant_ventilation(rang_ou_vide(montants), libelle)
        if montant <= 0:
            continue
        postes.append({"libelle": libelle,
                       "categorie": modele["categorie"],
                       "compte_immo": modele["compte_immo"],
                       "montant": montant,
                       "duree": duree_de(rang_ou_vide(durees))})
    return postes


def normaliser_quote_part(valeur, prix_total: float | None = None):
    """
    Interprète une quote-part de terrain saisie librement.

    Le champ attend une FRACTION (0,09 pour 9 %). Trois saisies plausibles
    étaient jusqu'ici ignorées SANS UN MOT — la ventilation retombait alors
    sur sa part indicative de 15 %, ce qui fausse l'amortissement puisque
    le terrain n'est pas amortissable :
      - un pourcentage (9 ou 7,35) ;
      - un montant en euros (8 600) ;
      - la valeur 1, refusée par la borne stricte.
    On les reconnaît désormais, plutôt que de deviner en silence.

    Renvoie (fraction, mention) — mention non vide si la saisie a été
    réinterprétée, pour pouvoir le DIRE à l'utilisateur.
    """
    if valeur in (None, ""):
        return None, ""
    try:
        v = float(str(valeur).replace(",", "."))
    except (TypeError, ValueError):
        return None, ""
    if v < 0:
        return None, ""
    if v == 0:
        # Zéro n'est pas « rien ». Renseigner 0 est une AFFIRMATION — le
        # bien ne comporte pas de quote-part de terrain — et elle était
        # traitée comme une absence de saisie : la proposition retombait
        # sur sa part indicative de 15 %, soit 15 000 € sortis de la base
        # amortissable sur un prix de 100 000 €, en contradiction avec ce
        # qui venait d'être saisi.
        return 0.0, ""
    if 0 < v <= 1:
        return v, ""
    if v <= 100:
        return v / 100, (f"quote-part lue comme {v:g} %, soit "
                         f"{v / 100:.4f}".rstrip("0").rstrip(".") + ")")
    if prix_total and 0 < v < prix_total:
        return v / prix_total, (f"quote-part lue comme un montant de "
                                f"{v:,.2f} €".replace(",", " ") + ")")
    return None, ""


def ventilation_proposee(prix_total: float,
                         quote_part_terrain: float | None = None) -> list[dict]:
    """Pré-remplit la ventilation à partir du prix payé.

    Si la quote-part de terrain est connue (elle figure souvent dans
    l'acte), elle prime sur la part indicative et le reste se répartit
    proportionnellement sur les autres postes : mieux vaut une donnée
    réelle qu'une moyenne.
    """
    lignes = [dict(x) for x in VENTILATION_INDICATIVE]
    quote_part_terrain, _mention = normaliser_quote_part(quote_part_terrain,
                                                         prix_total)
    # Borne HAUTE incluse : une quote-part de 1 (terrain nu) était rejetée
    # par une comparaison stricte et retombait sur la part indicative.
    fournie = (quote_part_terrain is not None
               and 0 <= quote_part_terrain <= 1)
    if fournie:
        reste = 1 - quote_part_terrain
        # `reste` vaut 1 quand la quote-part est nulle : tout le prix se
        # répartit alors sur les postes amortissables.
        autres = sum(x["part"] for x in lignes if x["cle"] != "terrain")
        for x in lignes:
            x["part"] = (quote_part_terrain if x["cle"] == "terrain"
                         else x["part"] / autres * reste if autres else 0.0)
    for x in lignes:
        x["montant"] = round(prix_total * x["part"], 2)
    # L'arrondi ne doit pas faire perdre ou inventer des euros — mais il ne
    # doit pas non plus déplacer la QUOTE-PART FOURNIE PAR L'UTILISATEUR.
    #
    # Deux défauts se combinaient. Les proportions des autres postes étaient
    # arrondies à quatre décimales avant d'être appliquées au prix : sur
    # 100 000 €, cela suffit à créer un écart de plusieurs euros. Puis cet
    # écart était absorbé par la ligne au plus gros montant — le terrain,
    # justement, quand sa quote-part est élevée. Résultat : 13 € ajoutés au
    # terrain NON AMORTISSABLE, contre la quote-part lue dans l'acte, et
    # autant de potentiel amortissable en moins.
    #
    # Les proportions ne sont donc plus arrondies (seuls les montants le
    # sont), et le centime résiduel est absorbé par le plus gros poste
    # AMORTISSABLE : la donnée réelle prime sur la clé de répartition, qui
    # n'est qu'indicative.
    ecart = round(prix_total - sum(x["montant"] for x in lignes), 2)
    if ecart:
        absorbables = [x for x in lignes
                       if not (fournie and x["cle"] == "terrain")]
        cible = max(absorbables or lignes, key=lambda x: x["montant"])
        cible["montant"] = round(cible["montant"] + ecart, 2)
    return lignes


def _tracer(conn, annuites: list[dict], annee: int) -> None:
    """Trace du plan (tableau 2033-C) : l'ANNUITÉ de l'exercice, pas le
    seul complément généré. Une dotation de 600 € passée au semestre puis
    complétée de 600 € à la clôture laissait 600 € dans la trace, que la
    2033-C lisait comme la dotation de l'année (constat 02)."""
    for d in annuites:
        conn.execute(
            "INSERT OR REPLACE INTO plan_amortissement "
            "(composant_id, exercice_annee, dotation, cumul_fin, vnc_fin) "
            "VALUES (?,?,?,?,?)",
            (d["composant_id"], annee, d["dotation_annuelle"],
             d["cumul_fin"], d["vnc_fin"]))


def generer_cloture(conn: sqlite3.Connection, annee: int, date_cloture: str | None = None,
                    commit: bool = True) -> dict:
    """
    Crée l'écriture OD de dotation au 31/12 (681120 / 281xxx par composant).

    Garde-fou : refuse si une dotation existe déjà pour l'exercice (une
    seconde écriture DAA doublerait la charge d'amortissement).
    `commit=False` : laisse la transaction ouverte (clôture atomique).
    """
    # Le verrou anti-doublon regarde l'EFFET COMPTABLE, pas la seule
    # présence de la pièce. Une DAA proprement contre-passée laisse son
    # écriture d'origine en place pour un effet net nul : le verrou
    # bloquait alors définitivement toute reprise, sans dire pourquoi, et
    # l'exercice se clôturait sans aucun amortissement. La pièce existe,
    # l'amortissement non — ce sont deux choses.
    deja = dotation_deja_comptabilisee(conn, annee)
    if deja is not None:
        raise ValueError(f"Dotation aux amortissements déjà générée pour "
                         f"{annee} (écriture OD n°{deja[0]}, "
                         f"{deja[1]:.2f} €). Si elle provient d'un FEC "
                         "repris, cochez « La dotation figure déjà dans les "
                         "écritures » pour clôturer sans en générer une "
                         "seconde.")
    date_cloture = date_cloture or f"{annee}-12-31"
    # Vue « ce qu'il RESTE à écrire » : une dotation déjà passée dans
    # l'exercice — OD manuelle, ou amortissements repris en à-nouveaux sur
    # un premier exercice — était ignorée, et la génération en ajoutait une
    # seconde par-dessus. Sur un composant d'un an déjà doté de 12 000 €,
    # le compte d'amortissement finissait à 24 000 € pour 12 000 € de brut.
    annuites = dotations_exercice(conn, annee, a_comptabiliser=True,
                                  inclure_soldees=True)
    dotations = [d for d in annuites if d["dotation"] > 0.005]
    if not dotations:
        _tracer(conn, annuites, annee)
        if commit:
            conn.commit()
        return {"ecriture_id": None, "total": 0.0, "nb_composants": 0}

    # Garde-fou : un composant amortissable sans compte d'amortissement
    # produisait une ligne à compte NULL, donc une IntegrityError SQLite
    # illisible en pleine clôture. On nomme le coupable et le geste.
    # Le compte d'amortissement doit être CELUI DU PLAN pour le compte
    # d'immobilisation du composant. Sa seule présence était tenue pour
    # suffisante : un terrain portant par erreur un compte de mobilier
    # recevait une dotation en bonne et due forme, et rien ne la
    # contredisait — ni le contrôle, ni la clôture.
    incoherents = []
    for d in dotations:
        c_immo = conn.execute("SELECT compte_immo FROM composant WHERE id=?",
                              (d["composant_id"],)).fetchone()
        immo = c_immo[0] if c_immo else ""
        attendu = plan_immo.compte_amortissement(immo)
        if not plan_immo.amortissement_coherent(immo, d["compte_amort"]):
            incoherents.append(
                f"« {d['libelle']} » (immobilisation {c_immo[0] if c_immo else '?'}"
                f" → amortissement {d['compte_amort']}, attendu "
                f"{attendu or 'aucun : ce compte ne s’amortit pas'})")
    if incoherents:
        raise ValueError(
            "Clôture impossible : le compte d'amortissement ne correspond "
            "pas au compte d'immobilisation pour " + ", ".join(incoherents)
            + ". La dotation irait sur un poste étranger au bien. Corrigez "
              "ces composants dans la page Immobilisations.")

    orphelins = [d["libelle"] for d in dotations if not d["compte_amort"]]
    if orphelins:
        raise ValueError(
            "Clôture impossible : le(s) composant(s) "
            + ", ".join(f"« {x} »" for x in orphelins)
            + " ont une durée d'amortissement mais aucun compte "
              "d'amortissement — c'est le cas d'un terrain, qui ne "
              "s'amortit pas. Corrigez-les dans la page Immobilisations "
              "(durée à 0), puis relancez la clôture.")

    libelles_bien = dict(conn.execute("SELECT id, libelle FROM bien").fetchall())
    lignes: list[tuple] = []
    total_check = 0.0
    for d in dotations:
        bien_lib = libelles_bien.get(d["bien_id"], "")
        lib = f"DAA - {d['libelle']} - {bien_lib}"
        lignes.append((CONTREPARTIE_DOTATION, d["dotation"], 0.0, lib))
        lignes.append((d["compte_amort"], 0.0, d["dotation"], lib))
        total_check += d["dotation"]
    r = ecritures.inserer(conn, journal="OD", date=date_cloture, annee=annee,
                          piece_ref="DAA", libelle="Dotation aux amortissements",
                          lignes=lignes, commit=False)
    eid, num = r["ecriture_id"], r["ecriture_num"]
    _tracer(conn, annuites, annee)
    total = sum(d["dotation"] for d in dotations)

    if commit:
        conn.commit()
    return {"ecriture_id": eid, "ecriture_num": num, "total": round(total, 2),
            "nb_composants": len(dotations)}
