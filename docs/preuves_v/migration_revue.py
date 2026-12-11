"""Vérification sur une vraie base démo 8.56, migrée par 8.57 puis le code actuel.
Arguments : paquet 8.56, paquet 8.57 (extraits par git archive).
Les montants et identités ne sont jamais imprimés.
"""
import json
import pickle
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CURRENT = ROOT / 'compta_lmnp'
CODE = r'''
import sys,sqlite3,pickle
from datetime import date
sys.path[:0]=[sys.argv[1]+'/modules',sys.argv[1]]
import init_db,liasse,migrations,depots
db=sys.argv[2];mode=sys.argv[3]
init_db.dossier_demonstration=lambda:('seed_demo.sql',sys.argv[4])
if mode=='creer':
 c=init_db.init(db,'demo',annee_cible=2026)
else:
 migrations.migrer(db);c=sqlite3.connect(db)
if mode=='depot':
 depots.enregistrer(c,annee=2025,type='liasse_2031',nature='initiale',
                   date_depot='2026-05-01',aujourd_hui=date(2026,9,28))
result=(c.execute("SELECT valeur FROM meta WHERE cle='version_schema'").fetchone()[0],
        {a:liasse.generer(c,a) for a in (2025,2026)})
c.commit();c.close();sys.stdout.buffer.write(pickle.dumps(result))
'''
with tempfile.TemporaryDirectory(prefix='audit-v-migration-') as tmp:
    db = str(Path(tmp)/'demo.db')
    states = []
    for package, mode in [(sys.argv[1], 'creer'), (sys.argv[2], 'migrer'),
                          (CURRENT, 'migrer'), (CURRENT, 'depot')]:
        data = subprocess.check_output([sys.executable, '-c', CODE, str(package), db,
                                        mode, str(CURRENT/'demo/FEC_DEMO_2025.txt')])
        version, state = pickle.loads(data)
        states.append(state)
        print(json.dumps({'schema': version, 'etape': mode,
                          'liasses_et_anomalies_identiques_au_schema9': state == states[0]}))
