# Compta LMNP — Copyright © 2026 Sylvain FAURE et les contributeurs.
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Migrations versionnées — mise à jour d'une installation SANS toucher aux
données.

Principe (J9) : le code se remplace, les données restent. À chaque
démarrage, chaque dossier est comparé à la version de schéma du logiciel
(init_db.VERSION_SCHEMA, tracée dans la table meta depuis v7.9) :

  - base au niveau      → rien à faire ;
  - base plus ancienne  → SAUVEGARDE « avant-migration » d'abord, puis
    application des paliers manquants (idempotents), puis marquage ;
  - base plus récente   → on ne touche à RIEN (la garde web affiche le
    message pédagogique « mettez à jour le logiciel »).

Les paliers réutilisent les fonctions d'infrastructure existantes (déjà
idempotentes : CREATE TABLE IF NOT EXISTS, ALTER sous try/except) — une
seule source de vérité, pas de SQL dupliqué.
"""
from __future__ import annotations

import sqlite3

import init_db
import perennite


def _palier_2(conn: sqlite3.Connection) -> None:
    """v2 — multi-biens : ventilation du stock 39 C par bien."""
    import fiscal
    fiscal._table_39c_bien(conn)
    try:
        conn.execute("ALTER TABLE suivi_39c_bien ADD COLUMN "
                     "sortie_bien REAL NOT NULL DEFAULT 0")
    except sqlite3.OperationalError:
        pass


def _palier_3(conn: sqlite3.Connection) -> None:
    """v3 — cession d'un bien : colonnes de sortie et comptes 675/775."""
    import cession
    cession.assurer_schema(conn)


def _palier_4(conn: sqlite3.Connection) -> None:
    """v4 — index de performance (aucun n'existait auparavant)."""
    init_db.creer_index(conn)


def _palier_5(conn: sqlite3.Connection) -> None:
    """v5 — annulation d'opération par contre-passation (colonne annulee)."""
    import operations
    operations.assurer_colonne_annulee(conn)


def _palier_6(conn: sqlite3.Connection) -> None:
    """v6 — quittances de loyer (tables locataire et quittance)."""
    import quittances
    quittances.assurer_schema(conn)


def _palier_7(conn: sqlite3.Connection) -> None:
    """v7 — comptes absents du plan livré (passe E, constat E-10).

    Un dossier créé avant cette version n'a ni dette financière, ni compte
    de dépôt de garantie : les gabarits qui les visent échoueraient sur la
    clé étrangère `compte(numero)` au moment de la saisie, c'est-à-dire
    chez l'utilisateur et pas ici. Les comptes sont donc créés sur les
    bases existantes, à l'identique du seed livré.

    INSERT OR IGNORE : le palier est rejouable, et il ne touche pas un
    compte que l'utilisateur aurait créé lui-même sous le même numéro.
    """
    conn.executemany(
        "INSERT OR IGNORE INTO compte (numero, libelle, type, classe) "
        "VALUES (?,?,?,?)",
        [("164000", "Emprunts auprès des établissements de crédit", "passif", 1),
         ("165000", "Dépôts et cautionnements reçus", "passif", 1),
         ("401000", "Fournisseurs", "passif", 4),
         ("411000", "Locataires", "actif", 4),
         ("758000", "Produits divers de gestion courante", "produit", 7)])


def _palier_8(conn: sqlite3.Connection) -> None:
    """v8 — le justificatif de loyer conserve son identité (passe P).

    Ajoute à `quittance` le type de document (reçu partiel / quittance) et
    les champs figés à l'émission : nom du locataire, adresse du logement,
    identité du bailleur, montant dû. Sans eux, un document déjà remis
    était reconstruit par jointure sur le référentiel COURANT — corriger un
    nom réécrivait rétroactivement tous les justificatifs de ce locataire,
    sous leurs numéros d'origine.

    `assurer_schema` est idempotent et connaît les colonnes à ajouter.
    """
    import quittances
    quittances.assurer_schema(conn)


def _palier_9(conn: sqlite3.Connection) -> None:
    """v9 — suivi des dépôts de déclaration (table depot_declaration).

    Aucune donnée existante n'est touchée : la table naît vide.
    """
    import depots
    depots.assurer_schema(conn)


def _palier_10(conn: sqlite3.Connection) -> None:
    """v10 — charges récurrentes : modèles et tables du moteur d'échéances.

    Aucune donnée existante n'est touchée : les tables naissent vides.
    """
    import recurrentes
    recurrentes.assurer_schema(conn)


