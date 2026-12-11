# Compta LMNP — Copyright © 2026 Sylvain FAURE et les contributeurs.
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Grammaire UNIQUE des champs saisis — appliquée côté serveur, partout.

L'audit holistique (classe F) a trouvé la même faute sous quatre formes :
l'écrivain et le lecteur n'appliquaient pas la même règle.

  - le guichet d'écritures interdisait `\\t \\n \\r`, mais le lecteur FEC
    découpe sur les onze séparateurs de `str.splitlines()` : un U+2028
    collé depuis un PDF rendait le FEC illisible par le logiciel lui-même
    (H-09) ;
  - le guichet acceptait `2024-6-1`, des espaces ou des chiffres pleine
    largeur, et le FEC portait ensuite une date invalide (H-13) ;
  - les fiches (bien, exercice, composant) ne validaient que dans le
    navigateur : une date `2025-13-45`, un prix de −5 € ou une quote-part
    de 15 (au lieu de 0,15) étaient enregistrés (C-05).

Chaque fonction rend la valeur NORMALISÉE ou lève `ValueError` avec un
message destiné à l'utilisateur. Ce module ne connaît ni la base ni Flask.
"""
from __future__ import annotations

import datetime
import math
import unicodedata

# Bornes de vraisemblance. Un loyer de 1e15 € ou un exercice 1800 ne sont
# pas des saisies, ce sont des fautes de frappe — et 1e308 faisait lever
# `InvalidOperation` jusque dans la liasse (H-13).
MONTANT_MAX = 100_000_000.0
ANNEE_MIN, ANNEE_MAX = 1950, 2100

# Catégories Unicode qui cassent une ligne ou une colonne : contrôles (Cc,
# dont \t \n \r \x0b \x0c \x1c-\x1e \x85), séparateurs de ligne (Zl, U+2028)
# et de paragraphe (Zp, U+2029).
_CATEGORIES_INTERDITES = {"Cc", "Zl", "Zp"}
_NOMS = {"\t": "une tabulation", "\n": "un saut de ligne",
         "\r": "un retour chariot", " ": "un séparateur de ligne Unicode",
         " ": "un séparateur de paragraphe Unicode",
         "\x0b": "une tabulation verticale (retour à la ligne de Word)",
         "\x0c": "un saut de page"}


def caractere_interdit(valeur: str) -> str | None:
    """Premier caractère qui casserait la structure d'un FEC, ou None."""
    for car in valeur or "":
        if unicodedata.category(car) in _CATEGORIES_INTERDITES:
            return car
    return None


def texte_fec(valeur: str | None, champ: str) -> str:
    """Texte libre destiné au FEC : aucun caractère de contrôle ni
    séparateur de ligne, quel qu'il soit."""
    car = caractere_interdit(valeur or "")
    if car is not None:
        nom = _NOMS.get(car, f"le caractère invisible U+{ord(car):04X}")
        raise ValueError(
            f"{champ} contient {nom} — caractère interdit dans un FEC (il en "
            "casserait la structure). Retirez-le : c'est souvent un "
            "copier-coller depuis un tableur, un PDF, une page web ou un "
            "e-mail.")
    return valeur or ""


def date_iso(valeur: str | None, champ: str, *, obligatoire: bool = True
             ) -> str | None:
    """Date AAAA-MM-JJ STRICTE : chiffres ASCII, zéros de tête, date réelle,
    année vraisemblable. `date.fromisoformat(d).isoformat() == d` écarte
    `2024-6-1`, ` 2024-06-01`, `+2024-06-01` et les chiffres pleine largeur."""
    brut = valeur if valeur is not None else ""
    if brut == "" and not obligatoire:
        return None
    try:
        if not brut.isascii():
            raise ValueError
        d = datetime.date.fromisoformat(brut)
        if d.isoformat() != brut:
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError(f"{champ} : « {brut} » n'est pas une date valide "
                         "(format attendu AAAA-MM-JJ, par exemple "
                         "2025-03-15).") from None
    if not ANNEE_MIN <= d.year <= ANNEE_MAX:
        raise ValueError(f"{champ} : l'année {d.year} n'est pas "
                         f"vraisemblable ({ANNEE_MIN}-{ANNEE_MAX}).")
    return brut


def annee(valeur, champ: str = "Année") -> int:
    try:
        a = int(str(valeur).strip())
    except (TypeError, ValueError):
        raise ValueError(f"{champ} : « {valeur} » n'est pas une année."
                         ) from None
    if not ANNEE_MIN <= a <= ANNEE_MAX:
        raise ValueError(f"{champ} : l'année {a} n'est pas vraisemblable "
                         f"({ANNEE_MIN}-{ANNEE_MAX}).")
    return a


def montant(valeur, champ: str, *, minimum: float = 0.0,
            strictement_positif: bool = False,
            maximum: float = MONTANT_MAX) -> float:
    """Montant fini, borné, arrondi au centime. Accepte la virgule."""
    if isinstance(valeur, str):
        valeur = valeur.strip().replace(",", ".").replace(" ", "")
    try:
        v = float(valeur)
    except (TypeError, ValueError):
        raise ValueError(f"{champ} : « {valeur} » n'est pas un montant."
                         ) from None
    if not math.isfinite(v):
        raise ValueError(f"{champ} : montant invalide ({valeur}).")
    if strictement_positif and v <= 0:
        raise ValueError(f"{champ} doit être strictement positif.")
    if v < minimum:
        raise ValueError(f"{champ} ne peut pas être inférieur à "
                         f"{minimum:.2f} €.")
    if abs(v) > maximum:
        raise ValueError(f"{champ} : {v:,.2f} € dépasse le plafond de "
                         f"vraisemblance ({maximum:,.0f} €). Vérifiez la "
                         "saisie.".replace(",", " "))
    return round(v, 2)


def siren(valeur: str | None) -> str:
    """SIREN : neuf chiffres, clé de Luhn exacte. Les espaces sont tolérés
    à la saisie et retirés."""
    s = (valeur or "").replace(" ", "").replace(" ", "")
    if len(s) != 9 or not s.isascii() or not s.isdigit():
        raise ValueError(f"SIREN « {valeur} » invalide : il compte neuf "
                         "chiffres (voir votre avis de situation INSEE ou "
                         "l'annuaire des entreprises).")
    total = 0
    for i, ch in enumerate(reversed(s)):
        n = int(ch) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    if total % 10:
        raise ValueError(f"SIREN « {s} » invalide : sa clé de contrôle ne "
                         "correspond pas. Vérifiez une faute de frappe.")
    return s


def siren_valide(valeur: str | None) -> bool:
    try:
        siren(valeur)
        return True
    except ValueError:
        return False


def periode_exercice(conn, annee: int):
    """(début, fin) de l'exercice `annee` en `datetime.date`. Lecture UNIQUE :
    quatre modules la refaisaient, et une date d'exercice illisible (saisie
    avant que l'exercice civil ne soit imposé) faisait tomber /saisie,
    /recurrentes et les emprunts en 500 pour TOUS les exercices (H-13).
    Le modèle étant civil, une date illisible retombe sur l'année civile."""
    row = conn.execute("SELECT date_debut, date_fin FROM exercice "
                       "WHERE annee=?", (annee,)).fetchone()
    if row:
        try:
            return (datetime.date.fromisoformat(row[0]),
                    datetime.date.fromisoformat(row[1]))
        except (TypeError, ValueError):
            pass
    return datetime.date(annee, 1, 1), datetime.date(annee, 12, 31)
