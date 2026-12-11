# Compta LMNP — Copyright © 2026 Sylvain FAURE et les contributeurs.
# SPDX-License-Identifier: AGPL-3.0-or-later

"""
Pérennité du dossier comptable — J6.

Deux protections complémentaires :

1. SAUVEGARDES de la base (`sauvegardes/`) : copie horodatée de compta.db,
   réalisée via l'API backup de SQLite (cohérente même si une écriture est en
   cours — contrairement à un simple `cp`). Rotation automatique : seules les
   N copies les plus récentes sont conservées. Déclencheurs :
     - au démarrage de l'application (une fois par jour) ;
     - avant chaque clôture (l'opération la plus lourde de conséquences).

2. ARCHIVAGE des FEC (`archives/`) : à chaque clôture, le FEC de l'exercice
   est exporté et figé avec son empreinte SHA-256 dans `manifeste.csv`.
   C'est la piste d'audit : on peut prouver à tout moment qu'un FEC archivé
   n'a pas été modifié depuis sa production (`verifier_archives()`).

Aucune dépendance externe : sqlite3 + hashlib de la bibliothèque standard.
"""
from __future__ import annotations

import hashlib
import os
import sqlite3
import tempfile
from datetime import datetime

import export_fec

GARDER_DEFAUT = 30          # nombre de sauvegardes conservées (rotation)
MANIFESTE = "manifeste.csv"


# ── Sauvegardes de la base ───────────────────────────────────────────────────

def _sous_dossier(db_path: str, nom: str) -> str:
    """Répertoire annexe d'une base, PROPRE à cette base.

    Le nom du fichier entre dans le chemin. Sans cela, deux bases placées
    côte à côte — c'est le cas du dossier principal (`compta.db`) et du bac
    à sable (`bac_a_sable.db`) — partageaient leurs sauvegardes ET leurs
    archives. Conséquences observées : la page Archives du bac à sable
    servait les FEC de la comptabilité RÉELLE, et chaque réinitialisation
    du bac à sable déposait une copie dans les sauvegardes réelles, copie
    que la protection des motifs de sûreté empêchait ensuite d'effacer.

    Le dossier principal garde son emplacement historique, pour ne pas
    rendre invisibles les sauvegardes et archives déjà en place.
    """
    base = os.path.dirname(os.path.abspath(db_path))
    stem = os.path.splitext(os.path.basename(db_path))[0]
    if stem == "compta":
        return os.path.join(base, nom)
    return os.path.join(base, nom, stem)


def dossier_sauvegardes(db_path: str) -> str:
    return _sous_dossier(db_path, "sauvegardes")


def sauvegarder(db_path: str, motif: str = "manuel",
                garder: int = GARDER_DEFAUT, epargner=()) -> str | None:
    """
    Copie horodatée de la base → sauvegardes/<nom>-AAAAMMJJ-HHMMSS-<motif>.db
    Retourne le chemin créé, ou None si la base n'existe pas encore.
    """
    if not os.path.exists(db_path):
        return None
    dossier = dossier_sauvegardes(db_path)
    os.makedirs(dossier, exist_ok=True)
    stem = os.path.splitext(os.path.basename(db_path))[0]
    horodatage = datetime.now().strftime("%Y%m%d-%H%M%S")
    motif_sain = "".join(c if c.isalnum() or c in "-_" else "-" for c in motif)
    cible = os.path.join(dossier, f"{stem}-{horodatage}-{motif_sain}.db")
    # Le nom ne porte que la SECONDE. Deux sauvegardes déclenchées dans la
    # même seconde — deux restaurations lancées ensemble, par exemple —
    # visaient le même fichier, et la seconde écrasait la première : la
    # copie de sûreté censée permettre le retour en arrière contenait alors
    # l'état DÉJÀ restauré, et les données d'avant la première demande
    # n'existaient plus nulle part. Comme pour les archives, on suffixe
    # plutôt que d'écraser : une copie de sûreté ne se remplace jamais.
    #
    # Mais suffixer après un `os.path.exists` reste un « vérifier puis
    # agir » : entre le test et la création, l'autre appelant passe. Deux
    # threads obtenaient ainsi le MÊME chemin, chacun croyant tenir sa
    # copie (constat T-04). Le nom est donc RÉSERVÉ par une création
    # exclusive — `O_CREAT | O_EXCL` échoue si le fichier existe déjà, et
    # cet échec est atomique au niveau du système de fichiers. C'est le
    # seul moyen de transformer un test en garantie.
    n = 1
    while True:
        try:
            os.close(os.open(cible, os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                             0o600))
            break                                # nom réservé, il est à nous
        except FileExistsError:
            n += 1
            cible = os.path.join(
                dossier, f"{stem}-{horodatage}-{motif_sain}-{n}.db")
            if n > 1000:                         # garde-fou : jamais atteint
                raise RuntimeError(
                    "Impossible de réserver un nom de sauvegarde dans "
                    f"{dossier} après 1000 tentatives.") from None
    # Le fichier réservé est VIDE : sqlite3.connect l'adopte et `backup()`
    # y écrit la base complète. Si quoi que ce soit échoue ensuite, on
    # retire cette coquille — mais jamais celle d'un autre appelant, que
    # l'exclusivité ci-dessus nous a précisément empêché d'obtenir.

    try:
        src = sqlite3.connect(db_path)
        try:
            dst = sqlite3.connect(cible)
            try:
                src.backup(dst)                # copie cohérente (API SQLite)
            finally:
                dst.close()
        finally:
            src.close()
    except BaseException:
        # La coquille réservée ne doit pas survivre à l'échec : elle
        # figurerait dans la liste des sauvegardes, où un fichier vide
        # serait pris pour une protection.
        try:
            os.remove(cible)
        except OSError:
            pass
        raise

    # UNE COPIE N'EST PAS UNE SAUVEGARDE tant qu'on n'a pas vérifié qu'elle
    # se relit. L'API `backup` garantit une copie fidèle, pas la validité
    # de ce qu'elle copie : une base dont le schéma a été corrompu donnait
    # une copie tout aussi corrompue, et `sauvegarder` retournait son
    # chemin comme un succès. Le défaut n'apparaissait qu'au moment où l'on
    # avait besoin de la copie — c'est-à-dire trop tard.
    probleme = _copie_inutilisable(cible)
    if probleme:
        # On retire la copie : la laisser sur le disque la ferait figurer
        # dans la liste des sauvegardes, où elle serait prise pour une
        # protection alors qu'elle n'en est pas une.
        try:
            os.remove(cible)
        except OSError:
            pass
        raise ValueError(
            f"Sauvegarde abandonnée : la copie produite est inutilisable "
            f"({probleme}). Le fichier a été retiré. La base d'origine est "
            "peut-être endommagée — vérifiez-la avant de continuer, et "
            "conservez les sauvegardes antérieures.")

    # EMPREINTE de la sauvegarde, à côté d'elle. Une sauvegarde falsifiée
    # (résultat figé de 1 303,31 € contre 303,31 € dans les écritures) se
    # restaurait sans un mot (constat H-12). L'empreinte est vérifiée avant
    # toute restauration.
    with open(cible + ".sha256", "w", encoding="utf-8") as f:
        f.write(_sha256(cible) + "\n")
    _rotation(dossier, stem, garder, epargner=epargner)
    return cible


