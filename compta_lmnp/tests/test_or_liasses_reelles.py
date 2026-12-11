# Compta LMNP — Copyright © 2026 Sylvain FAURE et les contributeurs.
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Calage sur le dossier RÉEL de l'auteur — tests PRIVÉS.

Leurs valeurs attendues sont celles des liasses réellement déposées :
composants, dates de mise en service, résultats, reports. Publiées ici, elles
restituaient le patrimoine de l'auteur à quiconque clonait le dépôt (constat
H-01 de l'audit holistique). Le corps du test vit donc dans le dossier privé,
`reference/tests_calage/calage_or_liasses_reelles.py`, et n'est exécuté que là où ce dossier
existe. Sur un clone public, le module est sauté (tests/conftest.py,
CALAGE_SUR_DOSSIER_REEL) ; la garantie « au centime » y est portée par le
jeu en or SYNTHÉTIQUE, tests/test_or_synthetique.py.
"""
import os

_PRIVE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      "reference", "tests_calage",
                      os.path.basename(__file__).replace("test_", "calage_", 1))

if os.path.exists(_PRIVE):
    with open(_PRIVE, encoding="utf-8") as _f:
        exec(compile(_f.read(), _PRIVE, "exec"), globals())  # noqa: S102
