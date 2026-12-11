# Compta LMNP — Copyright © 2026 Sylvain FAURE et les contributeurs.
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Premier port libre entre 5000 et 5010 sur la boucle locale — utilisé par le
lanceur Windows.

Le lanceur Windows démarrait toujours sur le port 5000 : un autre programme
qui l'occupait faisait échouer le démarrage, après un « [OK] » déjà affiché
(constat H-45). Le lanceur Linux choisissait déjà un port libre ; un script
Python évite d'écrire cette boucle dans la syntaxe fragile de cmd.exe.

Imprime le port, ou rien (et sort en 1) si aucun n'est libre.
"""
import socket
import sys


def port_libre(premier: int = 5000, dernier: int = 5010) -> int | None:
    for port in range(premier, dernier + 1):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return None


if __name__ == "__main__":
    p = port_libre()
    if p is None:
        sys.exit(1)
    print(p)
