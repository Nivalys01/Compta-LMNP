# Compta LMNP — Copyright © 2026 Sylvain FAURE et les contributeurs.
# SPDX-License-Identifier: AGPL-3.0-or-later

import os
import re
import sys

import pytest

# Rend le paquet importable depuis tests/ : la racine pour les points
# d'entrée et les outils (app, cli, verifier_depot…), et modules/ pour les
# modules métier, qui y ont été regroupés pour ne plus noyer LISEZ-MOI.md et
# les lanceurs sous trente-cinq fichiers Python.
_RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _RACINE)
sys.path.insert(0, os.path.join(_RACINE, "modules"))


def source(nom: str) -> str:
    """Chemin du FICHIER SOURCE d'un module, où qu'il vive.

    Les tests qui relisent le code — recherche d'une chaîne, d'un motif, d'un
    commentaire — le trouvaient par `os.path.join(HERE, "fiscal.py")`. Le
    regroupement des modules métier dans modules/ a cassé ces 56 appels d'un
    coup. Passer par ici les rend indifférents à l'emplacement : un module
    peut redéménager sans toucher un seul test.
    """
    direct = os.path.join(_RACINE, nom)
    return direct if os.path.exists(direct) else os.path.join(_RACINE, "modules", nom)


# ── Dossier de référence absent : le dépôt public reste testable ───────────
#
# Le jeu de données RÉEL (reference/) contient l'identité et la comptabilité
# de l'auteur : il n'est pas publié. Sur un clone public, deux réflexes
# opposés seraient également mauvais — laisser la suite échouer (le logiciel
# paraîtrait cassé) ou tout ignorer (il paraîtrait non testé).
#
# On fait donc la part des choses :
#   - la grande majorité des tests vérifient un COMPORTEMENT : on leur
#     substitue le jeu de démonstration anonymisé, et ils tournent ;
#   - seuls les tests de CALAGE, qui reproduisent à l'euro des liasses
#     réelles établies par un professionnel, sont ignorés : leur objet même
#     est cette comparaison, et elle ne peut pas être publique.

# TEST PAR TEST, et non module par module : sauter des modules entiers
# privait le clone public de 68 tests de COMPORTEMENT qui passent avec la
# démonstration (constat H-26). `None` : module entièrement privé (son corps
# vit dans reference/tests_calage/). Sinon : les seuls tests dont l'objet
# est la comparaison au dossier réel — mesurés en levant tout saut sur un
# clone public.
CALAGE_SUR_DOSSIER_REEL = {
    "test_or_liasses_reelles": None,   # le test en or : 3 exercices réels
    "test_j4_j5": None,                # reports et déficits réels
    "test_reprise_liasse": {           # réconciliation du bilan d'ouverture
        "test_reprise_interne_equivalente_a_la_reprise_fec",
        "test_liasse_demo_reconcilie_bilan_ouverture"},
    "test_j0_j1": {                    # premiers calages (bilan, soldes)
        "test_seed_composants", "test_terrain_non_amortissable",
        "test_valeur_brute_totale", "test_actif_net_egal_vnc_liasse",
        "test_capitaux_propres_apres_affectation", "test_stock_39c",
        "test_deficits_total", "test_deficits_ventiles_avec_peremption",
        "test_39c_et_deficit_non_cumules"},
    "test_j3": {"test_fec_reels_conformes"},
    "test_j9_release": {               # contrôle du paquet sur le réel
        "test_paquet_client_sans_donnees_personnelles",
        "test_garde_anti_fuite_bloque",
        "test_paquet_contient_les_fichiers_utilises_par_les_lanceurs",
        "test_garde_paquet_incomplet_bloque"},
    "test_stress_web_fec": {"test_les_fec_reels_restent_conformes"},
}


def pytest_collection_modifyitems(config, items):
    import os as _os

    import pytest as _pytest
    del config

    racine = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    if _os.path.isdir(_os.path.join(racine, "reference")):
        return                      # dossier présent : tout doit s'exécuter

    demo = _os.path.join(racine, "demo", "FEC_DEMO_2025.txt")
    marque = _pytest.mark.skip(
        reason="test de calage sur données réelles — jeu non publié "
               "(voir README, section « Tests »)")
    for item in items:
        module = getattr(item, "module", None)
        if module is None:
            continue
        nom = getattr(module, "__name__", "").rsplit(".", 1)[-1]
        if nom in CALAGE_SUR_DOSSIER_REEL:
            tests = CALAGE_SUR_DOSSIER_REEL[nom]
            if tests is None or getattr(item, "originalname",
                                        item.name) in tests:
                item.add_marker(marque)
                continue
        for attribut in ("FEC2025", "FEC_REF", "FEC_REEL", "FEC"):
            valeur = getattr(module, attribut, None)
            if isinstance(valeur, str) and "reference" in valeur:
                setattr(module, attribut, demo)


