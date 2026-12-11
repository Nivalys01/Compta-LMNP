# Compta LMNP — Copyright © 2026 Sylvain FAURE et les contributeurs.
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Contrôle AVANT publication : rien de personnel ne doit partir dans un commit.

Pourquoi ce script existe
-------------------------
Une fuite dans un dépôt public est IRRÉVERSIBLE. Un fichier committé reste
dans l'historique après suppression, et un dépôt public est cloné, indexé et
archivé en quelques minutes. Le `.gitignore` protège — mais il se corrige, et
il s'est déjà trompé : sa version initiale portait une ligne `!reference/*.txt`
qui *dés-ignorait* explicitement la comptabilité réelle de l'auteur.

Ce script ne fait pas confiance au .gitignore : il regarde ce que git
publierait RÉELLEMENT, et cherche dedans les empreintes du dossier réel.

Le périmètre est le DÉPÔT ENTIER, pas le paquet. `git ls-files` était lancé
depuis ce dossier-ci, donc ne listait que l'arborescence du logiciel : un
fichier placé à la racine du dépôt — un rapport d'audit dans docs/, une note
de travail — échappait au contrôle alors qu'un dépôt public l'expose comme
le reste. Le cas s'est produit : un rapport déposé dans docs/ portait le nom
réel de l'exploitant sans qu'aucun contrôle ne le voie.

Usage :
    python verifier_depot.py          # avant chaque push
    python verifier_depot.py --json   # sortie exploitable par la CI
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))

# Chemins qui ne doivent JAMAIS être publiés.
#
# Les motifs s'ancrent sur un SEGMENT de chemin — « (^|/) » — et non sur le
# début de la chaîne : depuis que le contrôle porte sur le dépôt entier, les
# chemins sont relatifs à la RACINE du dépôt. Un « ^reference/ » ne verrait
# plus « compta_lmnp/reference/ » — le contrôle serait
# devenu muet en donnant l'apparence de fonctionner, c'est-à-dire pire
# qu'absent.
CHEMINS_INTERDITS = [
    re.compile(r"(^|/)reference/"),
    re.compile(r"(^|/)seed_exemple\.sql$"),
    re.compile(r"\.db$"), re.compile(r"\.sqlite3?$"),
    re.compile(r"(^|/)certs/"), re.compile(r"\.pem$"), re.compile(r"\.key$"),
    re.compile(r"(^|/)sauvegardes/"), re.compile(r"(^|/)archives/"),
    re.compile(r"(^|/)logs/"), re.compile(r"(^|/)imports_tmp/"),
    re.compile(r"(^|/)dossiers\.json$"),
    # FEC : seul celui de démonstration est autorisé
    re.compile(r"(^|/)(?!FEC_DEMO_)[^/]*FEC\d{8}\.txt$"),
]

# Formats dont le texte est compressé ou encodé : les lire ne prouve rien.
# Le .pdf y reste pour le REPLI seulement : il est lu par extraction (voir
# texte_du_pdf), et ne retombe dans cette liste que lorsque l'extraction
# n'a pas pu avoir lieu.
OPAQUES = (".pdf", ".zip", ".gz", ".tar", ".7z", ".rar", ".docx", ".xlsx",
           ".pptx", ".odt", ".ods", ".png", ".jpg", ".jpeg", ".webp", ".db",
           ".sqlite", ".sqlite3")

