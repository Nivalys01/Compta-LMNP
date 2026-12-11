# Compta LMNP — Copyright © 2026 Sylvain FAURE et les contributeurs.
# SPDX-License-Identifier: AGPL-3.0-or-later

"""
Insertion d'écritures en partie double — point de passage UNIQUE.

Toutes les créations d'écritures (saisie, acquisitions, à-nouveaux,
affectation du résultat, injections des audits) passent par `inserer()`, qui
garantit les invariants du FEC A47 A-1 :

  - numérotation séquentielle par exercice (sauf numéro imposé) ;
  - PieceDate et ValidDate alignées sur la date d'écriture, sauf celles
    qu'un FEC repris apporte et qu'il faut conserver telles quelles ;
  - équilibre débit/crédit vérifié AVANT insertion (rejet au centime),
    désactivable uniquement pour les injections d'anomalies volontaires
    des audits (verifier_equilibre=False).
"""
from __future__ import annotations

import math
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

TOL = 0.005

# Caractères interdits dans tout champ texte : voir `grammaire.texte_fec`
# (tout caractère de contrôle ou séparateur de ligne Unicode).


@contextmanager
def transaction(conn: sqlite3.Connection, nom: str) -> Iterator[None]:
    """Tout ou rien, sans jamais terminer la transaction d'un APPELANT.

    Sans transaction ouverte : BEGIN IMMEDIATE, puis commit, ou rollback
    sur exception — le geste est autonome et prend le verrou d'écriture
    AVANT de lire ce qui l'autorise.

    Dans la transaction d'un appelant : un SAVEPOINT, relâché en cas de
    succès et annulé seul en cas d'échec. Ni commit ni rollback de
    l'ensemble : c'est à l'appelant d'en décider. Trois mutations
    validaient ou annulaient tout de même la transaction de leur appelant
    — un loyer de 123 € « annulé » par son rollback survivait en case 218
    (constat W-01).

    Un SAVEPOINT ne prend aucun verrou : si l'appelant a ouvert un simple
    BEGIN (différé), une autre connexion pouvait encore écrire entre notre
    lecture et notre écriture. Une écriture qui ne touche aucune ligne suffit
    à SQLite pour réserver la base : le verrou est donc pris ici aussi,
    avant toute lecture du geste.
    """
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            conn.rollback()
            raise
        conn.commit()
        return
    conn.execute("UPDATE exercice SET annee = annee WHERE 0")
    conn.execute(f"SAVEPOINT {nom}")
    try:
        yield
    except BaseException:
        conn.execute(f"ROLLBACK TO SAVEPOINT {nom}")
        conn.execute(f"RELEASE SAVEPOINT {nom}")
        raise
    conn.execute(f"RELEASE SAVEPOINT {nom}")


def _sans_cars_interdits(valeur: str, ou: str) -> None:
    # La règle est celle de `grammaire.texte_fec` : TOUT caractère de
    # contrôle ou séparateur de ligne Unicode, et non les trois seuls que
    # l'on avait pensé à lister. Le lecteur FEC découpe sur les onze
    # séparateurs de `str.splitlines()` : un U+2028 collé depuis un PDF
    # passait ici et rendait le FEC illisible par le logiciel (H-09).
    import grammaire
    grammaire.texte_fec(valeur, ou)


