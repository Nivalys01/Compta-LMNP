# Compta LMNP — Copyright © 2026 Sylvain FAURE et les contributeurs.
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Fabrication du jeu de DÉMONSTRATION — un dossier CONSTRUIT, pas dérivé.

Pourquoi ce fichier a été réécrit
---------------------------------
Le jeu de démonstration était DÉRIVÉ du dossier réel de l'auteur : montants
multipliés par un coefficient publié dans ce fichier, identité et libellés
remplacés, mais dates, durées, quote-part de terrain et la plupart des
libellés conservés. Une division restituait le réel au centime sur 115
lignes sur 132 du FEC, et sur 26 montants sur 27 du seed — dans un dépôt
public et forké (constat H-01 de l'audit holistique, classe G : la
confidentialité par une transformation réversible).

Aucune anonymisation ne résout ce défaut : la structure seule (dates,
durées, nombre et ordre des composants) suffit à reconnaître un patrimoine.
Le jeu est donc désormais CONSTRUIT de toutes pièces ci-dessous — identité,
bien, composants, dates, durées, loyers et charges inventés — puis tenu
PAR LE LOGICIEL LUI-MÊME de 2021 à 2025 : saisies, clôtures, dotations,
39 C, déficits. Le FEC 2025 et le seed sont les sorties de ce dossier.

Conséquences :
  - cet outil ne lit plus RIEN du dossier privé, et tourne partout ;
  - le jeu est cohérent par construction (FEC, composants et reports
    sortent du même moteur) ;
  - le contrôle après génération est conservé : il relit les fichiers
    produits contre les empreintes du dossier réel, montants compris,
    quand ce dossier est présent.

Lancer (développement) :
    python outils_demo.py
"""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile

_MODULES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "modules")
if _MODULES not in sys.path:
    sys.path.insert(0, _MODULES)

HERE = os.path.dirname(os.path.abspath(__file__))

FEC_DEMO = os.path.join(HERE, "demo", "FEC_DEMO_2025.txt")
SEED_DEMO = os.path.join(HERE, "seed_demo.sql")

# ── Le dossier fictif ─────────────────────────────────────────────────────
#
# SIREN 000000000 : jamais attribué par l'INSEE, impossible à confondre avec
# une entreprise existante. Adresse dans une commune inexistante.
DEMO_NOM = "MARTIN CAMILLE"
DEMO_SIREN = "000000000"
DEMO_ADRESSE = "1 rue de la Démonstration, 99999 Exempleville"
DEMO_BIEN = "Appartement de démonstration"
DEMO_ACQUISITION = "2021-04-15"
DEMO_PRIX = 146700.0
DEMO_QUOTE_PART = 0.12
DEMO_MISE_EN_SERVICE = "2021-05-01"
PREMIER_EXERCICE, DERNIER_EXERCICE = 2021, 2025

# (libellé, catégorie, valeur brute, durée, mise en service, compte immo)
COMPOSANTS = [
    ("Terrain", "Terrain", 17604.00, None, DEMO_MISE_EN_SERVICE, "211550"),
    ("Gros oeuvre", "Bâtiment", 64000.00, 50, DEMO_MISE_EN_SERVICE, "213150"),
    ("Toiture et étanchéité", "Bâtiment", 9000.00, 25, DEMO_MISE_EN_SERVICE,
     "213150"),
    ("Installations techniques", "Bâtiment", 11500.00, 20,
     DEMO_MISE_EN_SERVICE, "213150"),
    ("Agencements intérieurs", "Agencements", 26000.00, 15,
     DEMO_MISE_EN_SERVICE, "218100"),
    ("Cuisine équipée", "Agencements", 9800.00, 10, DEMO_MISE_EN_SERVICE,
     "218100"),
    ("Mobilier", "Mobilier", 5650.00, 7, DEMO_MISE_EN_SERVICE, "218400"),
    ("Électroménager", "Mobilier", 3146.00, 5, DEMO_MISE_EN_SERVICE,
     "218400"),
    # Investissements postérieurs à l'acquisition.
    ("Travaux - Fenêtres double vitrage", "Travaux", 6200.00, 20,
     "2023-09-20", "213150"),
    ("Mobilier - Literie", "Mobilier", 1180.00, 5, "2024-03-02", "218400"),
]

LOYER_MENSUEL = {2021: 680.0, 2022: 680.0, 2023: 695.0, 2024: 710.0,
                 2025: 725.0}
MOIS_LOUES = {2021: range(6, 13), 2022: [m for m in range(1, 13)
                                          if m not in (7, 8)],
              2023: range(1, 13), 2024: range(1, 13), 2025: range(1, 13)}


def _operations_de(annee: int) -> list[tuple]:
    """(type, montant, date, libellé) de l'année — tout est inventé."""
    ops = []
    for m in MOIS_LOUES[annee]:
        ops.append(("loyer", LOYER_MENSUEL[annee], f"{annee}-{m:02d}-05",
                    "Loyer"))
        ops.append(("charges_locatives", 45.0, f"{annee}-{m:02d}-05",
                    "Provision sur charges"))
        ops.append(("frais_bancaires", 4.0, f"{annee}-{m:02d}-28",
                    "Frais de tenue de compte"))
        if annee >= 2024:
            ops.append(("telecom", 19.99, f"{annee}-{m:02d}-12",
                        "Box internet du logement"))
    trimestres = (6, 9, 12) if annee == 2021 else (3, 6, 9, 12)
    for m in trimestres:
        ops.append(("charge_copro", 255.0 + 5 * (annee - 2021),
                    f"{annee}-{m:02d}-01", "Appel de charges de copropriété"))
        ops.append(("fonds_travaux_alur", 12.0, f"{annee}-{m:02d}-01",
                    "Fonds de travaux"))
    ops += [
        ("assurance", 168.0 + 3 * (annee - 2021), f"{annee}-02-10",
         "Assurance propriétaire non occupant"),
        ("taxe_fonciere", 760.0 + 17 * (annee - 2021), f"{annee}-10-15",
         "Taxe foncière"),
        ("honoraires", 360.0 if annee == 2021 else 240.0, f"{annee}-03-20",
         "Honoraires comptables"),
    ]
    if annee >= 2022:                      # exonération l'année de début
        ops.append(("cfe", 196.0 + 6 * (annee - 2022), f"{annee}-12-15",
                    "Cotisation foncière des entreprises"))
    entretien = {2021: (3400.0, "Remise en état avant location"),
                 2023: (420.0, "Réparation chauffe-eau"),
                 2025: (260.0, "Entretien chaudière")}
    if annee in entretien:
        montant, lib = entretien[annee]
        ops.append(("maintenance", montant, f"{annee}-05-18", lib))
    if annee == 2022:
        ops.append(("petit_equipement", 95.0, "2022-09-03",
                    "Petit équipement de cuisine"))
    if annee == 2025:
        ops.append(("autres_charges", 35.0, "2025-11-08",
                    "Frais divers"))
    return sorted(ops, key=lambda o: o[2])