def empreinte_sauvegarde_conforme(chemin: str) -> bool | None:
    """True si l'empreinte enregistrée correspond, False si elle diffère,
    None si la sauvegarde n'en a pas (antérieure à cette protection)."""
    temoin = chemin + ".sha256"
    if not os.path.exists(temoin):
        return None
    with open(temoin, encoding="utf-8") as f:
        attendue = f.read().strip()
    return _sha256(chemin) == attendue


def _copie_inutilisable(chemin: str) -> str:
    """Motif rendant une copie inexploitable, ou chaîne vide si elle l'est.

    On demande à la copie exactement ce qu'on lui demandera le jour d'une
    restauration : être une base SQLite saine, et porter les tables sans
    lesquelles elle ne restituerait rien.
    """
    try:
        if os.path.getsize(chemin) == 0:
            return "fichier vide"
        c = sqlite3.connect(chemin)
        try:
            verdict = c.execute("PRAGMA integrity_check").fetchone()[0]
            if verdict != "ok":
                return f"integrity_check : {verdict}"
            for table in ("ecriture", "ligne", "exercice"):
                c.execute(f"SELECT COUNT(*) FROM {table}")
        finally:
            c.close()
    except (OSError, sqlite3.DatabaseError) as exc:
        return f"{type(exc).__name__} : {exc}"
    return ""