# ── Ne rien laisser traîner quand le dossier RÉEL est là (constat E-21) ────
#
# Sur la machine de développement, `dossier_demonstration()` fait pointer le
# mode démo sur `reference/` : la suite écrit donc la comptabilité RÉELLE
# dans les répertoires temporaires de pytest — FEC d'archive, FEC d'import,
# bases. Ces fichiers survivent à la session et pytest en conserve trois
# exécutions.
#
# Il n'y a pas d'exposition à un tiers local : pytest crée
# `/tmp/pytest-of-<user>/` en 0700. Mais ces copies échappent à TOUT ce que
# le projet a mis en place pour se protéger — .gitignore, verifier_depot,
# la garde du paquet — et une sauvegarde système les emporte sans obstacle.
#
# On efface donc l'arborescence temporaire en fin de session, mais SEULEMENT
# si la suite est passée : en cas d'échec, les fichiers sont la matière
# première du diagnostic et les supprimer rendrait l'échec inanalysable.
# Sur un clone public (pas de reference/), rien n'est touché : les données
# y sont anonymisées, et l'inspection reste possible.

# ── Le VRAI dist/ n'appartient pas à la suite ─────────────────────────────
#
# `construire_distribution.construire()` écrivait dans dist/, sous le numéro
# de la version en cours : chaque passage de la suite remplaçait le paquet
# de cette version par le code de l'arbre de travail, et le SUPPRIMAIT
# quand un test provoquait un refus de construction (la garde efface « le
# zip fautif », homonyme du paquet réel). Constaté le 2026-09-25 : les zips
# 8.56.0 et 8.57.0 de dist/ contenaient la version suivante, et une release
# a failli partir avec.
#
# Deux défenses. La fixture redirige toute construction vers un dossier
# jetable, propre au test. La garde de session, elle, ne suppose rien sur
# la façon dont un test construit : elle relève dist/ au début, le compare
# à la fin, et fait ÉCHOUER la session en nommant ce qui a changé.

_DIST_REEL = os.path.join(_RACINE, "dist")
# Les paquets PUBLIÉS, archivés hors de dist/ (docs/PUBLIER_UNE_VERSION.md).
# Aucun code ne doit y écrire ; la garde de session le vérifie aussi.
_PAQUETS_PUBLIES = os.path.join(_RACINE, "paquets-publies")


def etat_dist(dossier: str | None = None) -> dict:
    """{chemin relatif: (taille, SHA-256)} de TOUS les fichiers de
    `dossier`, sous-répertoires compris.

    Relever taille et date du seul premier niveau laissait passer une
    copie qui conserve ses métadonnées, et toute archive rangée un niveau
    plus bas (constat W-05). C'est le contenu qu'il faut garder."""
    import hashlib
    # Lu à l'appel, pas à la définition : la garde se laisse ainsi éprouver
    # sur un dossier jetable.
    dossier = _DIST_REEL if dossier is None else dossier
    if not os.path.isdir(dossier):
        return {}
    etat = {}
    for racine, _dirs, fichiers in os.walk(dossier):
        for nom in fichiers:
            chemin = os.path.join(racine, nom)
            h = hashlib.sha256()
            with open(chemin, "rb") as f:
                for bloc in iter(lambda: f.read(1 << 20), b""):
                    h.update(bloc)
            relatif = os.path.relpath(chemin, dossier).replace(os.sep, "/")
            etat[relatif] = (os.path.getsize(chemin), h.hexdigest())
    return etat


def _paquets_publies() -> str:
    return _PAQUETS_PUBLIES


def ecarts_dist(avant: dict, apres: dict) -> list[str]:
    return ([f"supprimé : {n}" for n in sorted(set(avant) - set(apres))]
            + [f"créé : {n}" for n in sorted(set(apres) - set(avant))]
            + [f"modifié : {n}" for n in sorted(set(avant) & set(apres))
               if avant[n] != apres[n]])


@pytest.fixture(autouse=True)
def _dist_jetable(request, tmp_path_factory, monkeypatch):
    import hashlib

    import construire_distribution
    # Identifiant COMPLET du test : deux tests homonymes de fichiers
    # différents ne partagent pas leur dossier.
    ident = request.node.nodeid
    nom = (re.sub(r"[^A-Za-z0-9_-]", "_", request.node.name)[:50] + "-"
           + hashlib.sha256(ident.encode()).hexdigest()[:8])
    monkeypatch.setattr(construire_distribution, "DOSSIER_SORTIE",
                        str(tmp_path_factory.getbasetemp() / "dist" / nom))


def pytest_sessionstart(session):
    session.config._etat_dist_reel = etat_dist()
    session.config._etat_paquets_publies = etat_dist(_paquets_publies())


