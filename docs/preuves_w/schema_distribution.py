# ruff: noqa: I001, B023
# Probes : erreurs capturées pour le rapport, callbacks exécutés immédiatement.
import commun  # noqa: F401 — amorce le chemin des modules audités
import hashlib
import importlib.util
import io
import os
import re
import subprocess
import tarfile
import zipfile
from types import SimpleNamespace
from unittest.mock import patch

import construire_distribution as build
import integrite
import migrations
import verifier_depot
from commun import PKG, ROOT, TMP, base, json, out, sqlite3, sys

# Le paquet peut venir d'un instantané Git ; les empreintes restent sur le
# poste privé, sans copie ni affichage de leurs valeurs.
verifier_depot.HERE = str(ROOT / "compta_lmnp")

# B5 : une base issue du vrai schéma 8, pas un numéro simplement abaissé.
old = TMP / "v854"
old.mkdir()
with tarfile.open(
    fileobj=io.BytesIO(
        subprocess.check_output(["git", "archive", "v8.54.0", "compta_lmnp"], cwd=ROOT)
    )
) as archive:
    archive.extractall(
        old,
        members=[
            m
            for m in archive.getmembers()
            if "/reference/" not in m.name and not m.name.endswith("/seed_exemple.sql")
        ],
        filter="data",
    )
db = TMP / "historique.db"
code = "import sys;sys.path[:0]=[sys.argv[1]+'/modules',sys.argv[1]];import init_db;c=init_db.init(sys.argv[2],'blanc',annee_cible=2026);c.close()"
subprocess.run(
    [sys.executable, "-c", code, str(old / "compta_lmnp"), str(db)], check=True
)
migrations.migrer(str(db))
oldc = sqlite3.connect(db)
newc, p = base()
newc.execute("DROP TABLE temoin")
newc.commit()


def canon(sql):
    return (
        re.sub(r"\s+", "", re.sub(r"--[^\n]*", "", sql or "").lower())
        .replace("ifnotexists", "")
        .replace('"', "")
    )


def schema(c):
    out = {}
    for name, sql in c.execute(
        "SELECT name,sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    ).fetchall():
        indexes = []
        for row in c.execute(f'PRAGMA index_list("{name}")'):
            index = row[1]
            ddl = c.execute(
                "SELECT sql FROM sqlite_master WHERE name=?", (index,)
            ).fetchone()[0]
            indexes.append(
                (
                    index,
                    row[2:],
                    list(c.execute(f'PRAGMA index_info("{index}")')),
                    canon(ddl),
                )
            )
        out[name] = {
            "colonnes": list(c.execute(f'PRAGMA table_info("{name}")')),
            "index": sorted(indexes),
            "ddl": canon(sql),
            "fk": list(c.execute(f'PRAGMA foreign_key_list("{name}")')),
        }
    return out


s1, s2 = schema(oldc), schema(newc)
diff = {
    t: {
        k: {"migree": s1.get(t, {}).get(k), "neuve": s2.get(t, {}).get(k)}
        for k in ("colonnes", "index", "ddl", "fk")
        if s1.get(t, {}).get(k) != s2.get(t, {}).get(k)
    }
    for t in set(s1) | set(s2)
    if s1.get(t) != s2.get(t)
}
out("schema_8_11", tables_comparees=len(s2), divergences=diff)
assert not diff, diff
# Palier rejoué colonne présente/index absent.
newc.execute("DROP INDEX ux_echeance_rang")
newc.commit()
migrations._palier_11(newc)
out(
    "palier_index_absent",
    index_recree=newc.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE name='ux_echeance_rang'"
    ).fetchone()[0]
    == 1,
)

# E17 : construction réelle contrôlée par les empreintes privées ; aucun contenu privé imprimé.
with patch("sys.stdout", new=io.StringIO()):
    archive = build.construire(str(TMP / "sortie"))
dest = TMP / "decompresse"
dest.mkdir()
with zipfile.ZipFile(archive) as z:
    z.extractall(dest)