def _max_quittance(chemin: str) -> int | None:
    """Plus haut numéro de quittance d'une base.

    0 si la table est absente — un dossier qui n'a jamais quittancé —, mais
    **None si la lecture ÉCHOUE**. Les deux étaient confondus : un compteur
    devenu illisible passait pour l'absence de toute quittance, la garde ne
    voyait donc aucun recul de numérotation, et le numéro d'un document
    déjà remis à un locataire pouvait être réattribué à un autre.
    """
    if not os.path.exists(chemin):
        return 0
    try:
        c = sqlite3.connect(chemin)
        try:
            tables = {r[0] for r in c.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            if "quittance" not in tables:
                return 0                 # dossier sans quittance : cas normal
            return c.execute(
                "SELECT COALESCE(MAX(numero), 0) FROM quittance").fetchone()[0]
        finally:
            c.close()
    except sqlite3.DatabaseError:
        return None


def _avertir_quittances_perdues(db_path: str, sauvegarde: str) -> None:
    avant, apres = _max_quittance(db_path), _max_quittance(sauvegarde)
    # Lecture impossible du compteur. On refuse — SAUF si la base courante
    # est elle-même globalement inexploitable : c'est alors précisément le
    # sinistre que la restauration vient réparer, et bloquer reviendrait à
    # enfermer l'utilisateur dans sa panne. Le cas visé ici est l'autre :
    # une base par ailleurs saine dont la table des quittances ne se lit
    # plus, où l'échec de lecture était pris pour « aucune quittance » et
    # laissait réattribuer le numéro d'un document déjà remis.
    base_exploitable = not _copie_inutilisable(db_path) \
        if os.path.exists(db_path) else False
    if (avant is None and base_exploitable) or apres is None:
        ou = "la base actuelle" if avant is None else "la sauvegarde"
        raise ValueError(
            f"Impossible de lire la numérotation des quittances dans {ou} : "
            "la restauration est refusée. Un document déjà remis à un "
            "locataire porte un numéro qui ne doit jamais être réattribué, "
            "et le logiciel ne peut pas vérifier ici qu'il ne le sera pas. "
            "Rétablissez la table des quittances, ou exportez la liste des "
            "quittances émises avant de recommencer.")
    if avant is None or apres is None:
        return                       # sinistre global : la restauration passe
    if avant > apres:
        raise ValueError(
            f"Cette restauration ferait reculer la numérotation des "
            f"quittances : la base porte des quittances jusqu'au "
            f"n° {avant:05d}, la sauvegarde s'arrête au n° {apres:05d}.\n\n"
            f"{avant - apres} quittance(s) déjà émise(s) — et probablement "
            "remise(s) à vos locataires — disparaîtraient, et leurs numéros "
            "seraient réattribués à d'autres documents. Deux quittances "
            "porteraient alors le même numéro.\n\n"
            "Si vous voulez malgré tout restaurer, exportez d'abord la liste "
            "des quittances émises depuis la page Quittances.")


def _version_trop_recente(chemin: str):
    """(version de la base, version connue) si la base vient d'une version
    postérieure du logiciel ; None sinon ou si l'information manque."""
    try:
        import init_db
        c = sqlite3.connect(chemin)
        try:
            version = init_db.version_base(c)
        finally:
            c.close()
        connue = init_db.VERSION_SCHEMA
    except Exception as exc:                         # noqa: BLE001
        # La sauvegarde a passé integrity_check juste avant : une version
        # illisible n'est pas « pas trop récente » (constat H-11).
        raise ValueError(
            f"Restauration refusée : la version du schéma de "
            f"{os.path.basename(chemin)} n'a pas pu être lue ({exc}).") from exc
    return (version, connue) if version and version > connue else None


def _base_saine(chemin: str) -> bool:
    """La base s'ouvre-t-elle et passe-t-elle `quick_check` ?"""
    try:
        c = sqlite3.connect(chemin)
        try:
            return c.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        finally:
            c.close()
    except sqlite3.DatabaseError:
        return False


def _identite(chemin: str) -> tuple | None:
    """(nom de l'exploitant, SIREN, libellés des biens) d'une base, ou None
    si la base est endommagée. Une base SAINE dont l'identité ne se lit pas
    fait lever : la garde approuvait faute de pouvoir lire (constat H-11)."""
    try:
        c = sqlite3.connect(chemin)
        try:
            exp = c.execute("SELECT nom, siren FROM exploitant "
                            "ORDER BY id LIMIT 1").fetchone()
            biens = tuple(sorted(
                r[0] for r in c.execute("SELECT libelle FROM bien")))
        finally:
            c.close()
    except sqlite3.DatabaseError as exc:
        if _base_saine(chemin):
            raise ValueError(
                "Restauration refusée : l'identité du dossier n'a pas pu "
                f"être lue ({exc}), et rien ne garantit alors que la "
                "sauvegarde provient bien de ce dossier.") from exc
        return None
    return (None, None, biens) if exp is None else (exp[0], exp[1], biens)


def _identites_incompatibles(db_path: str, sauvegarde: str) -> str:
    """Motif d'incompatibilité entre deux bases, ou chaîne vide.

    Prudence volontaire : une identité illisible, absente des deux côtés,
    ou un dossier encore vierge ne font conclure à RIEN. On ne refuse que
    sur une contradiction constatée.
    """
    ici, la_bas = _identite(db_path), _identite(sauvegarde)
    if ici is None or la_bas is None:
        return ""
    nom_ici, siren_ici, biens_ici = ici
    nom_la, siren_la, biens_la = la_bas
    if siren_ici and siren_la and siren_ici != siren_la:
        return f"SIREN {siren_la} au lieu de {siren_ici}"
    if nom_ici and nom_la and nom_ici != nom_la:
        return f"exploitant « {nom_la} » au lieu de « {nom_ici} »"
    if biens_ici and biens_la and not (set(biens_ici) & set(biens_la)):
        return (f"aucun bien commun ({', '.join(biens_la)} au lieu de "
                f"{', '.join(biens_ici)})")
    return ""


def restaurer(db_path: str, sauvegarde: str, *,
              perdre_depots: bool = False) -> str:
    """
    Restaure la base depuis une sauvegarde, avec deux garde-fous :
      1. la sauvegarde est vérifiée AVANT d'écraser quoi que ce soit
         (PRAGMA integrity_check) — on ne remplace jamais une base abîmée
         par une sauvegarde encore plus abîmée ;
      2. l'état courant est d'abord copié en « avant-restauration », pour
         que la restauration soit elle-même réversible.
    Les dépôts de déclaration de la base courante sont reportés dans la base
    restaurée (voir plus bas) ; `perdre_depots=True` lève le refus opposé
    quand l'un d'eux porte sur un exercice absent de la sauvegarde. Cette
    option n'est exposée ni dans l'interface ni en ligne de commande, À
    DESSEIN : elle sert aux scripts et aux tests. L'utilisateur passe par la
    suppression des dépôts concernés, une par une (message de refus).
    Retourne le chemin de la copie de sûreté créée avant restauration
    (ou une chaîne vide si la base n'existait pas).
    """
    if not os.path.exists(sauvegarde):
        raise ValueError(f"Sauvegarde introuvable : {sauvegarde}")
    # 0. Empreinte : une sauvegarde modifiée depuis sa création est refusée,
    #    avant tout autre examen de son contenu (constat H-12).
    if empreinte_sauvegarde_conforme(sauvegarde) is False:
        raise ValueError(
            f"La sauvegarde {os.path.basename(sauvegarde)} a été modifiée "
            "depuis sa création (son empreinte ne correspond plus) — "
            "restauration refusée. Choisissez une autre sauvegarde.")
    # La sauvegarde doit appartenir AU DOSSIER que l'on restaure. Rien ne
    # le vérifiait, et tous les dossiers nomment leur base « compta.db » :
    # leurs sauvegardes sont donc strictement homonymes. Restaurer la
    # mauvaise remplaçait une comptabilité par une autre, en silence, les
    # deux contrôles d'intégrité passant sans broncher.
    attendu = os.path.realpath(dossier_sauvegardes(db_path))
    reel = os.path.realpath(os.path.dirname(sauvegarde))
    if reel == attendu:
        # …mais le répertoire est un ACCIDENT DE RANGEMENT, pas une preuve
        # d'appartenance : il suffisait d'y déposer la copie d'un autre
        # dossier pour qu'elle soit acceptée, et une comptabilité en
        # remplaçait une autre. Ce qui identifie un dossier est ce qu'il
        # contient — son exploitant et ses biens.
        ecart = _identites_incompatibles(db_path, sauvegarde)
        if ecart:
            raise ValueError(
                "Cette sauvegarde ne provient pas de ce dossier : " + ecart
                + ". Elle a sans doute été déposée ici par erreur. La "
                  "restaurer remplacerait cette comptabilité par une autre.")
    if reel != attendu:
        raise ValueError(
            "Cette sauvegarde n'appartient pas au dossier courant.\n"
            f"  attendue dans : {attendu}\n"
            f"  trouvée dans  : {reel}\n"
            "Tous les dossiers nomment leurs sauvegardes de la même façon : "
            "restaurer celle d'un autre dossier remplacerait cette "
            "comptabilité par une autre. Sélectionnez la sauvegarde depuis "
            "la page « Dossiers » du dossier concerné.")
    # Les quittances ont été REMISES À DES TIERS : une restauration qui
    # les efface libère leurs numéros, et la numérotation — que le logiciel
    # garantit continue et vérifiable — recommencerait à un rang déjà
    # utilisé. On avertit plutôt que de laisser deux documents porter le
    # même numéro chez deux locataires.
    _avertir_quittances_perdues(db_path, sauvegarde)

    # 1. Intégrité de la sauvegarde
    try:
        s = sqlite3.connect(sauvegarde)
        try:
            verdict = s.execute("PRAGMA integrity_check").fetchone()[0]
            n_ecr = s.execute("SELECT COUNT(*) FROM ecriture").fetchone()[0]
        finally:
            s.close()
    except sqlite3.DatabaseError as exc:
        raise ValueError(f"Le fichier {os.path.basename(sauvegarde)} n'est pas "
                         f"une base valide : {exc}") from None
    if verdict != "ok":
        raise ValueError(f"La sauvegarde {os.path.basename(sauvegarde)} est "
                         f"corrompue (integrity_check : {verdict}) — "
                         "restauration refusée.")
    if n_ecr == 0:
        raise ValueError(f"La sauvegarde {os.path.basename(sauvegarde)} ne "
                         "contient aucune écriture — restauration refusée "
                         "(choisissez une autre sauvegarde).")
    # Une sauvegarde produite par une version PLUS RÉCENTE du logiciel était
    # installée, puis le garde de version bloquait le dossier entier : la
    # restauration s'annonçait réussie et rendait la comptabilité
    # inaccessible dans la foulée. On vérifie avant d'écraser.
    trop_recente = _version_trop_recente(sauvegarde)
    if trop_recente:
        raise ValueError(
            f"La sauvegarde {os.path.basename(sauvegarde)} a été produite par "
            f"une version plus récente du logiciel (schéma {trop_recente[0]}, "
            f"celui-ci en connaît {trop_recente[1]}). La restaurer rendrait "
            "ce dossier inaccessible : mettez d'abord le logiciel à jour.")
    # 1 bis. Un dépôt de déclaration est un fait du MONDE RÉEL : revenir à
    #        une comptabilité d'avant clôture ne « dé-dépose » rien auprès de
    #        l'administration. Les dépôts de la base courante sont donc
    #        reportés dans la base restaurée — c'est ce qui permet, après
    #        reclôture, de signaler que les chiffres ont changé depuis le
    #        dépôt. Si l'exercice d'un dépôt n'existe pas dans la sauvegarde,
    #        le report est impossible (clé étrangère) : on refuse plutôt que
    #        de le perdre en silence, comme pour les quittances.
    import depots as _depots
    try:
        depots_courants = (_depots.lire_pour_report(db_path)
                           if os.path.exists(db_path) else None)
    except _depots.LectureDepotsImpossible as exc:
        # Base SAINE mais lecture en échec : on refuse — les dépôts
        # postérieurs à la sauvegarde disparaissaient sinon sans un mot
        # (constat H-11). Base ENDOMMAGÉE : la restauration est justement le
        # remède, et la copie « avant-restauration » conserve l'original.
        if _base_saine(db_path):
            raise ValueError(
                "Restauration refusée, rien n'a été modifié : les dépôts de "
                "déclaration de ce dossier n'ont pas pu être lus "
                f"({exc}). Les restaurer à l'aveugle pourrait effacer la "
                "trace d'une déclaration déposée. Fermez les autres "
                "fenêtres du logiciel et réessayez.") from exc
        depots_courants = None
    if depots_courants:
        perdus = _depots.orphelins(depots_courants, sauvegarde)
        if perdus and not perdre_depots:
            raise ValueError(
                f"Cette restauration ferait disparaître {len(perdus)} dépôt(s) "
                "de déclaration enregistré(s), faute d'exercice correspondant "
                "dans la sauvegarde :\n  - " + "\n  - ".join(perdus) + "\n\n"
                "Ces déclarations ont réellement été déposées. Choisissez de "
                "préférence une sauvegarde plus récente, qui contient ces "
                "exercices. Pour revenir malgré tout à celle-ci : notez les "
                "dates et références ci-dessus, supprimez ces dépôts depuis "
                "la page Liasse de leur exercice, puis relancez la "
                "restauration.\n\n"
                "Il n'y a volontairement pas de bouton « restaurer quand "
                "même » : la référence d'un accusé de réception est la preuve "
                "d'un dépôt dans les délais, et un passage en force en un clic "
                "devient vite un réflexe. Les supprimer une à une, chacune "
                "confirmée, oblige à les avoir sous les yeux avant qu'elles "
                "disparaissent.")
        if perdus:
            annees = _depots.annees_de(sauvegarde)
            depots_courants = [d for d in depots_courants if d[1] in annees]
    # 1 ter. La base restaurée se PRÉPARE à côté, report des dépôts compris,
    #        avant de toucher à la base active. Le report se faisait après la
    #        copie : s'il échouait, l'exception était bien annoncée, mais la
    #        base active portait déjà la sauvegarde — 200 € de recettes, la
    #        clôture et deux dépôts disparus (constat W-02). Désormais, un
    #        échec laisse la base active intacte, et rien n'est remplacé.
    # Un nom propre à CET appel : deux restaurations simultanées ne doivent
    # pas préparer dans le même fichier.
    fd, travail = tempfile.mkstemp(
        prefix=os.path.basename(db_path) + ".",
        suffix=".restauration-en-cours",
        dir=os.path.dirname(os.path.abspath(db_path)))
    os.close(fd)
    try:
        _preparer_restauration(sauvegarde, travail, depots_courants)
    except Exception as exc:
        _effacer_base(travail)
        raise ValueError(
            "Restauration abandonnée, la base courante est intacte : la "
            "base restaurée n'a pas pu être préparée (report des dépôts de "
            f"déclaration compris) — {type(exc).__name__} : {exc}") from exc
    try:
        return _publier_restauration(db_path, sauvegarde, travail)
    finally:
        _effacer_base(travail)


def _effacer_base(chemin: str) -> None:
    for f in (chemin, chemin + "-journal", chemin + "-wal", chemin + "-shm"):
        if os.path.exists(f):
            os.remove(f)


def _preparer_restauration(sauvegarde: str, travail: str,
                           depots_courants) -> None:
    """Copie cohérente de la sauvegarde dans `travail`, puis report des
    dépôts de la base courante. Rien n'est encore publié."""
    import depots as _depots
    _effacer_base(travail)
    src = sqlite3.connect(sauvegarde)
    try:
        dst = sqlite3.connect(travail)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    if depots_courants is not None:
        _depots.reporter(travail, depots_courants)


def _publier_restauration(db_path: str, sauvegarde: str,
                          travail: str) -> str:
    """Copie de sûreté, coupure dans le manifeste, puis remplacement de la
    base active par la base préparée. Retourne la copie de sûreté."""
    # 2. Copie de sûreté de l'état courant (peut échouer si la base actuelle
    #    est trop corrompue pour être lue : on la met alors de côté telle
    #    quelle, sans la perdre).
    surete = ""
    if os.path.exists(db_path):
        try:
            # `epargner` : la copie de sûreté déclenche une rotation, qui
            # pouvait supprimer LA SAUVEGARDE QUE L'ON S'APPRÊTE À LIRE —
            # la base active était alors remplacée par du vide, avec un
            # retour annoncé réussi.
            surete = sauvegarder(db_path, "avant-restauration",
                                 epargner=(sauvegarde,)) or ""
        # `ValueError` : depuis que `sauvegarder` vérifie sa copie, une base
        # courante trop abîmée pour produire une copie relisible ressort
        # par là. C'est exactement le cas que cette branche traite — on met
        # la base de côté telle quelle plutôt que de la perdre.
        except (sqlite3.DatabaseError, ValueError):
            surete = db_path + ".corrompue-" + datetime.now().strftime("%Y%m%d-%H%M%S")
            os.replace(db_path, surete)
    # 2 bis. La restauration COUPE L'HISTOIRE du dossier en deux. Les FEC
    #        archivés avant elle décrivent un état que la base ne porte
    #        plus : deux archives du même exercice peuvent coexister, toutes
    #        deux intègres au sens de leur empreinte, et rien ne disait
    #        laquelle fait foi. L'utilisateur devait reconstruire ce
    #        contexte hors du logiciel. On inscrit donc la coupure dans le
    #        manifeste, à sa date, entre les deux séries — APRÈS le
    #        remplacement : inscrite avant, un arrêt brutal entre les deux
    #        laissait le manifeste annoncer une restauration qui n'avait pas
    #        eu lieu (constat H-41).

    # 3. Restauration par copie SQLite (cohérente), pas par copie de fichier :
    #    la base préparée remplace la base active en une seule transaction
    #    de copie. La sauvegarde elle-même a déjà été lue.
    src = sqlite3.connect(travail)
    try:
        dst = sqlite3.connect(db_path)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    _marquer_restauration(db_path, sauvegarde)
    return surete


def nettoyer_restes(db_path: str) -> list[str]:
    """Efface ce qu'un arrêt brutal a pu laisser (constat H-41) :
      - les bases de travail « *.restauration-en-cours » d'une restauration
        interrompue, jamais nettoyées ;
      - les sauvegardes de 0 octet, réservées puis jamais écrites, qui
        consommaient le quota de rotation au détriment de vraies copies.
    Appelé au démarrage, avant toute nouvelle sauvegarde. Rend ce qui a été
    effacé."""
    effaces = []
    dossier_base = os.path.dirname(os.path.abspath(db_path))
    prefixe = os.path.basename(db_path) + "."
    try:
        noms = os.listdir(dossier_base)
    except OSError:
        noms = []
    for nom in noms:
        if nom.startswith(prefixe) and ".restauration-en-cours" in nom:
            _effacer_base(os.path.join(dossier_base, nom))
            effaces.append(nom)
    dossier = dossier_sauvegardes(db_path)
    if os.path.isdir(dossier):
        for nom in os.listdir(dossier):
            chemin = os.path.join(dossier, nom)
            if nom.endswith(".db") and os.path.isfile(chemin) \
                    and os.path.getsize(chemin) == 0:
                os.remove(chemin)
                effaces.append(nom)
    return effaces


# Motifs de SÛRETÉ : ces sauvegardes précèdent une opération dangereuse et
# sont la seule chose qui permette d'y revenir. Les soumettre à la rotation
# ordinaire les faisait disparaître précisément dans le scénario où elles
# servent — une migration qui échoue chaque jour en reprend une, et la
# première, la seule antérieure à l'incident, sortait du quota en deux
# semaines.
MOTIFS_SURETE = ("avant-migration", "avant-restauration",
                 "avant-reinitialisation", "avant-cloture")


def _rotation(dossier: str, stem: str, garder: int, epargner=()) -> None:
    """Ne conserve que les `garder` sauvegardes ORDINAIRES les plus récentes.

    Les sauvegardes de sûreté (MOTIFS_SURETE) sont hors quota : elles ne
    sont jamais effacées automatiquement. `epargner` protège en outre des
    fichiers nommément — voir `restaurer`, qui y met sa propre source.
    """
    protege = {os.path.realpath(p) for p in epargner}
    fichiers = sorted(
        f for f in os.listdir(dossier)
        if f.startswith(stem + "-") and f.endswith(".db")
        and os.path.getsize(os.path.join(dossier, f)) > 0   # H-41
        and not any(m in f for m in MOTIFS_SURETE)
        and os.path.realpath(os.path.join(dossier, f)) not in protege)
    for ancien in fichiers[:-garder] if garder > 0 else fichiers:
        os.remove(os.path.join(dossier, ancien))
        if os.path.exists(os.path.join(dossier, ancien + ".sha256")):
            os.remove(os.path.join(dossier, ancien + ".sha256"))


def sauvegarde_quotidienne(db_path: str) -> str | None:
    """
    Sauvegarde « demarrage » au plus une fois par jour : si une sauvegarde
    de démarrage datée d'aujourd'hui existe déjà, ne fait rien.
    """
    if not os.path.exists(db_path):
        return None
    dossier = dossier_sauvegardes(db_path)
    stem = os.path.splitext(os.path.basename(db_path))[0]
    aujourd_hui = datetime.now().strftime("%Y%m%d")
    prefixe = f"{stem}-{aujourd_hui}-"
    if os.path.isdir(dossier):
        for f in os.listdir(dossier):
            if f.startswith(prefixe) and f.endswith("-demarrage.db"):
                # La décision se prenait sur le SEUL NOM du fichier. Un
                # fichier de zéro octet — une coupure pendant la copie du
                # matin — suffisait donc à dire « déjà fait aujourd'hui »,
                # et aucune sauvegarde utilisable n'était plus créée de la
                # journée. Le fichier vide figurait même dans la liste des
                # sauvegardes, où il passait pour une protection.
                if not _copie_inutilisable(os.path.join(dossier, f)):
                    return None                # déjà fait, et exploitable
    return sauvegarder(db_path, "demarrage")


def sauvegardes_quotidiennes(chemins: list[str]) -> list[str]:
    """Sauvegarde quotidienne de CHAQUE base fournie (J8 : le démarrage doit
    protéger tous les dossiers du registre, pas seulement le principal)."""
    faites = []
    for chemin in chemins:
        s = sauvegarde_quotidienne(chemin)
        if s:
            faites.append(s)
    return faites


def lister_sauvegardes(db_path: str) -> list[dict]:
    """Liste (récentes d'abord) : nom, chemin, taille, horodatage lisible."""
    dossier = dossier_sauvegardes(db_path)
    if not os.path.isdir(dossier):
        return []
    stem = os.path.splitext(os.path.basename(db_path))[0]
    out = []
    for f in sorted(os.listdir(dossier), reverse=True):
        if f.startswith(stem + "-") and f.endswith(".db"):
            chemin = os.path.join(dossier, f)
            out.append({"nom": f, "chemin": chemin,
                        "taille": os.path.getsize(chemin)})
    return out


# ── Archivage FEC + piste d'audit ────────────────────────────────────────────

def _sha256(chemin: str) -> str:
    h = hashlib.sha256()
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(65536), b""):
            h.update(bloc)
    return h.hexdigest()


