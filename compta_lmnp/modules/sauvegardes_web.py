# Compta LMNP — Copyright © 2026 Sylvain FAURE et les contributeurs.
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Téléchargement d'une sauvegarde, pour la ranger HORS de cet ordinateur.

Les sauvegardes vivaient sur le même disque que la base : une panne du
disque emportait les deux (constats C-14 / H-49). Rien ne permettait d'en
emporter une copie depuis l'interface.
"""
from __future__ import annotations

import os

from flask import redirect, send_file, url_for

import perennite


def enregistrer_routes(app, ctx) -> None:
    db_path = ctx.db_path

    @app.route("/sauvegardes/telecharger/<nom>")
    def sauvegarde_telecharger(nom):
        dossier = perennite.dossier_sauvegardes(db_path())
        chemin = os.path.join(dossier, os.path.basename(nom))
        if not (os.path.isfile(chemin) and chemin.endswith(".db")):
            return redirect(url_for("dossiers_page",
                                    err="Sauvegarde introuvable."))
        if perennite.empreinte_sauvegarde_conforme(chemin) is False:
            return redirect(url_for("dossiers_page", err=(
                f"{os.path.basename(chemin)} a été modifiée depuis sa "
                "création : elle n'est pas remise.")))
        return send_file(chemin, as_attachment=True,
                         download_name=os.path.basename(chemin),
                         mimetype="application/octet-stream")