def _palier_11(conn: sqlite3.Connection) -> None:
    """v11 — emprunts : tableau de remboursement, rang des échéances du
    moteur (idempotence par emprunt × rang).

    Aucune donnée existante n'est touchée : les tables naissent vides, et
    la colonne `rang` ajoutée vaut NULL pour les échéances déjà générées
    (charges récurrentes, qui n'en ont pas).
    """
    import emprunts
    emprunts.assurer_schema(conn)


def schema_complet(conn: sqlite3.Connection) -> None:
    """TOUT le schéma, en un point. Appelé par le palier 12 sur une base
    existante ET par init_db.init sur une base neuve : les deux ne peuvent
    plus diverger (constat H-23 : une base migrée depuis 8.41 n'avait pas
    `suivi_deficits`, qu'une base neuve avait).

    13 CREATE TABLE et 8 ALTER TABLE se faisaient à la volée, au premier
    appel d'une fonction — souvent de LECTURE : afficher /immobilisations
    modifiait durablement le schéma, et une page de lecture prenait le
    verrou d'écriture (constat H-17). Idempotent, sans commit."""
    import amortissement
    import cession
    import depots
    import echeancier
    import emprunts
    import fiscal
    import gabarits
    import intangibilite
    import operations
    import parametres
    import quittances
    import recurrentes
    import veille_fiscale
    cession.assurer_schema(conn)
    amortissement.assurer_colonnes_revision(conn)
    operations.assurer_colonne_annulee(conn)
    quittances.assurer_schema(conn)
    depots.assurer_schema(conn)
    echeancier.assurer_schema(conn)
    recurrentes.assurer_schema(conn)
    emprunts.assurer_schema(conn)
    gabarits.assurer_table(conn)
    parametres.assurer(conn)
    veille_fiscale._table_meta(conn)
    fiscal.assurer_schema(conn)          # après cession : compte 675000
    intangibilite.assurer_schema(conn)


def _palier_12(conn: sqlite3.Connection) -> None:
    """v12 — schéma complet en un point (H-17, H-23), reconstitution du suivi
    des déficits des bases antérieures à 8.50 (H-23), instantanés de clôture
    et intangibilité des exercices clos (H-12, classe A)."""
    schema_complet(conn)
    import fiscal
    fiscal.reconstituer_suivi_deficits(conn)
    import intangibilite
    intangibilite.instantaner_exercices_clos(conn)


PALIERS = {2: _palier_2, 3: _palier_3, 4: _palier_4, 5: _palier_5,
           6: _palier_6, 7: _palier_7, 8: _palier_8, 9: _palier_9,
           10: _palier_10, 11: _palier_11, 12: _palier_12}

# Garde-fou de développement. La boucle de `migrer` ignorait silencieusement
# un palier absent, puis marquait la base au niveau du logiciel : une base
# à laquelle il manque une table se déclarait à jour, n'était plus jamais
# examinée, et l'erreur ne se manifestait qu'à la première requête sur le
# schéma manquant — à une date arbitraire, sans lien apparent avec la mise
# à jour. Cette assertion fait échouer la suite de tests dès qu'on relève
# VERSION_SCHEMA sans écrire le palier correspondant.
assert set(PALIERS) == set(range(2, init_db.VERSION_SCHEMA + 1)), (
    f"Paliers de migration incomplets : {sorted(PALIERS)} pour un schéma "
    f"en version {init_db.VERSION_SCHEMA}. Ajoutez le palier manquant — "
    "sans lui, la base serait marquée à jour sans l'être.")


def migrer(db_path: str) -> dict:
    """Met une base au niveau du logiciel. Retourne
    {"avant": v, "apres": v, "sauvegarde": chemin|None}."""
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        avant = init_db.version_base(conn)
        if avant >= init_db.VERSION_SCHEMA:
            return {"avant": avant, "apres": avant, "sauvegarde": None}
        sauvegarde = perennite.sauvegarder(db_path, "avant-migration")
        for palier in range(max(avant, 1) + 1, init_db.VERSION_SCHEMA + 1):
            fn = PALIERS.get(palier)
            if fn:
                fn(conn)
        init_db.marquer_version(conn)
        conn.commit()
        return {"avant": avant, "apres": init_db.VERSION_SCHEMA,
                "sauvegarde": sauvegarde}
    finally:
        conn.close()


def migrer_tous(chemins: list[str]) -> list[dict]:
    """Migre tous les dossiers du registre (appelé au démarrage). Une base
    qui échoue n'empêche pas les autres — l'erreur est rapportée."""
    resultats = []
    for chemin in chemins:
        try:
            r = migrer(chemin)
            r["chemin"] = chemin
            resultats.append(r)
        except Exception as exc:            # noqa: BLE001 — rapport démarrage
            resultats.append({"chemin": chemin, "erreur": str(exc)})
    return resultats