def dossier_archives(db_path: str) -> str:
    return _sous_dossier(db_path, "archives")


def archiver_fec(conn: sqlite3.Connection, annee: int, db_path: str) -> dict:
    """
    Exporte le FEC de l'exercice dans archives/ (nom horodaté, jamais écrasé)
    et consigne son empreinte SHA-256 dans archives/manifeste.csv :

        horodatage;fichier;exercice;sha256

    Retourne {"chemin", "sha256", "manifeste"}.
    """
    dossier = dossier_archives(db_path)
    os.makedirs(dossier, exist_ok=True)
    horodatage = datetime.now().strftime("%Y%m%d-%H%M%S")
    nom = f"FEC{annee}-cloture-{horodatage}.txt"
    chemin = os.path.join(dossier, nom)
    # Une archive n'est JAMAIS écrasée : en cas de collision d'horodatage
    # (deux clôtures dans la même seconde), on suffixe -2, -3, …
    n = 1
    while os.path.exists(chemin):
        n += 1
        nom = f"FEC{annee}-cloture-{horodatage}-{n}.txt"
        chemin = os.path.join(dossier, nom)
    export_fec.exporter(conn, annee, chemin)
    empreinte = _sha256(chemin)

    manifeste = os.path.join(dossier, MANIFESTE)
    _ajouter_au_manifeste(manifeste, [
        datetime.now().isoformat(timespec="seconds"), nom, str(annee),
        empreinte])
    return {"chemin": chemin, "sha256": empreinte, "manifeste": manifeste}