# Empreintes du dossier réel, cherchées DANS le contenu publié. Elles sont
# lues depuis le dossier privé quand il est là : le script n'a donc pas
# besoin de contenir lui-même les données qu'il protège.
def _empreintes() -> list[tuple[str, str]]:
    empreintes: list[tuple[str, str]] = []
    seed = os.path.join(HERE, "seed_exemple.sql")
    if os.path.exists(seed):
        src = open(seed, encoding="utf-8").read()
        m = re.search(r"INSERT INTO exploitant[^;]*?'([^']{4,})'", src, re.S)
        if m:
            empreintes.append(("nom de l'exploitant", m.group(1)))
        for siren in re.findall(r"'(\d{9})'", src):
            empreintes.append(("SIREN", siren))
        for adr in re.findall(r"'(\d+\s+[Rr]ue[^']{4,})'", src):
            empreintes.append(("adresse", adr))
    # Termes nominatifs à ne jamais publier (nom d'un tiers, fournisseurs) :
    # listés dans le dossier privé, jamais dans ce script — sans quoi le
    # contrôle publierait lui-même ce qu'il est chargé de traquer.
    termes = os.path.join(HERE, "reference", "termes_a_anonymiser.txt")
    if os.path.exists(termes):
        for ligne in open(termes, encoding="utf-8"):
            t = ligne.strip()
            if t and not t.startswith("#"):
                empreintes.append(("terme interdit de publication", t))
    ref = os.path.join(HERE, "reference")
    if os.path.isdir(ref):
        for f in os.listdir(ref):
            m = re.match(r"(\d{9})FEC", f)
            if m:
                empreintes.append(("SIREN (nom de fichier FEC)", m.group(1)))
    # dédoublonnage en conservant l'ordre
    vus, uniques = set(), []
    for quoi, valeur in empreintes:
        if valeur.lower() not in vus:
            vus.add(valeur.lower())
            uniques.append((quoi, valeur))
    return uniques


# ── Empreintes de CONTENU (constat H-22, classe G de l'audit holistique) ──
#
# Quatre empreintes (nom, SIREN, adresse, un terme) ne voyaient ni un
# montant ni une date : le jeu de démonstration restituait le dossier réel
# par une simple division, et douze montants réels figuraient en clair dans
# des tests publiés, sans que ce contrôle n'en dise rien. On cherche donc
# aussi les montants DISTINCTIFS du dossier réel : au moins 1 000 € et des
# centimes non nuls — un montant rond se rencontre partout, 12 345,67 € ne
# se rencontre que là.
MONTANT_DISTINCTIF_MIN = 1000.0


def _montants_reels() -> list[str]:
    """Montants distinctifs des FEC réels et du seed réel, au format
    « 1234,56 »."""
    montants: set[str] = set()
    ref = os.path.join(HERE, "reference")
    sources = []
    if os.path.isdir(ref):
        sources += [os.path.join(ref, f) for f in sorted(os.listdir(ref))
                    if f.lower().endswith(".txt") and "FEC" in f.upper()]
    seed = os.path.join(HERE, "seed_exemple.sql")
    if os.path.exists(seed):
        sources.append(seed)
    for chemin in sources:
        try:
            brut = open(chemin, "rb").read()
        except OSError:
            continue
        texte = _decoder(brut) or ""
        for m in re.finditer(r"(?<![\d.,])(\d{4,9})[.,](\d{2})(?![\d])", texte):
            entier, cents = m.group(1), m.group(2)
            if cents != "00" and float(f"{entier}.{cents}") >= MONTANT_DISTINCTIF_MIN:
                montants.add(f"{int(entier)},{cents}")
    return sorted(montants)


def _vue_montants(texte: str) -> str:
    """Le texte où chaque montant s'écrit « 1234,56 » : séparateurs de
    milliers retirés, point décimal ramené à la virgule."""
    t = re.sub(r"(?<=\d)[ \u00a0\u202f'](?=\d{3}(?:\D|$))", "", texte)
    return re.sub(r"(?<=\d)\.(?=\d{2}(?!\d))", ",", t)