def _verifier_conformite_fec(conn: sqlite3.Connection, *, journal: str,
                             date: str, annee: int, libelle: str,
                             piece_ref: str,
                             lignes: list) -> None:
    """
    Conformité par construction : rejette AVANT insertion toute écriture qui
    rendrait le FEC non conforme (art. A47 A-1). Chaque règle ici a son miroir
    dans valider_fec.py — le guichet garantit ce que le validateur exige, pour
    qu'un FEC produit par le logiciel soit conforme par construction et non
    par vérification a posteriori.
    """
    # 1. Colonnes obligatoires non vides (EcritureLib, PieceRef, JournalCode).
    #    Un champ réduit à des espaces est vide au sens DGFiP.
    if not (libelle or "").strip():
        raise ValueError("Le libellé de l'écriture est obligatoire "
                         "(colonne EcritureLib du FEC).")
    if not (piece_ref or "").strip():
        raise ValueError("La référence de pièce est obligatoire "
                         "(colonne PieceRef du FEC).")
    if not (journal or "").strip():
        raise ValueError("Le code journal est obligatoire.")

    # 2. Date d'écriture : format AAAA-MM-JJ réel ET dans l'exercice déclaré.
    # Forme CANONIQUE exigée : `2024-6-1`, des espaces ou des chiffres
    # pleine largeur passaient, et le FEC portait une date invalide (H-13).
    import grammaire
    try:
        grammaire.date_iso(date if isinstance(date, str) else None,
                           "Date d'écriture")
    except ValueError:
        raise ValueError(f"Date d'écriture invalide : {date!r} "
                         "(format attendu AAAA-MM-JJ).") from None
    annee_date = int(date[:4])
    if annee_date != annee:
        raise ValueError(f"La date d'écriture ({date}) est hors de l'exercice "
                         f"{annee} : une écriture doit être datée dans son "
                         "propre exercice (cohérence FEC).")

    # 3. Partie double : au moins deux lignes (une seule romprait la partie
    #    double, contrôle DGFiP « écriture à une seule ligne »).
    if len(lignes) < 2:
        raise ValueError("Une écriture comptable doit comporter au moins deux "
                         "lignes (partie double).")
    # 3 bis. Aucune ligne sans montant : une ligne à zéro au débit ET au
    #    crédit n'enregistre rien, et une écriture qui n'en porte que de
    #    telles est une écriture vide (constat H-15).
    for lg in lignes:
        if abs(lg[1]) < TOL and abs(lg[2]) < TOL:
            raise ValueError(f"Ligne sans montant sur le compte {lg[0]} : une "
                             "ligne d'écriture porte un débit ou un crédit.")

    # 4. Aucun caractère de structure dans les champs texte libres.
    _sans_cars_interdits(libelle, "Le libellé de l'écriture")
    _sans_cars_interdits(piece_ref, "La référence de pièce")
    for lg in lignes:
        lib_ligne = lg[3] if len(lg) > 3 else ""
        _sans_cars_interdits(lib_ligne, f"Le libellé de la ligne {lg[0]}")
        for nom, valeur in (lg[4] if len(lg) > 4 else {}).items():
            _sans_cars_interdits(str(valeur or ""),
                                 f"Le champ {nom} de la ligne {lg[0]}")


def prochain_num(conn: sqlite3.Connection, annee: int) -> int:
    return conn.execute(
        "SELECT COALESCE(MAX(ecriture_num),0)+1 FROM ecriture WHERE exercice_annee=?",
        (annee,)).fetchone()[0]


# Champs FEC facultatifs qu'une ligne peut porter en plus de son libellé,
# avec leur colonne en base. Ils viennent d'un FEC repris : lettrage,
# identification auxiliaire, montant en devise. La comptabilité native ne
# les emploie pas — raison pour laquelle ils n'étaient pas transmis — mais
# les effacer d'un fichier de cabinet qui les renseigne, c'est perdre
# l'identification du tiers et le lettrage du document remis.
CHAMPS_LIGNE = ("comp_aux_num", "comp_aux_lib", "ecriture_let", "date_let",
                "montant_devise", "idevise")


