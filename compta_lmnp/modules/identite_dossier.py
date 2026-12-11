# Compta LMNP — Copyright © 2026 Sylvain FAURE et les contributeurs.
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Identité du dossier portée par chaque formulaire (constat H-08 de l'audit
holistique).

Le dossier actif est un cookie, PARTAGÉ par tous les onglets. L'onglet A
affichait le formulaire du dossier principal ; l'onglet B ouvrait un second
dossier ; la saisie de l'onglet A partait dans le second, avec un message de
succès — deux comptabilités fausses. Chaque formulaire POST porte donc
désormais le dossier qu'il affichait, et une écriture destinée à un autre
dossier que le dossier actif est refusée.

Les routes qui CHANGENT de dossier en sont exemptées : leur objet même est de
quitter le dossier affiché.
"""
from __future__ import annotations

import re

from flask import request
from markupsafe import escape

CHAMP = "_dossier"
ROUTES_DE_BASCULE = frozenset({
    "/dossiers/ouvrir", "/dossiers/creer", "/dossiers/retour-principal",
    "/bac-a-sable/activer", "/bac-a-sable/quitter"})
_FORM_POST = re.compile(
    r"(<form\b[^>]*\bmethod\s*=\s*[\"']?post[\"']?[^>]*>)", re.IGNORECASE)


def enregistrer(app, identite) -> None:
    """`identite()` rend le dossier actif de la requête courante."""

    def garde():
        if request.method != "POST" or request.path in ROUTES_DE_BASCULE:
            return None
        attendu = request.form.get(CHAMP)
        if attendu is None or attendu == identite():
            return None
        app.logger.warning("Écriture refusée — formulaire du dossier %r reçu "
                           "alors que le dossier actif est %r (%s)",
                           attendu, identite(), request.path)
        return (
            "Action refusée : ce formulaire appartient à un autre dossier.\n\n"
            f"Formulaire affiché pour le dossier : {attendu}\n"
            f"Dossier ouvert entre-temps (autre onglet ?) : {identite()}\n\n"
            "Rien n'a été enregistré. Rechargez la page pour travailler dans "
            "le dossier actuellement ouvert, ou rouvrez le dossier voulu "
            "depuis la page Dossiers.", 409,
            {"Content-Type": "text/plain; charset=utf-8"})

    def marquer(resp):
        if (resp.direct_passthrough or resp.mimetype != "text/html"
                or resp.status_code != 200):
            return resp
        html = resp.get_data(as_text=True)
        if "<form" not in html.lower():
            return resp
        try:
            valeur = identite()
        except Exception:                               # noqa: BLE001
            return resp
        champ = f'<input type="hidden" name="{CHAMP}" value="{escape(valeur)}">'
        resp.set_data(_FORM_POST.sub(lambda m: m.group(1) + champ, html))
        return resp

    app.before_request(garde)
    app.after_request(marquer)