def _decoder(brut: bytes) -> str | None:
    """Texte d'un fichier : UTF-16 (avec BOM ou à octets nuls alternés),
    UTF-8, puis cp1252. Un fichier UTF-16 était lu en cp1252 sans un mot,
    et aucune empreinte n'y était jamais trouvée (H-22)."""
    if brut.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return brut.decode("utf-16")
        except UnicodeDecodeError:
            return None
    if len(brut) >= 4 and brut.count(b"\x00") >= len(brut) // 3:
        for enc in ("utf-16-le", "utf-16-be"):
            try:
                return brut.decode(enc)
            except UnicodeDecodeError:
                continue
        return None
    if b"\x00" in brut:
        return None
    for enc in ("utf-8", "cp1252"):
        try:
            return brut.decode(enc)
        except UnicodeDecodeError:
            continue
    return None


# Fichiers que ce contrôle ne sait pas lire (images, archives…), REVUS À LA
# MAIN et épinglés par leur empreinte SHA-256. Un fichier non lu ne passe
# plus en simple avertissement, code 0 (H-22) : il bloque, sauf s'il figure
# ici avec SON contenu exact — modifié, il bloque de nouveau.
OPAQUES_VERIFIES = os.path.join(HERE, "opaques_verifies.txt")


def _opaques_verifies() -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        lignes = open(OPAQUES_VERIFIES, encoding="utf-8").read().splitlines()
    except OSError:
        return out
    for ligne in lignes:
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#"):
            continue
        empreinte, _, chemin = ligne.partition("  ")
        out[chemin.strip()] = empreinte.strip()
    return out


def _sha256(brut: bytes) -> str:
    return hashlib.sha256(brut).hexdigest()


def normaliser(texte: str) -> str:
    """Forme de comparaison : minuscules, accents repliés, espaces réduits.

    La recherche se faisait par sous-chaîne EXACTE (`valeur in contenu`).
    « Martin Camille », « MARTIN  CAMILLE » (deux espaces) et un nom coupé
    par un retour à la ligne passaient donc au travers — alors qu'un nom
    recopié dans une documentation ou un commentaire ne reprend presque
    jamais la casse exacte du seed. Le dédoublonnage juste au-dessus
    comparait pourtant déjà en minuscules : l'intention était là, la
    comparaison qui compte ne l'appliquait pas (constat F-09).
    """
    # Entités HTML dépliées : « MARTIN&#32;Camille » passait (H-22).
    texte = unicodedata.normalize("NFD", html.unescape(texte or "").lower())
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    return " ".join(texte.split())


# Quantité de texte extrait en deçà de laquelle un PDF n'est PAS réputé
# inspecté. Un PDF scanné, ou fait d'images, rend zéro caractère ou trois
# parasites : l'extraction « réussit » sans rien montrer. Conclure au vert
# là-dessus reviendrait à dire « rien à voir » pour « rien vu » — l'erreur
# même que l'avertissement des formats opaques était censé empêcher.
TEXTE_PDF_MINIMUM = 40


def texte_du_pdf(chemin: str) -> tuple[str | None, str]:
    """(texte, réserve) — la réserve est vide quand la lecture fait foi.

    `texte` vaut None lorsque l'extraction n'a pas pu avoir lieu du tout :
    le motif dit alors pourquoi. Lorsqu'elle a eu lieu mais n'a presque rien
    rendu, le texte est renvoyé QUAND MÊME, avec une réserve : une empreinte
    trouvée dans ces quelques caractères reste une fuite, et un nom seul
    tient en moins de vingt signes. La réserve ne sert qu'à défaut — voir
    verifier().

    Le PDF était rangé parmi les formats opaques, au même titre qu'une
    archive ou une image. Il ne l'est pas : son texte s'extrait, et les
    preuves versionnées dans docs/ sont justement des PDF de texte. La
    solution de facilité — exempter docs/preuves_* par son chemin —
    rouvrait exactement le trou décrit dans verifier() : un PDF réel
    déposé là serait passé sans être vu, et c'est le dossier où l'on
    dépose des sorties fraîchement produites.

    L'extraction passe par pdftotext (poppler), dont la suite de tests
    dépend déjà. Absent, en échec ou muet, le PDF redevient un
    AVERTISSEMENT : le contrôle ne dit « inspecté » que lorsqu'il a
    effectivement lu quelque chose.
    """
    try:
        r = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8",
                            chemin, "-"], capture_output=True, timeout=60)
    except FileNotFoundError:
        return None, ("PDF non inspecté — pdftotext (poppler) absent de "
                      "cette machine : vérifiez à la main qu'il ne porte "
                      "aucune donnée personnelle")
    except (subprocess.TimeoutExpired, OSError):
        return None, ("PDF non inspecté — extraction interrompue : "
                      "vérifiez à la main qu'il ne porte aucune donnée "
                      "personnelle")
    if r.returncode != 0:
        return None, ("PDF non inspecté — extraction en échec (fichier "
                      "chiffré ou abîmé ?) : vérifiez à la main qu'il ne "
                      "porte aucune donnée personnelle")
    texte = (r.stdout or b"").decode("utf-8", "replace")
    if len("".join(texte.split())) < TEXTE_PDF_MINIMUM:
        return texte, ("PDF sans texte extractible (image ou document "
                       "scanné) — vérifiez à la main qu'il ne porte aucune "
                       "donnée personnelle")
    return texte, ""