def construire_dossier(chemin_db: str) -> sqlite3.Connection:
    """Tient le dossier fictif de 2021 à 2025 avec le moteur du logiciel."""
    import cession  # noqa: F401  (schéma des sorties, s'il est requis)
    import fiscal
    import init_db
    import operations
    import reprise

    conn = init_db.init(chemin_db, "blanc", annee_cible=PREMIER_EXERCICE)
    conn.execute("INSERT INTO exploitant (id, nom, siren, adresse) "
                 "VALUES (1, ?, ?, ?)", (DEMO_NOM, DEMO_SIREN, DEMO_ADRESSE))
    conn.execute("INSERT INTO bien (id, exploitant_id, libelle, adresse, "
                 "date_acquisition, prix_total, quote_part_terrain) VALUES "
                 "(1, 1, ?, ?, ?, ?, ?)",
                 (DEMO_BIEN, DEMO_ADRESSE, DEMO_ACQUISITION, DEMO_PRIX,
                  DEMO_QUOTE_PART))
    conn.commit()
    import plan_immo
    for annee in range(PREMIER_EXERCICE, DERNIER_EXERCICE + 1):
        if annee > PREMIER_EXERCICE:
            reprise.ouvrir_exercice(conn, annee)
        for n, (lib, cat, vb, duree, dms, immo) in enumerate(COMPOSANTS, 1):
            if int(dms[:4]) != annee:
                continue
            amort = plan_immo.compte_amortissement(immo) if duree else None
            conn.execute(
                "INSERT INTO composant (bien_id, code_immo, libelle, "
                "categorie, valeur_brute, duree_annees, date_mise_service, "
                "compte_immo, compte_amort, amortissable) VALUES "
                "(1,?,?,?,?,?,?,?,?,?)",
                (f"DEMO{n:02d}", lib, cat, vb, duree, dms, immo, amort,
                 1 if duree else 0))
            operations.saisir_acquisition(conn, compte_immo=immo, montant=vb,
                                          date_operation=dms, libelle=lib,
                                          exercice=annee)
            conn.commit()
        for type_, montant, date, lib in _operations_de(annee):
            operations.saisir(conn, type=type_, montant=montant,
                              date_operation=date, periode=date[:7],
                              bien_id=1, libelle=lib, exercice=annee)
        fiscal.cloturer(conn, annee)
    return conn


def _sql(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, str):
        return "'" + v.replace("'", "''") + "'"
    return repr(round(v, 2)) if isinstance(v, float) else str(v)