def inserer(conn: sqlite3.Connection, *, journal: str, date: str, annee: int,
            libelle: str, lignes: list[tuple],
            piece_ref: str = "NA", num: int | None = None,
            piece_date: str | None = None, valid_date: str | None = None,
            verifier_equilibre: bool = True, verifier_conformite: bool = True,
            commit: bool = True) -> dict:
    """
    Insère une écriture et ses lignes
    [(compte, débit, crédit[, libellé[, champs FEC]]), …] — le libellé de
    ligne, optionnel, remplace celui de l'écriture ; les `champs FEC`,
    optionnels, sont un dict des colonnes de CHAMPS_LIGNE (lettrage,
    auxiliaires, devise) conservées telles quelles depuis un FEC repris.

    `piece_date` et `valid_date` valent la date d'écriture par défaut, ce
    qui est le cas de toute écriture SAISIE ici. Une écriture REJOUÉE
    depuis un FEC externe apporte les siennes : les écraser par la date
    d'écriture modifiait des dates de preuve — celle de la pièce
    justificative et celle de la validation — dans un document censé être
    repris à l'identique.

    Renvoie {'ecriture_id', 'ecriture_num'}.
    """
    lignes = [(lg[0], lg[1], lg[2], lg[3] if len(lg) > 3 else libelle,
               dict(lg[4]) if len(lg) > 4 and lg[4] else {})
              for lg in lignes]
    if not lignes:
        raise ValueError("Écriture sans ligne.")
    for cpt, d, c, _l, extra in lignes:
        # NaN/inf traversent les comparaisons d'équilibre (nan > TOL est faux)
        # et corrompraient le FEC : rejet inconditionnel, même pour les
        # injections d'anomalies volontaires (verifier_equilibre=False).
        if not (math.isfinite(d) and math.isfinite(c)):
            raise ValueError(f"Montant non fini sur le compte {cpt} : "
                             f"débit {d!r} / crédit {c!r}.")
        inconnus = set(extra) - set(CHAMPS_LIGNE)
        if inconnus:
            raise ValueError(f"Champ de ligne inconnu : "
                             f"{', '.join(sorted(inconnus))}.")

    # L'équilibre se vérifie sur les montants QUI SERONT INSCRITS, donc sur
    # les lignes déjà arrondies au centime. Le contrôle portait sur la somme
    # des montants bruts, arrondie une seule fois à la fin, alors que
    # l'insertion arrondit CHAQUE ligne : deux débits de 100,004 € contre un
    # crédit de 200,008 € passaient le contrôle (200,01 = 200,01) et
    # s'inscrivaient en 100,00 + 100,00 contre 200,01. Un centime de
    # déséquilibre durable, que le validateur retrouvait ensuite dans le FEC
    # — et aucun compte ne l'absorbait.
    lignes = [(cpt, round(d, 2), round(c, 2), lib, extra)
              for cpt, d, c, lib, extra in lignes]
    total_d = round(sum(d for _, d, _c, _l, _e in lignes), 2)
    total_c = round(sum(c for _, _d, c, _l, _e in lignes), 2)
    if verifier_equilibre and abs(total_d - total_c) > TOL:
        raise ValueError(f"Écriture déséquilibrée : débit {total_d:.2f} € / "
                         f"crédit {total_c:.2f} € (montants arrondis au "
                         "centime, comme ils seront enregistrés).")

    # Conformité FEC par construction : toute écriture acceptée ici produit un
    # FEC conforme (règles miroir de valider_fec.py). verifier_conformite est
    # désactivable UNIQUEMENT pour les injections d'anomalies volontaires des
    # tests d'audit (comme verifier_equilibre).
    if verifier_conformite:
        _verifier_conformite_fec(conn, journal=journal, date=date, annee=annee,
                                 libelle=libelle, piece_ref=piece_ref,
                                 lignes=lignes)

    num_auto = num is None
    cur = conn.cursor()
    # SAVEPOINT : si l'insertion des lignes échoue (compte inconnu, montant
    # négatif rejeté par la base…), l'en-tête déjà inséré est annulé avec
    # elles. Sans cela, un commit ultérieur sans rapport figerait une
    # écriture SANS LIGNE — un trou dans la numérotation séquentielle du FEC.
    # ATTENTION (piège SQLite) : le RELEASE d'un savepoint le plus externe
    # vaut COMMIT s'il n'existe pas de transaction englobante — ce qui
    # briserait le contrat commit=False (l'appelant, ex. la clôture, compte
    # sur un commit UNIQUE final pour être atomique face à une coupure).
    # On ouvre donc explicitement la transaction avant le savepoint.
    if not conn.in_transaction:
        # IMMEDIATE (et non deferred) : une transaction qui LIT (prochain_num)
        # puis ÉCRIT part en « database is locked » IMMÉDIAT si un autre
        # écrivain s'est intercalé — l'upgrade de verrou n'attend jamais
        # (détection d'interblocage SQLite, le busy_timeout ne s'applique
        # pas). BEGIN IMMEDIATE prend le verrou d'écriture d'emblée : les
        # écrivains simultanés se sérialisent en attendant leur tour.
        cur.execute("BEGIN IMMEDIATE")
        debutee_ici = True
    else:
        debutee_ici = False

    # Un exercice CLOS est scellé : son résultat est figé et son FEC archivé.
    # Rien ne détecterait une écriture ajoutée après coup (les contrôles
    # tournent AVANT clôture) — rejet dur, sans exception ni contournement.
    #
    # Ce contrôle était fait AVANT le verrou d'écriture. Une saisie qui
    # lisait « ouvert », puis une clôture menée à son terme par une autre
    # connexion, et la saisie reprenait son cours : l'écriture entrait dans
    # un exercice désormais clos, dont le résultat figé ne la comptait pas.
    # 800 € d'écart entre le résultat enregistré et les écritures qui
    # servent au FEC, sans qu'aucun équilibre ne soit rompu. La protection
    # contre deux clôtures simultanées tenait, mais elle ne couvrait pas
    # cette course-ci : un contrôle pris avant le verrou ne décrit que le
    # passé. On le relit donc une fois le verrou obtenu.
    ex = conn.execute("SELECT statut FROM exercice WHERE annee=?",
                      (annee,)).fetchone()
    if ex is None:
        raise ValueError(f"Exercice {annee} inconnu — ouvrez-le d'abord "
                         "(menu « Nouvel exercice »).")
    if ex[0] == "clos":
        if debutee_ici:
            conn.rollback()
        raise ValueError(f"L'exercice {annee} est clos : aucune écriture ne "
                         "peut plus y être ajoutée.")
    # Rejeu borné : deux saisies simultanées (deux onglets, deux instances)
    # peuvent calculer le même numéro d'écriture ; la contrainte UNIQUE en
    # rejette une. Quand le numéro était AUTO-attribué, on recalcule et on
    # réessaie (5 tentatives) — jamais quand l'appelant l'a imposé.
    # Piège d'isolation SQLite : notre transaction lit un INSTANTANÉ — sans
    # rollback, prochain_num() relirait le même numéro et re-collisionnerait
    # à l'infini. En mode autonome (transaction ouverte ici, commit=True),
    # on repart donc d'une transaction fraîche entre deux tentatives.
    for tentative in range(5):
        if num_auto:
            num = prochain_num(conn, annee)
        cur.execute("SAVEPOINT ecr_inserer")
        try:
            cur.execute(
                "INSERT INTO ecriture (journal_code, ecriture_num, ecriture_date, "
                "exercice_annee, piece_ref, piece_date, libelle, valid_date) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (journal, num, date, annee, piece_ref,
                 piece_date or date, libelle, valid_date or date))
            eid = cur.lastrowid
            cur.executemany(
                "INSERT INTO ligne (ecriture_id, compte_num, libelle, debit, "
                "credit, " + ", ".join(CHAMPS_LIGNE) + ") VALUES (?,?,?,?,?"
                + ",?" * len(CHAMPS_LIGNE) + ")",
                [(eid, compte, lib_ligne, d, c)
                 + tuple(str(extra.get(col) or "") for col in CHAMPS_LIGNE)
                 for compte, d, c, lib_ligne, extra in lignes])
        except sqlite3.IntegrityError as exc:
            cur.execute("ROLLBACK TO SAVEPOINT ecr_inserer")
            cur.execute("RELEASE SAVEPOINT ecr_inserer")
            collision = "ecriture_num" in str(exc)
            if num_auto and collision and tentative < 4:
                if debutee_ici and commit:
                    conn.rollback()          # instantané rafraîchi
                    cur.execute("BEGIN IMMEDIATE")
                continue                      # numéro pris entre-temps : rejeu
            raise
        except Exception:
            cur.execute("ROLLBACK TO SAVEPOINT ecr_inserer")
            cur.execute("RELEASE SAVEPOINT ecr_inserer")
            raise
        cur.execute("RELEASE SAVEPOINT ecr_inserer")
        break
    if commit:
        conn.commit()
    return {"ecriture_id": eid, "ecriture_num": num}