def empreintes() -> list[tuple[str, str]]:
    """Empreintes du dossier réel. Publique : la construction du paquet s'en
    sert aussi, pour ne pas dupliquer la définition de ce qui est sensible."""
    return _empreintes()


def racine_depot() -> str:
    """Racine du dépôt git, ou ce dossier si le dépôt n'existe pas.

    `git ls-files` ne liste que le sous-arbre du répertoire courant : lancé
    depuis le paquet, il rendait 87 fichiers là où le dépôt en suit 90, et
    docs/ n'était pas du nombre.
    """
    try:
        r = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=HERE,
                           capture_output=True, text=True, check=True)
        return r.stdout.strip() or HERE
    except (subprocess.CalledProcessError, FileNotFoundError):
        return HERE


def _fichiers_publies(racine: str | None = None) -> list[str]:
    """Ce que git publierait : suivis + non suivis non ignorés.

    Chemins relatifs à la racine du dépôt, pas à ce dossier.
    """
    racine = racine or racine_depot()
    try:
        # `-z` : sans lui, git CITE tout nom non ASCII — « relevé.txt »
        # devient "relev\303\251.txt", guillemets compris —, os.path.isfile
        # était faux, et le fichier était sauté en silence. Les noms d'un
        # utilisateur francophone sont justement ceux-là (constat H-10).
        suivis = subprocess.run(
            ["git", "ls-files", "-z"], cwd=racine, capture_output=True,
            check=True).stdout.decode("utf-8", "surrogateescape").split("\0")
        autres = subprocess.run(
            ["git", "ls-files", "-z", "--others", "--exclude-standard"],
            cwd=racine, capture_output=True, check=True
        ).stdout.decode("utf-8", "surrogateescape").split("\0")
    except (subprocess.CalledProcessError, FileNotFoundError):
        return []
    return sorted({f for f in suivis + autres if f})


