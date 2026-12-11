# Compta LMNP — Copyright © 2026 Sylvain FAURE et les contributeurs.
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Droits du locataire : rectification et effacement (constat H-37). Les
règles vivent dans `quittances` ; ici, on lit le formulaire et on redirige.
"""
from __future__ import annotations

from flask import redirect, request, url_for

import quittances


def enregistrer_routes(app, ctx) -> None:
    conn = ctx.conn

    @app.route("/quittances/locataire/<int:locataire_id>/rectifier",
               methods=["POST"])
    def locataire_rectifier(locataire_id):
        c = conn()
        try:
            quittances.rectifier_locataire(c, locataire_id,
                                           nom=request.form.get("nom", ""))
            return redirect(url_for("quittances_page", ok="Nom rectifié. Les "
                                    "justificatifs déjà remis gardent le nom "
                                    "de leur émission."))
        except ValueError as exc:
            return redirect(url_for("quittances_page", err=str(exc)))
        finally:
            c.close()

    @app.route("/quittances/locataire/<int:locataire_id>/effacer",
               methods=["POST"])
    def locataire_effacer(locataire_id):
        c = conn()
        try:
            pseudo = quittances.effacer_locataire(c, locataire_id)
            return redirect(url_for("quittances_page", ok=(
                f"Données effacées : le locataire apparaît désormais sous "
                f"« {pseudo} ».")))
        except ValueError as exc:
            return redirect(url_for("quittances_page", err=str(exc)))
        finally:
            c.close()
