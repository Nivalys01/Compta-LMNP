"""Argument : code 8.54.0 extrait sans référence privée. Produit une vraie base v8."""
import sys,tempfile,subprocess,sqlite3,json
from pathlib import Path
from datetime import date
root=Path(__file__).resolve().parents[2];current=root/'compta_lmnp';old=Path(sys.argv[1]).resolve();tmp=Path(tempfile.mkdtemp(prefix='audit-u-migration-'))
sys.path[:0]=[str(current/'modules'),str(current)]
import init_db,migrations,export_fec,controles,depots
init_db.dossier_demonstration=lambda:('seed_demo.sql',str(current/'demo/FEC_DEMO_2025.txt'))
code="""import sys
sys.path[:0]=[sys.argv[1]+'/modules',sys.argv[1]]
import init_db
init_db.dossier_demonstration=lambda:('seed_demo.sql',sys.argv[3])
c=init_db.init_demo(sys.argv[2],sys.argv[3],2026)
print(c.execute(\"SELECT valeur FROM meta WHERE cle='version_schema'\").fetchone()[0]);c.close()
"""
p=tmp/'ancien.db'; v=subprocess.check_output([sys.executable,'-c',code,str(old),str(p),str(current/'demo/FEC_DEMO_2025.txt')],text=True).strip();assert v=='8',v
r=migrations.migrer(str(p));print('migration',r['avant'],r['apres'])
new=tmp/'neuf.db';init_db.init_demo(str(new),str(current/'demo/FEC_DEMO_2025.txt'),2026).close()
def state(c,annee):
 out=tmp/'fec.txt';export_fec.exporter(c,annee,str(out))
 return [out.read_bytes(),json.dumps(c.execute('SELECT compte_num,ROUND(SUM(debit),2),ROUND(SUM(credit),2) FROM ligne l JOIN ecriture e ON e.id=l.ecriture_id WHERE e.exercice_annee=? GROUP BY compte_num ORDER BY compte_num',(annee,)).fetchall()),controles.rapport(c,annee)]
c1,c2=sqlite3.connect(p),sqlite3.connect(new)
for annee in (2025,2026):print('egalite',annee,[a==b for a,b in zip(state(c1,annee),state(c2,annee))])
for name,c in [('migree',c1),('neuve',c2)]:
 before=state(c,2025);depots.enregistrer(c,annee=2025,type='liasse_2031',nature='initiale',date_depot='2026-05-12',aujourd_hui=date(2026,12,31));print('depot',name,[a==b for a,b in zip(before,state(c,2025))])