ENTETE_MANIFESTE = "horodatage;fichier;exercice;sha256;chaine"


def _maillon(precedent: str, champs: list[str]) -> str:
    """Empreinte d'une ligne du manifeste, CHAÎNÉE à la précédente : réécrire
    une archive ET son empreinte ne suffit plus, il faut réécrire toute la
    suite — et l'instantané en base ne suit pas (constat H-12)."""
    return hashlib.sha256((precedent + "|" + ";".join(champs)).encode(
        "utf-8")).hexdigest()


def _dernier_maillon(manifeste: str) -> str:
    dernier = "origine"
    if os.path.exists(manifeste):
        with open(manifeste, encoding="utf-8") as f:
            for ligne in f:
                champs = ligne.rstrip("\n").split(";")
                if len(champs) == 5 and champs[0] != "horodatage":
                    dernier = champs[4]
    return dernier


def _ajouter_au_manifeste(manifeste: str, champs: list[str]) -> None:
    nouveau = not os.path.exists(manifeste)
    precedent = _dernier_maillon(manifeste)
    with open(manifeste, "a", encoding="utf-8", newline="") as f:
        if nouveau:
            f.write(ENTETE_MANIFESTE + "\n")
        f.write(";".join(champs + [_maillon(precedent, champs)]) + "\n")


