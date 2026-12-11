# Compta LMNP — Copyright © 2026 Sylvain FAURE et les contributeurs.
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Routes web des états de consultation (balance, grand livre), en lecture
seule. Branchées par `routes.enregistrer_tous`.
"""
from __future__ import annotations

from flask import render_template_string, request

import etats
import formats
from pages import PAGE_BALANCE, PAGE_GRAND_LIVRE


def enregistrer_routes(app, ctx) -> None:
    conn, annee_param, annees, base = (ctx.conn, ctx.annee_param, ctx.annees,
                                       ctx.base)

    @app.route("/etats")
    def etats_balance():
        c = conn()
        try:
            annee = annee_param(c)
            b = etats.balance(c, annee)
            liste = annees(c)
        finally:
            c.close()
        body = render_template_string(PAGE_BALANCE, B=b, eur=formats.eur)
        return base(body, active="etats", annee=annee, annees=liste)

    @app.route("/etats/grand-livre")
    def etats_grand_livre():
        c = conn()
        try:
            annee = annee_param(c)
            compte = (request.args.get("compte") or "").strip()
            gl = etats.grand_livre(c, annee, compte)
            liste = annees(c)
        finally:
            c.close()
        body = render_template_string(PAGE_GRAND_LIVRE, G=gl, eur=formats.eur)
        return base(body, active="etats", annee=annee, annees=liste)