def verifier(racine: str | None = None) -> dict:
    """`racine` n'est là que pour les tests : en usage réel, le contrôle
    trouve la racine du dépôt tout seul."""
    racine = racine or racine_depot()
    fichiers = _fichiers_publies(racine)
    alertes: list[dict] = []

    for f in fichiers:
        for motif in CHEMINS_INTERDITS:
            if motif.search(f):
                alertes.append({"gravite": "BLOQUANT", "fichier": f,
                                "motif": "chemin interdit de publication"})
                break

    # ── F-02 : ne rien pouvoir lister n'est pas « rien à signaler » ─────
    #    git absent du PATH, dépôt non initialisé, commande en échec :
    #    _fichiers_publies() rend [] et le contrôle concluait au vert.
    if not fichiers:
        alertes.append({"gravite": "BLOQUANT", "fichier": "(dépôt)",
                        "motif": "aucun fichier listé — dépôt git absent ou "
                                 "commande git en échec : le contrôle n'a rien "
                                 "pu examiner"})

    # ── F-01 : sans empreintes, le contrôle ne peut PAS conclure ────────
    #    Le dossier privé déplacé, un clone, un runner de CI : la liste est
    #    vide et le verdict restait « aucune donnée personnelle ». Un
    #    garde-fou qui approuve quand il ne peut pas travailler est pire
    #    que pas de garde-fou, parce qu'on lui fait confiance.
    liste = _empreintes()
    if not liste:
        alertes.append({"gravite": "BLOQUANT", "fichier": "(empreintes)",
                        "motif": "aucune empreinte chargée — dossier privé "
                                 "absent : le contrôle de CONTENU n'a pas eu "
                                 "lieu, seuls les chemins ont été vus"})

    recherche = _Recherche(liste, _montants_reels())
    revus = _opaques_verifies()
    for f in fichiers:
        chemin = os.path.join(racine, f)
        if not os.path.isfile(chemin):
            # Listé par git mais introuvable : supprimé de l'arbre de travail
            # sans que la suppression soit indexée, ou nom mal relu. Il était
            # sauté en silence (H-10) : ce qui n'est pas examiné bloque.
            if os.path.lexists(chemin) and os.path.islink(chemin):
                continue                       # lien symbolique : sa cible est listée
            alertes.append({"gravite": "BLOQUANT", "fichier": f,
                            "motif": "listé par git mais introuvable sur le "
                                     "disque — non examiné"})
            continue
        try:
            taille = os.path.getsize(chemin)
            brut = (open(chemin, "rb").read()
                    if taille <= TAILLE_MAX else None)
        except OSError as exc:
            alertes.append({"gravite": "BLOQUANT", "fichier": f,
                            "motif": f"illisible ({exc.__class__.__name__}) "
                                     "— non examiné"})
            continue
        alertes += _examiner(f, brut, taille, recherche, revus)

    return {"fichiers_publies": len(fichiers), "empreintes_cherchees":
            len(liste), "montants_cherches": len(recherche.montants),
            "alertes": alertes, "racine": racine}


TAILLE_MAX = 5_000_000


def _auteurs_publics() -> set[str]:
    """Noms déclarés publiquement dans la mention de copyright de ce fichier
    même (« Copyright © 2026 <Nom> et les contributeurs »)."""
    try:
        tete = open(__file__, encoding="utf-8").read(400)
    except OSError:
        return set()
    m = re.search(r"Copyright\s*©\s*[\d\-–, ]+\s+(.+?)\s+et les "
                  r"contributeurs", tete)
    return {normaliser(m.group(1))} if m else set()


class _Recherche:
    """Les empreintes, prêtes à être cherchées dans un texte."""

    def __init__(self, liste: list[tuple[str, str]], montants: list[str]):
        self.textes: list[tuple[str, str]] = []
        self.motifs: list[tuple[str, re.Pattern]] = []
        for quoi, valeur in liste:
            v = normaliser(valeur)
            if not v:
                continue
            self.textes.append((quoi, v))
            mots = v.split()
            inverse = " ".join(reversed(mots))
            # « Camille Martin » pour « MARTIN Camille » — sauf si cette
            # forme est l'identité PUBLIQUE de l'auteur, que la licence AGPL
            # impose de nommer dans chaque en-tête : la publier est un choix,
            # pas une fuite.
            if len(mots) >= 2 and inverse not in _auteurs_publics():
                self.textes.append((quoi + " (ordre inversé)", inverse))
            chiffres = re.sub(r"\D", "", valeur)
            if len(chiffres) == 9 and "SIREN" in quoi:
                # SIREN espacé ou ponctué : « 123 456 789 », « 123.456.789 ».
                self.motifs.append((quoi + " (séparé)", re.compile(
                    r"(?<!\d)" + r"[\s.\-]?".join(chiffres) + r"(?!\d)")))
        self.montants = montants

    def trouver(self, texte: str) -> list[str]:
        normalise = normaliser(texte)
        vus = []
        for quoi, v in self.textes:
            if v in normalise:
                vus.append(quoi)
        vus += [quoi for quoi, m in self.motifs if m.search(texte)]
        if self.montants:
            vue = _vue_montants(texte)
            n = sum(1 for m in self.montants
                    if re.search(r"(?<![\d,])" + re.escape(m) + r"(?!\d)", vue))
            if n:
                vus.append(f"{n} montant(s) du dossier réel")
        return vus