MARQUE_RESTAURATION = "-- RESTAURATION"


def _marquer_restauration(db_path: str, sauvegarde: str) -> None:
    """Inscrit la coupure d'histoire dans le manifeste des archives."""
    dossier = dossier_archives(db_path)
    manifeste = os.path.join(dossier, MANIFESTE)
    if not os.path.exists(manifeste):
        return                       # aucune archive : rien à départager
    _ajouter_au_manifeste(manifeste, [
        datetime.now().isoformat(timespec="seconds"), MARQUE_RESTAURATION,
        "0", f"dossier restauré depuis {os.path.basename(sauvegarde)} — les "
             "archives ci-dessus décrivent l'état ANTÉRIEUR"])


def archives_par_histoire(db_path: str) -> list[dict]:
    """Archives regroupées par HISTOIRE comptable, la plus récente d'abord.

    Chaque restauration ouvre une histoire nouvelle : les archives qui la
    précèdent restent des documents valides, mais elles ne décrivent plus
    la comptabilité en cours. Les présenter côte à côte sans le dire
    laissait deux FEC du même exercice se contredire en silence.
    """
    dossier = dossier_archives(db_path)
    manifeste = os.path.join(dossier, MANIFESTE)
    if not os.path.exists(manifeste):
        return []
    histoires: list[dict] = [{"courante": True, "rupture": "", "archives": []}]
    with open(manifeste, encoding="utf-8") as f:
        next(f, None)
        for ligne in f:
            champs = ligne.rstrip("\n").split(";")
            if len(champs) not in (4, 5):   # 5 : manifeste chaîné (H-12)
                continue
            horo, nom, _ex, detail = champs[:4]
            if nom == MARQUE_RESTAURATION:
                histoires.insert(0, {"courante": True, "rupture": "",
                                     "archives": []})
                histoires[1]["courante"] = False
                histoires[1]["rupture"] = f"{horo} — {detail}"
                continue
            histoires[0]["archives"].append({"fichier": nom,
                                             "horodatage": horo})
    # `insert(0, …)` a déjà placé les histoires de la plus récente à la
    # plus ancienne : la première est celle en cours.
    return [h for h in histoires if h["archives"] or h["rupture"]]