def ecrire_seed(conn: sqlite3.Connection, chemin: str = SEED_DEMO) -> str:
    """Le seed : identité, bien, composants et reports à la clôture 2025."""
    def lignes(sql, args=()):
        return conn.execute(sql, args).fetchall()

    out = [
        "-- ====================================================================",
        "-- Seed DÉMONSTRATION — dossier FICTIF, CONSTRUIT par outils_demo.py.",
        "--",
        "-- Identité, bien, composants, dates, loyers et charges sont INVENTÉS ;",
        "-- le dossier est tenu par le logiciel lui-même de 2021 à 2025. Rien",
        "-- n'est dérivé d'un dossier réel (audit holistique, constat H-01).",
        "--",
        "-- Ne pas modifier à la main : régénérer avec `python outils_demo.py`.",
        "-- ====================================================================",
        "",
        "-- --- Exploitant & bien -------------------------------------------------",
    ]
    for r in lignes("SELECT id, nom, siren, adresse FROM exploitant"):
        out.append("INSERT INTO exploitant (id, nom, siren, adresse) VALUES ("
                   + ", ".join(_sql(x) for x in r) + ");")
    for r in lignes("SELECT id, exploitant_id, libelle, adresse, "
                    "date_acquisition, prix_total, quote_part_terrain "
                    "FROM bien"):
        out.append("INSERT INTO bien (id, exploitant_id, libelle, adresse, "
                   "date_acquisition, prix_total, quote_part_terrain) VALUES ("
                   + ", ".join(_sql(x) for x in r) + ");")
    out += ["", "-- --- Composants ------------------------------------------------------",
            "INSERT INTO composant (bien_id, code_immo, libelle, categorie, "
            "valeur_brute, duree_annees, date_mise_service, compte_immo, "
            "compte_amort, amortissable) VALUES"]
    compos = lignes("SELECT bien_id, code_immo, libelle, categorie, "
                    "valeur_brute, duree_annees, date_mise_service, "
                    "compte_immo, compte_amort, amortissable FROM composant "
                    "ORDER BY id")
    out += [("  (" + ", ".join(_sql(x) for x in r) + ")"
             + ("," if i < len(compos) - 1 else ";"))
            for i, r in enumerate(compos)]
    out += ["", f"-- --- Reports fiscaux à la clôture {DERNIER_EXERCICE} "
            "-----------------------------------"]
    s = lignes("SELECT exercice_annee, plafond_deductible, dotation_exercice, "
               "stock_ouverture, report_annee, utilisation_annee, "
               "stock_cloture FROM suivi_39c WHERE exercice_annee=?",
               (DERNIER_EXERCICE,))
    for r in s:
        out.append("INSERT INTO suivi_39c (exercice_annee, plafond_deductible, "
                   "dotation_exercice, stock_ouverture, report_annee, "
                   "utilisation_annee, stock_cloture) VALUES ("
                   + ", ".join(_sql(float(x) if isinstance(x, (int, float))
                                    and i else x)
                               for i, x in enumerate(r)) + ");")
    d = lignes("SELECT annee_origine, montant_initial, solde, "
               "annee_expiration FROM deficit_lmnp WHERE solde > 0.005 "
               "ORDER BY annee_origine")
    if d:
        out.append("INSERT INTO deficit_lmnp (annee_origine, montant_initial, "
                   "solde, annee_expiration) VALUES")
        out += [("  (" + ", ".join(_sql(x) for x in r) + ")"
                 + ("," if i < len(d) - 1 else ";"))
                for i, r in enumerate(d)]
    open(chemin, "w", encoding="utf-8").write("\n".join(out) + "\n")
    return chemin


def _controler_apres_generation(chemin: str) -> None:
    """Relit le fichier PRODUIT contre les empreintes du dossier réel —
    identité ET montants distinctifs — quand ce dossier est présent. Un
    fichier fautif est SUPPRIMÉ. Sans dossier privé, il n'y a rien à
    comparer : le jeu est construit, il ne peut rien en contenir."""
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import verifier_depot
    liste, montants = verifier_depot.empreintes(), verifier_depot._montants_reels()
    if not liste and not montants:
        return
    texte = open(chemin, encoding="utf-8", errors="replace").read()
    trouves = verifier_depot._Recherche(liste, montants).trouver(texte)
    if trouves:
        os.remove(chemin)
        raise SystemExit(f"DONNÉE RÉELLE dans {os.path.basename(chemin)} : "
                         f"{sorted(set(trouves))}. Fichier supprimé.")


def main() -> None:
    import export_fec
    with tempfile.TemporaryDirectory() as d:
        conn = construire_dossier(os.path.join(d, "demo.db"))
        os.makedirs(os.path.dirname(FEC_DEMO), exist_ok=True)
        export_fec.exporter(conn, DERNIER_EXERCICE, FEC_DEMO)
        ecrire_seed(conn)
        conn.close()
    for chemin in (FEC_DEMO, SEED_DEMO):
        _controler_apres_generation(chemin)
        print("écrit :", os.path.relpath(chemin, HERE))


if __name__ == "__main__":
    main()
