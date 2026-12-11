# Compta LMNP — Copyright © 2026 Sylvain FAURE et les contributeurs.
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Jeu en or SYNTHÉTIQUE — la garantie « au centime » vérifiable par un tiers.

Le test en or historique rejoue les liasses réelles de l'auteur : il est
privé, donc sauté sur tout clone public, et la promesse centrale du logiciel
n'y était vérifiable par personne d'autre (constats C-07 / H-21).

Ici, un dossier FICTIF de trois exercices est tenu par le logiciel, et ses
valeurs attendues sont calculées par un ORACLE écrit ci-dessous SANS
IMPORTER UNE LIGNE DU LOGICIEL : seules les règles sont reprises — prorata
en jours réels base 365, annuité arrondie au centime puis proratisée,
plafond 39 C hors charges de structure (honoraires, CFE), report sans
limite, déficit sur dix ans imputé par ancienneté.

Le scénario exerce les trois mécanismes à mémoire : une année ordinaire, une
année où de gros travaux d'entretien font jouer le 39 C ET naître un
déficit, une année où le stock 39 C est utilisé et le déficit imputé.

Lancer :  pytest -q tests/test_or_synthetique.py
"""
from decimal import ROUND_HALF_UP, Decimal
import datetime

import conftest  # noqa: F401  (chemins d'import)

import pytest

# ── L'ORACLE : aucune importation du logiciel ───────────────────────────────

CENT = Decimal("0.01")


def _q(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def dotation_oracle(vb: float, duree: int, dms: str, annee: int) -> Decimal:
    valeur = Decimal(str(vb))
    annuite = _q(valeur / duree)
    d = datetime.date.fromisoformat(dms)
    if annee < d.year:
        return Decimal(0)
    if annee == d.year:
        jours = (datetime.date(annee, 12, 31) - d).days + 1
        return _q(annuite * min(Decimal(jours) / 365, Decimal(1)))
    return annuite                          # le scénario n'atteint pas la fin


COMPOSANTS = [  # libellé, valeur, durée, mise en service, compte, amort.
    ("Terrain", 20000.0, None, "2023-04-01", "211550", None),
    ("Bâti", 80000.0, 40, "2023-04-01", "213150", "281315"),
    ("Mobilier", 6000.0, 5, "2023-04-01", "218400", "281840"),
]
LOYER = {2023: (range(4, 13), 700.0), 2024: (range(1, 13), 700.0),
         2025: (range(1, 13), 720.0)}
# (type, montant, mois, afférente au bien ?)
CHARGES = {
    2023: [("taxe_fonciere", 900.0, 10, True), ("assurance", 150.0, 4, True),
           ("charge_copro", 200.0, 4, True), ("charge_copro", 200.0, 7, True),
           ("charge_copro", 200.0, 10, True), ("honoraires", 300.0, 12, False)],
    2024: [("taxe_fonciere", 900.0, 10, True), ("assurance", 150.0, 2, True),
           ("maintenance", 5000.0, 6, True)]
          + [("charge_copro", 200.0, m, True) for m in (1, 4, 7, 10)]
          + [("honoraires", 300.0, 3, False)],
    2025: [("taxe_fonciere", 900.0, 10, True), ("assurance", 150.0, 2, True)]
          + [("charge_copro", 200.0, m, True) for m in (1, 4, 7, 10)]
          + [("honoraires", 300.0, 3, False)],
}


def oracle() -> dict:
    """Les valeurs attendues, exercice par exercice."""
    out, stock39, deficits = {}, Decimal(0), []    # deficits : [origine, solde]
    for annee in (2023, 2024, 2025):
        mois, loyer = LOYER[annee]
        produits = Decimal(str(loyer)) * len(list(mois))
        charges = sum(Decimal(str(c[1])) for c in CHARGES[annee])
        afferentes = sum(Decimal(str(c[1])) for c in CHARGES[annee] if c[3])
        dotation = sum(dotation_oracle(vb, du, dms, annee)
                       for _l, vb, du, dms, _c, _a in COMPOSANTS if du)
        plafond = produits - afferentes
        deductible = max(Decimal(0), min(dotation, plafond))
        report = dotation - deductible
        utilisation = (Decimal(0) if report > 0
                       else max(Decimal(0), min(stock39, plafond - dotation)))
        stock39 = stock39 + report - utilisation
        resultat_comptable = produits - charges - dotation
        resultat_fiscal = resultat_comptable + report - utilisation
        impute = Decimal(0)
        if resultat_fiscal < 0:
            deficits.append([annee, -resultat_fiscal])
        else:
            reste = resultat_fiscal
            for d in deficits:                       # par ancienneté
                pris = min(d[1], reste)
                d[1] -= pris
                reste -= pris
                impute += pris
        out[annee] = {
            "dotation": dotation, "plafond": plafond, "report": report,
            "utilisation": utilisation, "stock_39c": stock39,
            "resultat_comptable": resultat_comptable,
            "resultat_fiscal": resultat_fiscal,
            "revenu_imposable": max(Decimal(0), resultat_fiscal - impute),
            "deficits": {o: s for o, s in deficits if s > 0},
        }
    return out


def test_l_oracle_lui_meme():
    """Repères calculés à la main, pour que l'oracle ne puisse pas se
    tromper en silence : 2023 = 275 jours sur 365."""
    o = oracle()
    assert o[2023]["dotation"] == Decimal("2410.96")     # 1506,85 + 904,11
    assert o[2024]["report"] == Decimal("1650.00")
    assert o[2024]["resultat_fiscal"] == Decimal("-300.00")
    assert o[2025]["utilisation"] == Decimal("1650.00")
    assert o[2025]["revenu_imposable"] == Decimal("1340.00")
    assert o[2025]["deficits"] == {}


# ── Le logiciel, tenu comme un utilisateur le tiendrait ─────────────────────

@pytest.fixture(scope="module")
def dossier(tmp_path_factory):
    import fiscal
    import init_db
    import liasse
    import operations
    import reprise
    db = str(tmp_path_factory.mktemp("or_synthetique") / "compta.db")
    conn = init_db.init(db, "blanc", annee_cible=2023)
    conn.execute("INSERT INTO exploitant (nom, siren, adresse) VALUES "
                 "('JEU EN OR FICTIF', '000000000', '1 rue Fictive')")
    conn.execute("INSERT INTO bien (exploitant_id, libelle, date_acquisition, "
                 "prix_total, quote_part_terrain) VALUES "
                 "(1, 'Logement fictif', '2023-03-20', 106000, 0.1887)")
    for lib, vb, du, dms, immo, amort in COMPOSANTS:
        conn.execute(
            "INSERT INTO composant (bien_id, libelle, valeur_brute, "
            "duree_annees, date_mise_service, compte_immo, compte_amort, "
            "amortissable) VALUES (1,?,?,?,?,?,?,?)",
            (lib, vb, du, dms, immo, amort, 1 if du else 0))
        operations.saisir_acquisition(conn, compte_immo=immo, montant=vb,
                                      date_operation=dms, libelle=lib,
                                      exercice=2023)
    conn.commit()
    resultats, liasses = {}, {}
    for annee in (2023, 2024, 2025):
        if annee > 2023:
            reprise.ouvrir_exercice(conn, annee)
        mois, loyer = LOYER[annee]
        for m in mois:
            operations.saisir(conn, type="loyer", montant=loyer,
                              date_operation=f"{annee}-{m:02d}-05",
                              periode=f"{annee}-{m:02d}", bien_id=1,
                              exercice=annee)
        for type_, montant, m, _aff in CHARGES[annee]:
            operations.saisir(conn, type=type_, montant=montant,
                              date_operation=f"{annee}-{m:02d}-15",
                              periode=f"{annee}-{m:02d}", bien_id=1,
                              exercice=annee)
        resultats[annee] = fiscal.cloturer(conn, annee)
        liasses[annee] = liasse.generer(conn, annee)
    deficits = dict(conn.execute(
        "SELECT annee_origine, ROUND(solde, 2) FROM deficit_lmnp "
        "WHERE solde > 0.005"))
    yield resultats, liasses, deficits
    conn.close()


@pytest.mark.parametrize("annee", [2023, 2024, 2025])
def test_exercice_au_centime(dossier, annee):
    resultats, liasses, _def = dossier
    attendu = oracle()[annee]
    r = resultats[annee]
    s = r["suivi_39c"]

    def eq(produit, oracle_val, quoi):
        assert Decimal(str(round(produit, 2))) == oracle_val, \
            f"{annee} {quoi} : produit {produit} attendu {oracle_val}"

    eq(r["agregats"]["dotation"], attendu["dotation"], "dotation")
    eq(s["plafond_deductible"], attendu["plafond"], "plafond 39 C")
    eq(s["report_annee"], attendu["report"], "report 39 C")
    eq(s["utilisation_annee"], attendu["utilisation"], "utilisation 39 C")
    eq(s["stock_cloture"], attendu["stock_39c"], "stock 39 C")
    eq(r["agregats"]["resultat_comptable"], attendu["resultat_comptable"],
       "résultat comptable")
    eq(r["resultat_fiscal"], attendu["resultat_fiscal"], "résultat fiscal")
    L = liasses[annee]
    assert L["conforme"], [a for a in L["anomalies"]
                           if a["niveau"] == "BLOQUANT"]
    eq(L["page_garde"]["revenu_imposable"], attendu["revenu_imposable"],
       "revenu imposable")


def test_bilan_final_et_reports(dossier):
    _r, liasses, deficits = dossier
    a = liasses[2025]["f2033a"]
    attendu = oracle()
    cumul = sum(attendu[x]["dotation"] for x in (2023, 2024, 2025))
    assert Decimal(str(a["immo_corporelles_brut_028"])) == Decimal("106000.00")
    assert Decimal(str(round(a["amortissements_030"], 2))) == cumul
    assert {k: Decimal(str(v)) for k, v in deficits.items()} == \
        attendu[2025]["deficits"]