def _examiner(f: str, brut: bytes | None, taille: int, recherche: _Recherche,
              revus: dict[str, str]) -> list[dict]:
    """Alertes pour UN fichier publié. Tout fichier qui n'a pas pu être lu
    BLOQUE, sauf s'il a été revu à la main et épinglé par son contenu
    (OPAQUES_VERIFIES) : un format illisible, un fichier trop gros ou non
    décodable passaient en avertissement avec un code 0 (H-22)."""
    def non_lu(motif: str) -> list[dict]:
        if brut is not None and revus.get(f) == _sha256(brut):
            return []
        return [{"gravite": "BLOQUANT", "fichier": f,
                 "motif": motif + " — revoyez-le à la main, puis épinglez-le "
                          "par : python verifier_depot.py --approuver " + f}]

    if brut is None:
        return non_lu(f"non examiné ({taille // 1_000_000} Mo)")
    reserve = ""
    if f.lower().endswith(".pdf"):
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as t:
            t.write(brut)
        try:
            contenu, reserve = texte_du_pdf(t.name)
        finally:
            os.unlink(t.name)
        if contenu is None:
            return non_lu(reserve)
    elif f.lower().endswith(OPAQUES):
        return non_lu("format dont le contenu n'est pas inspectable")
    else:
        contenu = _decoder(brut)
        if contenu is None:
            return non_lu("binaire non décodable — contenu non examiné")
    # Le nom du fichier est un contenu publié comme un autre.
    trouves = recherche.trouver(contenu + "\n" + f)
    alertes = [{"gravite": "BLOQUANT", "fichier": f,
                "motif": f"contient une donnée réelle ({quoi})"}
               for quoi in trouves]
    # La réserve d'un PDF presque muet ne se prononce qu'ici : ce qui a été
    # lu passe d'abord au tamis des empreintes.
    if reserve and not alertes:
        alertes += non_lu(reserve)
    return alertes


def verifier_plage(plage: str, racine: str | None = None) -> list[dict]:
    """Inspecte ce qui PART réellement : chaque commit de `plage` (syntaxe
    git, « base..tête » ou « tête --not --remotes »), son message, et chaque
    fichier qu'il ajoute ou modifie. L'arbre de travail ne dit rien d'un
    fichier commité puis retiré, ni d'un nom glissé dans un message de
    commit (H-22)."""
    racine = racine or racine_depot()
    recherche = _Recherche(_empreintes(), _montants_reels())
    revus = _opaques_verifies()
    alertes: list[dict] = []
    try:
        commits = subprocess.run(
            ["git", "rev-list", *plage.split()], cwd=racine,
            capture_output=True, text=True, check=True).stdout.split()
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        return [{"gravite": "BLOQUANT", "fichier": f"(plage {plage})",
                 "motif": f"commits illisibles ({exc}) — non examinés"}]
    for c in commits:
        message = subprocess.run(["git", "log", "-1", "--format=%B", c],
                                 cwd=racine, capture_output=True,
                                 text=True).stdout
        for quoi in recherche.trouver(message):
            alertes.append({"gravite": "BLOQUANT", "fichier": f"commit {c[:10]}",
                            "motif": f"message de commit : donnée réelle "
                                     f"({quoi})"})
        noms = subprocess.run(
            ["git", "diff-tree", "--root", "--no-commit-id", "-r", "-z",
             "--name-only", "--diff-filter=AMRC", c], cwd=racine,
            capture_output=True).stdout.decode("utf-8", "surrogateescape")
        for f in filter(None, noms.split("\0")):
            for motif in CHEMINS_INTERDITS:
                if motif.search(f):
                    alertes.append({"gravite": "BLOQUANT",
                                    "fichier": f"{c[:10]}:{f}",
                                    "motif": "chemin interdit de publication"})
                    break
            r = subprocess.run(["git", "cat-file", "-p", f"{c}:{f}"],
                               cwd=racine, capture_output=True)
            if r.returncode != 0:
                alertes.append({"gravite": "BLOQUANT",
                                "fichier": f"{c[:10]}:{f}",
                                "motif": "contenu illisible — non examiné"})
                continue
            brut = r.stdout if len(r.stdout) <= TAILLE_MAX else None
            for a in _examiner(f, brut, len(r.stdout), recherche, revus):
                a["fichier"] = f"{c[:10]}:{a['fichier']}"
                alertes.append(a)
    return alertes


