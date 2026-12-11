# Compta LMNP — Copyright © 2026 Sylvain FAURE et les contributeurs.
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Les actifs détenus à une date : un seul point de lecture.

Chaque module refaisait son `SELECT … FROM composant` et décidait, ou
oubliait, de filtrer `composant.date_sortie` et `bien.date_cession`. D'où
toute une famille de défauts (audit holistique, classe B) :

  - `amortissements_anterieurs_manquants` réclamait le cumul d'un bien
    vendu, et le « clic » qu'il proposait faussait le bilan (H-03) ;
  - `AMORT_CUMUL_FIN` restait bloquant chaque année après la vente d'un
    composant seul ;
  - les contrôles excluaient un bien cédé de TOUS les exercices, y compris
    ceux où il était encore détenu.

La règle est désormais écrite une fois : un composant est DÉTENU à la fin
du jour `au` s'il n'est sorti ni seul (`composant.date_sortie`) ni avec son
bien (`bien.date_cession`) à cette date ou avant. Les colonnes de sortie
n'existent que sur les bases ayant connu une cession : leur absence vaut
« jamais sorti ».
"""
from __future__ import annotations

import sqlite3

COLONNES = ("id", "libelle", "valeur_brute", "duree_annees",
            "date_mise_service", "compte_immo", "compte_amort",
            "amortissable", "bien_id", "date_sortie")


def ouverture(annee: int) -> str:
    """Dernier jour AVANT l'exercice : ce qui est détenu à son ouverture."""
    return f"{annee - 1}-12-31"


def cloture(annee: int) -> str:
    """Dernier jour de l'exercice : ce qui est détenu à sa clôture."""
    return f"{annee}-12-31"


def _colonnes(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def date_de_sortie(conn: sqlite3.Connection, composant_id: int) -> str:
    """Date de sortie effective d'un composant (seul ou avec son bien),
    ou '' s'il n'est jamais sorti."""
    for c in tous(conn):
        if c["id"] == composant_id:
            return c["date_sortie"]
    return ""


def tous(conn: sqlite3.Connection, *, amortissables: bool = False) -> list[dict]:
    """Tous les composants, avec leur date de sortie EFFECTIVE : la plus
    ancienne de la sortie propre et de la cession du bien."""
    c_compo = _colonnes(conn, "composant")
    c_bien = _colonnes(conn, "bien")
    sortie = "c.date_sortie" if "date_sortie" in c_compo else "NULL"
    cession = "b.date_cession" if "date_cession" in c_bien else "NULL"
    filtre = "WHERE c.amortissable=1 " if amortissables else ""
    out = []
    for r in conn.execute(
            "SELECT c.id, c.libelle, c.valeur_brute, c.duree_annees, "
            "c.date_mise_service, c.compte_immo, c.compte_amort, "
            f"c.amortissable, c.bien_id, {sortie}, {cession} "
            "FROM composant c LEFT JOIN bien b ON b.id = c.bien_id "
            f"{filtre}ORDER BY c.id"):
        dates = [str(d) for d in (r[9], r[10]) if d not in (None, "")]
        out.append(dict(zip(COLONNES, (*tuple(r)[:9], min(dates) if dates else ""))))
    return out


def composants_detenus(conn: sqlite3.Connection, au: str, *,
                       amortissables: bool = False) -> list[dict]:
    """Composants détenus à la fin du jour `au` (AAAA-MM-JJ) : ni sortis
    seuls, ni sortis avec leur bien, à cette date ou avant."""
    return [c for c in tous(conn, amortissables=amortissables)
            if not c["date_sortie"] or c["date_sortie"] > au]


def sortis_pendant(conn: sqlite3.Connection, annee: int) -> list[dict]:
    """Composants sortis (seuls ou avec leur bien) pendant l'exercice."""
    return [c for c in tous(conn)
            if c["date_sortie"][:4] == str(annee)]