def pytest_sessionfinish(session, exitstatus):
    import os as _os
    import shutil as _shutil

    avant = getattr(session.config, "_etat_dist_reel", None)
    publies = getattr(session.config, "_etat_paquets_publies", None)
    if avant is not None:
        ecarts = ecarts_dist(avant, etat_dist()) + [
            f"paquets-publies/ — {e}" for e in
            ecarts_dist(publies or {}, etat_dist(_paquets_publies()))]
        if ecarts:
            rapport = session.config.pluginmanager.get_plugin("terminalreporter")
            message = ("\nLA SUITE A MODIFIÉ dist/ OU paquets-publies/ — les "
                       "paquets de version n'appartiennent pas aux tests :\n  "
                       + "\n  ".join(ecarts)
                       + "\nReconstruisez les paquets concernés depuis leur "
                       "tag avant toute release.")
            if rapport:
                rapport.write_line(message, red=True, bold=True)
            else:
                print(message, file=sys.stderr)
            session.exitstatus = pytest.ExitCode.TESTS_FAILED
            exitstatus = session.exitstatus

    racine = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    if not _os.path.isdir(_os.path.join(racine, "reference")):
        return                          # jeu anonymisé : rien à protéger
    if exitstatus != 0:
        return                          # échec : on garde de quoi analyser
    fabrique = getattr(session.config, "_tmp_path_factory", None)
    base = getattr(fabrique, "_basetemp", None)
    if base:
        _shutil.rmtree(base, ignore_errors=True)


# ── Tests qui EXIGENT le dossier privé ────────────────────────────────────
#
# Depuis la passe F, construire_distribution et verifier_depot REFUSENT de
# conclure sans empreintes : c'est tout l'objet des constats F-01 et F-03,
# un garde-fou qui approuve quand il ne peut pas travailler étant pire que
# pas de garde-fou. Conséquence directe : sur un clone public — donc sur un
# runner d'intégration continue — ces deux outils échouent volontairement,
# et les tests qui les appellent avec eux.
#
# Ils sont donc IGNORÉS quand le dossier privé est absent, comme les tests
# de calage le sont déjà. Ce qu'ils vérifient n'a de sens que là où la
# frontière existe : sur le poste qui détient les données réelles.

def dossier_prive_present() -> bool:
    import os as _os
    racine = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
    return (_os.path.isdir(_os.path.join(racine, "reference"))
            and _os.path.isfile(_os.path.join(racine, "seed_exemple.sql")))


def exiger_dossier_prive() -> None:
    """À appeler en tête d'un test qui ne peut pas s'exécuter sans lui."""
    import pytest as _pytest
    if not dossier_prive_present():
        _pytest.skip("exige le dossier privé (reference/ + seed_exemple.sql) : "
                     "les gardes de publication refusent de conclure sans "
                     "empreintes — voir passe F, constats F-01 et F-03")


# ── Tests qui relisent le TEXTE d'un PDF produit ──────────────────────────
#
# L'extraction passe par `pdftotext` (poppler), un binaire externe. Quatre
# fichiers de tests en dépendent, et chacun s'était protégé à sa façon :
# trois posaient un `skipif` recopié à la main, le quatrième — la passe J —
# n'avait rien, et ses cinq tests tombaient en FileNotFoundError sur toute
# machine sans poppler. Trois gardes écrites à la main et un oubli : c'est le
# motif habituel (invariant n°5), et la réponse habituelle est de n'avoir
# qu'UN seul endroit où la règle est écrite.
#
# La règle n'est pas « ignorer si absent ». Elle dépend de l'endroit :
#
#   - sur un poste de développement, poppler n'a pas à être un prérequis
#     pour lancer la suite : le test est ignoré, en le DISANT ;
#   - sur un runner d'intégration continue, le workflow l'installe
#     explicitement. Son absence y est une panne d'environnement, pas une
#     configuration locale. Ignorer reviendrait à conclure au vert sans
#     avoir vérifié — précisément ce que la passe F reproche à un garde-fou
#     qui approuve faute de pouvoir travailler.
#
# Un test ignoré en silence sur la CI, c'est une couverture qui disparaît
# sans que personne ne l'apprenne. L'échec bruyant est le comportement utile.

def pdftotext_present() -> bool:
    import shutil as _shutil
    return _shutil.which("pdftotext") is not None


def exiger_pdftotext() -> None:
    """À appeler avant toute extraction du texte d'un PDF."""
    import os as _os

    import pytest as _pytest
    if pdftotext_present():
        return
    if _os.environ.get("CI"):
        _pytest.fail(
            "pdftotext (poppler) absent du runner ALORS QUE le workflow "
            "l'installe : l'étape « Dépendances système » de "
            ".github/workflows/controles.yml n'a pas produit son effet. "
            "Ignorer ce test ici masquerait la perte de couverture.")
    _pytest.skip(
        "pdftotext (poppler) absent : le texte des PDF produits ne peut pas "
        "être relu. Pour l'installer : apt install poppler-utils, "
        "dnf install poppler-utils, ou brew install poppler.")