def approuver(chemin_relatif: str, racine: str | None = None) -> str:
    """Épingle un fichier revu à la main (son contenu ACTUEL)."""
    racine = racine or racine_depot()
    brut = open(os.path.join(racine, chemin_relatif), "rb").read()
    revus = _opaques_verifies()
    revus[chemin_relatif] = _sha256(brut)
    with open(OPAQUES_VERIFIES, "w", encoding="utf-8") as f:
        f.write("# Fichiers revus À LA MAIN que verifier_depot.py ne sait pas "
                "lire.\n# Empreinte SHA-256, deux espaces, chemin depuis la "
                "racine du dépôt.\n# Un contenu modifié bloque de nouveau.\n")
        for c, h in sorted(revus.items()):
            f.write(f"{h}  {c}\n")
    return revus[chemin_relatif]


def main() -> int:
    if "--approuver" in sys.argv:
        for chemin in sys.argv[sys.argv.index("--approuver") + 1:]:
            print(f"épinglé : {chemin} ({approuver(chemin)[:16]}…)")
        return 0
    r = verifier()
    # --plage <plage git> (répétable) : les commits qui partent.
    args = sys.argv[1:]
    for k, a in enumerate(args):
        if a == "--plage" and k + 1 < len(args):
            r["alertes"] += verifier_plage(args[k + 1])
    if "--json" in sys.argv:
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return 1 if r["alertes"] else 0

    print(f"Fichiers qui seraient publiés : {r['fichiers_publies']}")
    print(f"Empreintes du dossier réel recherchées : "
          f"{r['empreintes_cherchees']} (et {r['montants_cherches']} "
          "montants distinctifs)")
    bloquants = [a for a in r["alertes"] if a["gravite"] == "BLOQUANT"]
    autres = [a for a in r["alertes"] if a["gravite"] != "BLOQUANT"]
    if bloquants:
        print(f"\n✗ {len(bloquants)} PROBLÈME(S) — NE PAS PUBLIER :")
        for a in bloquants:
            print(f"    {a['fichier']} — {a['motif']}")
        for a in autres:
            print(f"    [{a['gravite']}] {a['fichier']} — {a['motif']}")
        print("\n  Corrigez le .gitignore, retirez le fichier de l'index "
              "(git rm --cached), rétablissez le dossier privé si c'est lui "
              "qui manque, et relancez ce contrôle.")
        return 1
    for a in autres:
        print(f"    [{a['gravite']}] {a['fichier']} — {a['motif']}")
    print(f"\n✓ {r['fichiers_publies']} fichier(s) examiné(s) avec "
          f"{r['empreintes_cherchees']} empreinte(s) : aucune donnée "
          "personnelle dans ce qui serait publié.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