def motif_archive_non_servable(db_path: str, chemin: str) -> str:
    """Motif refusant de remettre cette archive, ou chaîne vide.

    Le contrôle d'intégrité existait, mais le parcours de téléchargement ne
    l'appelait pas : une archive modifiée était servie comme n'importe
    quelle autre, sans le moindre signal. Une preuve qui ne prouve plus
    rien ne doit pas être remise comme si elle prouvait encore.
    """
    nom = os.path.basename(chemin)
    statuts = {a["fichier"]: a["statut"] for a in verifier_archives(db_path)}
    statut = statuts.get(nom)
    if statut == "ok":
        return ""
    # Statut INCONNU : le fichier n'a jamais été vérifié — renommé, au nom
    # réglementaire par exemple, il échappait au motif « FEC*.txt » et était
    # servi sans contrôle (constat H-12). Inconnu n'est pas « ok ».
    statut = statut or "sans_preuve"
    motif = {
        "chaine_rompue": "la chaîne du manifeste est rompue à cette ligne",
        "contredit_instantane": "son contenu ne correspond plus à "
                                "l'instantané de clôture enregistré en base",
        "modifie": "son contenu ne correspond plus à l'empreinte enregistrée "
                   "lors de son archivage",
        "absent": "le fichier a disparu du dossier d'archives",
        "sans_preuve": "aucune empreinte n'a été conservée pour elle",
    }.get(statut, f"statut « {statut} »")
    return (f"Téléchargement refusé : {nom} — {motif}. Ce fichier ne peut "
            "plus servir de preuve. Réexportez le FEC de l'exercice "
            "concerné, ou restaurez une sauvegarde antérieure.")


def verifier_archives(db_path: str) -> list[dict]:
    """
    Recontrôle chaque FEC archivé contre son empreinte du manifeste.
    Retourne, par entrée : {"fichier", "exercice", "statut"} où statut vaut
    "ok", "modifie" (empreinte différente) ou "absent" (fichier disparu).
    """
    dossier = dossier_archives(db_path)
    manifeste = os.path.join(dossier, MANIFESTE)
    # Le manifeste EST la preuve : son absence alors que des archives
    # existent n'est pas « rien à vérifier », c'est la disparition de ce
    # qui permettait de vérifier. La fonction rendait une liste vide, et
    # tout consommateur cherchant un statut différent de « ok » n'y voyait
    # aucune anomalie.
    # TOUT fichier .txt du dossier : une archive renommée (au nom
    # réglementaire, par exemple) échappait au motif « FEC*.txt » et n'était
    # jamais vérifiée (constat H-12).
    archives = ([f for f in sorted(os.listdir(dossier)) if f.endswith(".txt")]
                if os.path.isdir(dossier) else [])
    if not os.path.exists(manifeste):
        sans = [{"fichier": nom, "exercice": 0, "statut": "sans_preuve"}
                for nom in archives]
        return sans + _exercices_clos_sans_archive(db_path, sans)
    resultats = []
    vus = set()
    precedent = "origine"
    with open(manifeste, encoding="utf-8") as f:
        next(f, None)                                     # entête
        for numero, ligne in enumerate(f, start=2):
            champs = ligne.rstrip("\n").split(";")
            # Une ligne tronquée était simplement SAUTÉE : la preuve
            # portant sur cette archive cessait d'exister, sans un mot.
            # Quatre champs : manifeste antérieur au chaînage ; cinq : chaîné.
            if len(champs) not in (4, 5):
                if ligne.strip():
                    resultats.append({"fichier": f"manifeste ligne {numero}",
                                      "exercice": 0, "statut": "illisible"})
                continue
            chaine_rompue = False
            if len(champs) == 5:
                chaine_rompue = _maillon(precedent, champs[:4]) != champs[4]
                precedent = champs[4]
            _horo, nom, exercice, attendu = champs[:4]
            if nom == MARQUE_RESTAURATION:
                if chaine_rompue:
                    resultats.append({"fichier": f"manifeste ligne {numero}",
                                      "exercice": 0, "statut": "chaine_rompue"})
                continue             # repère d'histoire, pas une archive
            vus.add(nom)
            chemin = os.path.join(dossier, nom)
            if chaine_rompue:
                statut = "chaine_rompue"
            elif not os.path.exists(chemin):
                statut = "absent"
            elif _sha256(chemin) != attendu:
                statut = "modifie"
            elif _contredit_instantane(db_path, chemin, exercice):
                statut = "contredit_instantane"
            else:
                statut = "ok"
            try:
                millesime = int(exercice)
            except ValueError:
                millesime = 0
                statut = "illisible"
            resultats.append({"fichier": nom, "exercice": millesime,
                              "statut": statut})
    # Une archive présente sur le disque mais absente du manifeste n'a plus
    # de preuve d'intégrité : elle doit se voir, elle aussi.
    resultats += [{"fichier": nom, "exercice": 0, "statut": "sans_preuve"}
                  for nom in archives if nom not in vus]
    return resultats + _exercices_clos_sans_archive(db_path, resultats)


