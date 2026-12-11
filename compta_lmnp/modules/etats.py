# Compta LMNP — Copyright © 2026 Sylvain FAURE et les contributeurs.
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
États comptables de CONSULTATION : balance et grand livre, en lecture seule.

Ni balance, ni grand livre, ni journal n'existaient à l'écran : une erreur
d'imputation ne se voyait qu'à travers la liasse ou le FEC brut, alors
qu'un message de reprise invitait à « vérifier la balance de chaque
exercice » (constats C-06 / H-24).
"""
from __future__ import annotations

import sqlite3


def balance(conn: sqlite3.Connection, annee: int) -> dict:
    """Balance de l'exercice : par compte, débit, crédit et solde, puis les
    totaux — qui doivent être égaux (partie double)."""
    lignes = []
    for num, lib, classe, d, c in conn.execute(
            "SELECT l.compte_num, COALESCE(k.libelle, ''), "
            "COALESCE(k.classe, CAST(substr(l.compte_num, 1, 1) AS INTEGER)), "
            "ROUND(SUM(l.debit), 2), ROUND(SUM(l.credit), 2) "
            "FROM ligne l JOIN ecriture e ON e.id = l.ecriture_id "
            "LEFT JOIN compte k ON k.numero = l.compte_num "
            "WHERE e.exercice_annee = ? GROUP BY l.compte_num "
            "ORDER BY l.compte_num", (annee,)):
        d, c = float(d or 0), float(c or 0)
        solde = round(d - c, 2)
        lignes.append({"compte": num, "libelle": lib, "classe": classe,
                       "debit": d, "credit": c,
                       "solde_debiteur": solde if solde > 0 else 0.0,
                       "solde_crediteur": -solde if solde < 0 else 0.0})
    tot = {k: round(sum(x[k] for x in lignes), 2)
           for k in ("debit", "credit", "solde_debiteur", "solde_crediteur")}
    return {"annee": annee, "lignes": lignes, "totaux": tot,
            "equilibree": abs(tot["debit"] - tot["credit"]) < 0.005}


def grand_livre(conn: sqlite3.Connection, annee: int, compte: str) -> dict:
    """Mouvements d'un compte sur l'exercice, avec le solde progressif."""
    lib = conn.execute("SELECT libelle FROM compte WHERE numero=?",
                       (compte,)).fetchone()
    mouvements, cumul = [], 0.0
    for num, date, journal, piece, libelle, d, c in conn.execute(
            "SELECT e.ecriture_num, e.ecriture_date, e.journal_code, "
            "e.piece_ref, COALESCE(l.libelle, e.libelle), l.debit, l.credit "
            "FROM ligne l JOIN ecriture e ON e.id = l.ecriture_id "
            "WHERE e.exercice_annee = ? AND l.compte_num = ? "
            "ORDER BY e.ecriture_date, e.ecriture_num, l.id", (annee, compte)):
        cumul = round(cumul + float(d) - float(c), 2)
        mouvements.append({"num": num, "date": date, "journal": journal,
                           "piece": piece, "libelle": libelle,
                           "debit": float(d), "credit": float(c),
                           "solde": cumul})
    return {"annee": annee, "compte": compte,
            "libelle": lib[0] if lib else "", "mouvements": mouvements,
            "total_debit": round(sum(m["debit"] for m in mouvements), 2),
            "total_credit": round(sum(m["credit"] for m in mouvements), 2),
            "solde": cumul}
