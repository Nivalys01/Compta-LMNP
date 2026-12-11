# Compta LMNP — Copyright © 2026 Sylvain FAURE et les contributeurs.
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Intangibilité des exercices clos — garantie par la BASE, prouvée par un
INSTANTANÉ chaîné.

Deux défauts de même racine (audit holistique, classe A et constat H-12) :

  1. Le verrou d'un exercice clos n'était qu'un statut vérifié par le code.
     Quinze falsifications SQL — reclassement, libellé, date, statut repassé
     à « ouvert », stock 39 C gonflé de 50 000 €, déficit inventé — laissaient
     la liasse « conforme », sans un signal.
  2. La clôture figeait des RÉSULTATS, pas des ÉTATS : la 2033-C, les
     anomalies, le FEC lui-même se recalculaient à chaque édition depuis des
     tables modifiables. Une cession, un composant antidaté, un libellé de
     compte changé réécrivaient les liasses d'exercices déjà déposés.

Réponses, de la plus simple à la plus forte :

  - des DÉCLENCHEURS refusent toute écriture dans un exercice clos (écriture,
    ligne, suivi 39 C, clôture fiscale) et sa réouverture ;
  - chaque écriture reçoit un HORODATAGE SYSTÈME de saisie, non modifiable
    (constat C-03 : aucune date réelle de saisie n'était conservée) ;
  - à la clôture, un INSTANTANÉ IMMUABLE enregistre la liasse complète et
    l'empreinte du FEC. Toute réédition d'un exercice clos lit l'instantané,
    et un contrôle compare en permanence l'instantané aux écritures ;
  - les instantanés sont CHAÎNÉS : chacun porte l'empreinte du précédent.
    Réécrire un instantané casse la chaîne.

Un déclencheur se supprime (`DROP TRIGGER`) : il arrête la maladresse, pas
la fraude. C'est l'instantané chaîné qui rend la fraude VISIBLE.

À propos de `ValidDate` : elle reste la date d'écriture, convention des
logiciels du marché pour une comptabilité sans brouillard (question Q-13
posée à l'expert-comptable). La date réelle de saisie est désormais
conservée à part (`ecriture.saisie_le`), ce qui distingue une saisie tardive
d'une saisie au fil de l'eau.
"""
from __future__ import annotations

import contextvars
import hashlib
import json
import sqlite3
from datetime import datetime, timezone

# Exercice dont l'instantané est en train d'être pris : la liasse figée
# exécute les contrôles, qui vérifient l'intégrité des exercices clos — et
# trouveraient celui-ci « clos sans instantané », par construction.
_EN_COURS: contextvars.ContextVar[int | None] = contextvars.ContextVar(
    "instantane_en_cours", default=None)

_CLOS = "(SELECT statut FROM exercice WHERE annee = {}) = 'clos'"
_MSG = "Exercice clos : les écritures d''un exercice clôturé sont intangibles"

DECLENCHEURS = {
    "trg_intangible_ecriture_ins":
        f"BEFORE INSERT ON ecriture WHEN {_CLOS.format('NEW.exercice_annee')} "
        f"BEGIN SELECT RAISE(ABORT, '{_MSG}'); END",
    "trg_intangible_ecriture_upd":
        f"BEFORE UPDATE ON ecriture WHEN {_CLOS.format('OLD.exercice_annee')} "
        f"BEGIN SELECT RAISE(ABORT, '{_MSG}'); END",
    "trg_intangible_ecriture_del":
        f"BEFORE DELETE ON ecriture WHEN {_CLOS.format('OLD.exercice_annee')} "
        f"BEGIN SELECT RAISE(ABORT, '{_MSG}'); END",
    "trg_intangible_ligne_ins":
        "BEFORE INSERT ON ligne WHEN (SELECT x.statut FROM exercice x JOIN "
        "ecriture e ON e.exercice_annee = x.annee WHERE e.id = "
        f"NEW.ecriture_id) = 'clos' BEGIN SELECT RAISE(ABORT, '{_MSG}'); END",
    "trg_intangible_ligne_upd":
        "BEFORE UPDATE ON ligne WHEN (SELECT x.statut FROM exercice x JOIN "
        "ecriture e ON e.exercice_annee = x.annee WHERE e.id = "
        f"OLD.ecriture_id) = 'clos' BEGIN SELECT RAISE(ABORT, '{_MSG}'); END",
    "trg_intangible_ligne_del":
        "BEFORE DELETE ON ligne WHEN (SELECT x.statut FROM exercice x JOIN "
        "ecriture e ON e.exercice_annee = x.annee WHERE e.id = "
        f"OLD.ecriture_id) = 'clos' BEGIN SELECT RAISE(ABORT, '{_MSG}'); END",
    "trg_intangible_suivi39c_upd":
        f"BEFORE UPDATE ON suivi_39c WHEN {_CLOS.format('OLD.exercice_annee')} "
        "BEGIN SELECT RAISE(ABORT, 'Exercice clos : suivi 39 C intangible'); "
        "END",
    "trg_intangible_suivi39c_del":
        f"BEFORE DELETE ON suivi_39c WHEN {_CLOS.format('OLD.exercice_annee')} "
        "BEGIN SELECT RAISE(ABORT, 'Exercice clos : suivi 39 C intangible'); "
        "END",
    "trg_intangible_cloture_fiscale_upd":
        "BEFORE UPDATE ON cloture_fiscale WHEN "
        f"{_CLOS.format('OLD.exercice_annee')} BEGIN SELECT RAISE(ABORT, "
        "'Exercice clos : clôture fiscale intangible'); END",
    "trg_intangible_cloture_fiscale_del":
        "BEFORE DELETE ON cloture_fiscale WHEN "
        f"{_CLOS.format('OLD.exercice_annee')} BEGIN SELECT RAISE(ABORT, "
        "'Exercice clos : clôture fiscale intangible'); END",
    "trg_intangible_reouverture":
        "BEFORE UPDATE ON exercice WHEN OLD.statut = 'clos' AND "
        "(NEW.statut <> 'clos' OR NEW.annee <> OLD.annee OR "
        " NEW.resultat_comptable IS NOT OLD.resultat_comptable OR "
        " NEW.resultat_fiscal IS NOT OLD.resultat_fiscal) "
        "BEGIN SELECT RAISE(ABORT, 'Exercice clos : il ne se rouvre pas et "
        "ses résultats ne se modifient pas'); END",
    "trg_intangible_exercice_del":
        "BEFORE DELETE ON exercice WHEN OLD.statut = 'clos' "
        "BEGIN SELECT RAISE(ABORT, 'Exercice clos : il ne se supprime pas'); "
        "END",
    "trg_instantane_immuable_upd":
        "BEFORE UPDATE ON instantane_cloture BEGIN SELECT RAISE(ABORT, "
        "'Instantané de clôture immuable'); END",
    "trg_instantane_immuable_del":
        "BEFORE DELETE ON instantane_cloture BEGIN SELECT RAISE(ABORT, "
        "'Instantané de clôture immuable'); END",
    "trg_saisie_le_horodatage":
        "AFTER INSERT ON ecriture WHEN NEW.saisie_le IS NULL BEGIN "
        "UPDATE ecriture SET saisie_le = "
        "strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE id = NEW.id; END",
    "trg_saisie_le_immuable":
        "BEFORE UPDATE OF saisie_le ON ecriture WHEN OLD.saisie_le IS NOT NULL "
        "AND NEW.saisie_le IS NOT OLD.saisie_le BEGIN SELECT RAISE(ABORT, "
        "'L''horodatage de saisie ne se modifie pas'); END",
}


# Contraintes de DOMAINE que le schéma d'origine ne posait pas : 38
# altérations sur 44 passaient (constat H-38). SQLite n'ajoute pas de CHECK
# à une table existante : elles sont donc portées par des déclencheurs.
CONTRAINTES = {
    "trg_deficit_valide_ins":
        "BEFORE INSERT ON deficit_lmnp WHEN NEW.montant_initial <= 0 OR "
        "NEW.solde < 0 OR NEW.solde > NEW.montant_initial + 0.005 OR "
        # (Deux lignes d'un même millésime restent admises : une reprise de
        # cabinet en apporte, et le moteur les additionne — passe J.)
        "NEW.annee_expiration < NEW.annee_origine BEGIN SELECT "
        "RAISE(ABORT, 'Déficit invalide : montant positif, solde entre 0 et "
        "le montant initial'); END",
    "trg_deficit_valide_upd":
        "BEFORE UPDATE ON deficit_lmnp WHEN NEW.solde < -0.005 OR "
        "NEW.solde > NEW.montant_initial + 0.005 OR NEW.montant_initial <> "
        "OLD.montant_initial OR NEW.annee_origine <> OLD.annee_origine BEGIN "
        "SELECT RAISE(ABORT, 'Déficit invalide : seul le solde évolue, "
        "entre 0 et le montant initial'); END",
    "trg_suivi39c_valide_ins":
        "BEFORE INSERT ON suivi_39c WHEN NEW.stock_ouverture < -0.005 OR "
        "NEW.stock_cloture < -0.005 OR NEW.report_annee < -0.005 OR "
        "NEW.utilisation_annee < -0.005 BEGIN SELECT RAISE(ABORT, "
        "'Suivi 39 C invalide : stocks, reports et utilisations sont "
        "positifs'); END",
    "trg_ecriture_champs_fec":
        "BEFORE INSERT ON ecriture WHEN NEW.journal_code IS NULL OR "
        "trim(COALESCE(NEW.libelle, '')) = '' OR "
        "trim(COALESCE(NEW.piece_ref, '')) = '' OR NEW.ecriture_date IS NULL "
        "BEGIN SELECT RAISE(ABORT, 'Écriture incomplète : journal, date, "
        "libellé et référence de pièce sont obligatoires au FEC'); END",
}


def assurer_schema(conn: sqlite3.Connection) -> None:
    """Table des instantanés, colonne d'horodatage, déclencheurs. Idempotent,
    sans commit."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS instantane_cloture ("
        "  exercice_annee   INTEGER PRIMARY KEY REFERENCES exercice(annee),"
        "  cree_le          TEXT NOT NULL,"
        "  origine          TEXT NOT NULL CHECK (origine IN "
        "                   ('cloture', 'migration')),"
        "  liasse_json      TEXT NOT NULL,"
        "  fec_sha256       TEXT NOT NULL,"
        "  precedente       TEXT NOT NULL,"
        "  empreinte        TEXT NOT NULL)")
    if "saisie_le" not in {r[1] for r in conn.execute(
            "PRAGMA table_info(ecriture)")}:
        conn.execute("ALTER TABLE ecriture ADD COLUMN saisie_le TEXT")
    for nom, corps in {**DECLENCHEURS, **CONTRAINTES}.items():
        conn.execute(f"CREATE TRIGGER IF NOT EXISTS {nom} {corps}")


def declencheurs_presents(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='trigger'")}


# ── Instantané de clôture ────────────────────────────────────────────────

def empreinte_fec(conn: sqlite3.Connection, annee: int) -> str:
    """Empreinte des lignes du FEC de l'exercice telles que la base les rend
    MAINTENANT (référentiel compris : un libellé de compte modifié change le
    FEC, et doit se voir)."""
    import export_fec
    h = hashlib.sha256()
    for lg in export_fec.lignes_fec(conn, annee):
        h.update(("\t".join(lg) + "\r\n").encode("utf-8"))
    return h.hexdigest()


def _json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, default=str)


def _chainer(precedente: str, annee: int, liasse_json: str,
             fec_sha256: str) -> str:
    return hashlib.sha256(
        f"{precedente}|{annee}|{fec_sha256}|".encode("utf-8")
        + liasse_json.encode("utf-8")).hexdigest()


def _derniere_empreinte(conn: sqlite3.Connection, avant: int) -> str:
    r = conn.execute("SELECT empreinte FROM instantane_cloture "
                     "WHERE exercice_annee < ? ORDER BY exercice_annee DESC "
                     "LIMIT 1", (avant,)).fetchone()
    return r[0] if r else "origine"


def instantaner(conn: sqlite3.Connection, annee: int,
                origine: str = "cloture") -> dict:
    """Fige l'état d'un exercice clos : liasse complète et empreinte du FEC,
    chaînées à l'instantané précédent. Sans commit : la clôture l'inclut dans
    SA transaction, pour que l'exercice ne soit jamais clos sans instantané."""
    import liasse
    if conn.execute("SELECT 1 FROM instantane_cloture WHERE exercice_annee=?",
                    (annee,)).fetchone():
        raise ValueError(f"L'exercice {annee} a déjà son instantané.")
    jeton = _EN_COURS.set(annee)
    try:
        etat = liasse.generer(conn, annee, recalculer=True)
    finally:
        _EN_COURS.reset(jeton)
    liasse_json = _json(etat)
    fec_sha = empreinte_fec(conn, annee)
    precedente = _derniere_empreinte(conn, annee)
    empreinte = _chainer(precedente, annee, liasse_json, fec_sha)
    conn.execute(
        "INSERT INTO instantane_cloture (exercice_annee, cree_le, origine, "
        "liasse_json, fec_sha256, precedente, empreinte) VALUES "
        "(?,?,?,?,?,?,?)",
        (annee, datetime.now(timezone.utc).isoformat(timespec="seconds"),
         origine, liasse_json, fec_sha, precedente, empreinte))
    return {"annee": annee, "fec_sha256": fec_sha, "empreinte": empreinte}


def instantaner_exercices_clos(conn: sqlite3.Connection) -> list[int]:
    """Migration : fige les exercices clos qui n'ont pas d'instantané. Le
    plus fidèle possible n'est plus le jour de leur clôture, mais le jour de
    la migration : l'origine le dit."""
    faits = []
    for (annee,) in conn.execute(
            "SELECT annee FROM exercice WHERE statut='clos' AND annee NOT IN "
            "(SELECT exercice_annee FROM instantane_cloture) "
            "ORDER BY annee").fetchall():
        try:
            instantaner(conn, annee, origine="migration")
            faits.append(annee)
        except Exception:                                  # noqa: BLE001
            # Un exercice clos que la liasse ne sait pas éditer (amorce de
            # reprise sans écriture) reste sans instantané ; le contrôle
            # d'intégrité le SIGNALE au lieu de l'approuver.
            continue
    return faits


def lire(conn: sqlite3.Connection, annee: int) -> dict | None:
    try:
        r = conn.execute(
            "SELECT cree_le, origine, liasse_json, fec_sha256, precedente, "
            "empreinte FROM instantane_cloture WHERE exercice_annee=?",
            (annee,)).fetchone()
    except sqlite3.OperationalError:
        return None
    if r is None:
        return None
    return {"cree_le": r[0], "origine": r[1], "liasse": json.loads(r[2]),
            "liasse_json": r[2], "fec_sha256": r[3], "precedente": r[4],
            "empreinte": r[5]}


def verifier(conn: sqlite3.Connection) -> list[dict]:
    """Verdict à TROIS états par exercice clos : 'ok', 'ecart' ou
    'impossible'. Rien n'approuve faute de pouvoir lire (classe D)."""
    out = []
    try:
        clos = [r[0] for r in conn.execute(
            "SELECT annee FROM exercice WHERE statut='clos' ORDER BY annee")]
        instantanes = {r[0]: r for r in conn.execute(
            "SELECT exercice_annee, liasse_json, fec_sha256, precedente, "
            "empreinte FROM instantane_cloture ORDER BY exercice_annee")}
    except sqlite3.Error as exc:
        return [{"annee": None, "verdict": "impossible",
                 "motif": f"instantanés illisibles ({exc})"}]
    precedente = "origine"
    for annee in sorted(set(clos) | set(instantanes)):
        if annee == _EN_COURS.get():
            continue                      # instantané en cours de prise
        i = instantanes.get(annee)
        if i is None:
            a_des_ecritures = conn.execute(
                "SELECT 1 FROM ecriture WHERE exercice_annee=? LIMIT 1",
                (annee,)).fetchone()
            if a_des_ecritures:
                out.append({"annee": annee, "verdict": "impossible",
                            "motif": "exercice clos sans instantané : son "
                                     "intégrité ne peut pas être prouvée"})
            continue
        _a, liasse_json, fec_sha, prec, empreinte = i
        if annee not in clos:
            out.append({"annee": annee, "verdict": "ecart",
                        "motif": "instantané d'un exercice qui n'est plus "
                                 "clos : il a été rouvert"})
        if prec != precedente or _chainer(prec, annee, liasse_json,
                                          fec_sha) != empreinte:
            out.append({"annee": annee, "verdict": "ecart",
                        "motif": "chaîne des instantanés rompue : un "
                                 "instantané a été réécrit ou supprimé"})
        precedente = empreinte
        try:
            actuel = empreinte_fec(conn, annee)
        except Exception as exc:                           # noqa: BLE001
            out.append({"annee": annee, "verdict": "impossible",
                        "motif": f"écritures illisibles ({exc})"})
            continue
        if actuel != fec_sha:
            out.append({"annee": annee, "verdict": "ecart",
                        "motif": "les écritures (ou le plan de comptes) ne "
                                 "correspondent plus à celles de la "
                                 "clôture : modification hors du logiciel"})
        else:
            out.append({"annee": annee, "verdict": "ok", "motif": ""})
    return out