def _lignes_hors_entete(chemin: str) -> str:
    """Empreinte des LIGNES d'un FEC archivé (hors en-tête), comparable à
    celle de l'instantané de clôture."""
    h = hashlib.sha256()
    with open(chemin, encoding="utf-8", newline="") as f:
        next(f, None)
        for ligne in f:
            h.update(ligne.encode("utf-8"))
    return h.hexdigest()


def _contredit_instantane(db_path: str, chemin: str, exercice: str) -> bool:
    """L'archive d'un exercice clos doit restituer les lignes de son
    instantané, ancré en base. Archive et manifeste réécrits ensemble
    passaient « ok » (constat H-12) : ils ne s'accordent plus avec la base.
    Une archive antérieure à l'instantané (autre histoire, migration) n'est
    pas jugée sur lui."""
    try:
        annee = int(exercice)
        c = sqlite3.connect(db_path)
        try:
            r = c.execute("SELECT fec_sha256, cree_le FROM instantane_cloture "
                          "WHERE exercice_annee=?", (annee,)).fetchone()
        finally:
            c.close()
    except (ValueError, sqlite3.Error):
        return False
    if r is None or os.path.getmtime(chemin) < _epoch(r[1]) - 120:
        return False
    return _lignes_hors_entete(chemin) != r[0]


def _epoch(iso: str) -> float:
    try:
        return datetime.fromisoformat(iso).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _exercices_clos_sans_archive(db_path: str, resultats: list[dict]
                                 ) -> list[dict]:
    """Un exercice CLOS sans archive valide est signalé. La vérification ne
    portait que sur ce que le manifeste annonçait : un `kill -9` entre le
    commit de clôture et l'archivage, ou un dossier d'archives supprimé,
    laissaient un exercice clos sans FEC, sans un signal (constat H-12)."""
    try:
        c = sqlite3.connect(db_path)
        try:
            clos = [r[0] for r in c.execute(
                "SELECT e.annee FROM exercice e WHERE e.statut='clos' AND "
                "EXISTS (SELECT 1 FROM ecriture x WHERE x.exercice_annee = "
                "e.annee) ORDER BY e.annee")]
        finally:
            c.close()
    except sqlite3.Error:
        return []
    archives_ok = {a["exercice"] for a in resultats if a["statut"] == "ok"}
    return [{"fichier": f"(aucune archive pour {a})", "exercice": a,
             "statut": "manquante"} for a in clos if a not in archives_ok]


def archive_de_cloture(db_path: str, annee: int) -> str | None:
    """Chemin de l'archive FEC VALIDE la plus récente de l'exercice dans
    l'histoire comptable en cours, ou None.

    Les archives d'une histoire abandonnée par une restauration ne
    décrivent plus la comptabilité en cours : elles ne sont pas retenues.
    """
    histoires = archives_par_histoire(db_path)
    courante = ({a["fichier"] for a in histoires[0]["archives"]}
                if histoires and histoires[0]["courante"] else set())
    valides = [a["fichier"] for a in verifier_archives(db_path)
               if a["statut"] == "ok" and a["exercice"] == annee
               and a["fichier"] in courante]
    if not valides:
        return None
    return os.path.join(dossier_archives(db_path), valides[-1])


def fec_a_remettre(conn: sqlite3.Connection, annee: int,
                   db_path: str) -> tuple[bytes, str]:
    """Contenu du FEC à remettre pour `annee`, et sa source : "archive" ou
    "export".

    Un exercice CLOS se remet tel qu'il a été archivé à sa clôture. Le
    réexporter depuis la base produisait un second document pour le même
    exercice : mêmes lignes, mais dans l'ordre du moteur du jour. Une base
    clôturée sous 8.41 (FEC trié par numéro) rendait ainsi un fichier trié
    par date, différent de celui qui avait été déposé (constat H-23).
    Faute d'archive valide, l'exercice est réexporté, comme un exercice
    ouvert.
    """
    import tempfile

    import export_fec
    statut = conn.execute("SELECT statut FROM exercice WHERE annee=?",
                          (annee,)).fetchone()
    if statut and statut[0] == "clos":
        chemin = archive_de_cloture(db_path, annee)
        if chemin is not None:
            with open(chemin, "rb") as f:
                return f.read(), "archive"
    fd, tmp = tempfile.mkstemp(suffix=".txt")
    os.close(fd)
    try:
        export_fec.exporter(conn, annee, tmp)
        with open(tmp, "rb") as f:
            return f.read(), "export"
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def regenerer_archive(conn: sqlite3.Connection, annee: int,
                      db_path: str) -> dict:
    """Régénère l'archive FEC d'un exercice clos qui n'en a plus — à
    condition que ses écritures soient EXACTEMENT celles de son instantané
    de clôture. Sinon, refus : on n'archiverait pas l'état de clôture."""
    import intangibilite
    inst = intangibilite.lire(conn, annee)
    if inst is None:
        raise ValueError(f"L'exercice {annee} n'a pas d'instantané de "
                         "clôture : son FEC de clôture ne peut pas être "
                         "reconstitué avec certitude.")
    if intangibilite.empreinte_fec(conn, annee) != inst["fec_sha256"]:
        raise ValueError(f"Les écritures de {annee} ne correspondent plus à "
                         "son instantané de clôture : régénérer l'archive "
                         "figerait un état modifié. Restaurez une "
                         "sauvegarde.")
    return archiver_fec(conn, annee, db_path)