package = dest / "compta_lmnp"
manifest = json.loads((package / "MANIFESTE.json").read_text())
required = [
    "modules/" + n + ".py"
    for n in (
        "emprunts",
        "emprunts_web",
        "emprunts_cli",
        "echeancier",
        "routes",
        "formulaires",
    )
]
out(
    "paquet",
    version=(package / "VERSION").read_text().strip(),
    embarques={
        n: (package / n).exists() and n in manifest["fichiers"] for n in required
    },
    integrite=integrite.verifier(str(package))["statut"],
)
subprocess.run(
    [sys.executable, "-c", code, str(package), str(package / "fictif.db")], check=True
)
probe = r"""
import sys,os,json
sys.path[:0]=[sys.argv[1]+'/modules',sys.argv[1]]
os.environ['COMPTA_DB']=sys.argv[1]+'/fictif.db';os.environ['COMPTA_DB_BAC_A_SABLE']=sys.argv[1]+'/bac.db'
try:
 import app
 print(json.dumps({'importe':True,'pages':{u:[(r:=app.app.test_client().get(u)).status_code,'Installation modifiée' in r.get_data(as_text=True)] for u in ('/saisie','/liasse','/emprunts','/immobilisations','/reglementation')}}))
except SystemExit as e:
 print(json.dumps({'refus':str(e),'fiscal_importe':'fiscal' in sys.modules}))
"""


def run():
    r = subprocess.run(
        [sys.executable, "-c", probe, str(package)],
        capture_output=True,
        text=True,
        check=False,
    )
    return {
        "code": r.returncode,
        "sortie": r.stdout.strip(),
        "refus_nomme": "modules/emprunts_web.py" in r.stderr,
    }


out("demarrage_paquet", **run())
target = package / "modules/emprunts_web.py"
data = target.read_bytes()
target.unlink()
out("module_manquant", **run())
target.write_bytes(data + b"\n")
out("module_modifie", **run())
target.write_bytes(data)
# Règle 4 : manifeste syntaxiquement valide mais incapable de vérifier.
(package / "MANIFESTE.json").write_text(
    json.dumps({"version": "8.59.0", "fichiers": {}})
)
out("manifeste_vide", verdict=integrite.verifier(str(package)), **run())
(package / "MANIFESTE.json").write_text(json.dumps(manifest))

# E18 : vrai hook de session sur des archives FICTIVES.
spec = importlib.util.spec_from_file_location(
    "audit_conftest", PKG / "tests/conftest.py"
)
conf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(conf)
for mode in ("modification_normale", "meme_taille_meme_date", "sous_repertoire"):
    folder = TMP / mode
    folder.mkdir()
    f = folder / "archive.zip"
    f.write_bytes(b"AAAA")
    if mode == "sous_repertoire":
        sub = folder / "sous"
        sub.mkdir()
        f = sub / "archive.zip"
        f.write_bytes(b"AAAA")
    avant = conf.etat_dist(str(folder))
    st = f.stat()
    hash_before = hashlib.sha256(f.read_bytes()).hexdigest()
    f.write_bytes(b"BBBB")
    if mode == "meme_taille_meme_date":
        os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))
    config = SimpleNamespace(
        _etat_dist_reel=avant,
        _etat_paquets_publies={},
        pluginmanager=SimpleNamespace(get_plugin=lambda _: None),
    )
    session = SimpleNamespace(config=config, exitstatus=0)
    actual = conf.etat_dist

    def state(d=None):
        return actual(str(folder)) if d is None else {}

    with patch.object(conf, "etat_dist", state), patch("sys.stderr", new=io.StringIO()):
        conf.pytest_sessionfinish(session, 0)
    out(
        "garde_distribution",
        mode=mode,
        contenu_modifie=hashlib.sha256(f.read_bytes()).hexdigest() != hash_before,
        ecarts=conf.ecarts_dist(avant, actual(str(folder))),
        code_session=int(session.exitstatus),
    )
out("paquet_temporaire", chemin=str(package))
