"""Rejeu identique dans deux versions : argument = racine du paquet source."""
import sys,os,tempfile,json,sqlite3,hashlib
from pathlib import Path
from urllib.parse import urlparse,parse_qs
from werkzeug.datastructures import MultiDict
root=Path(sys.argv[1]).resolve(); tmp=Path(sys.argv[2]) if len(sys.argv)>2 else Path(tempfile.mkdtemp(prefix='audit-u-web-')); tmp.mkdir(parents=True,exist_ok=True)
sys.path[:0]=[str(root/'modules'),str(root)]
import init_db, export_fec
p=tmp/'compta.db'; init_db.init_demo(str(p),str(root/'demo/FEC_DEMO_2025.txt'),2026).close()
os.environ['COMPTA_DB']=str(p);os.environ['COMPTA_DB_BAC_A_SABLE']=str(tmp/'bac.db')
import app
app.HERE=str(tmp); client=app.app.test_client(); sorties=[]
def post(url,data):
 r=client.post(url,data=data); q=parse_qs(urlparse(r.location or '').query)
 assert r.status_code==302 and 'err' not in q,(url,r.status_code,q)
 c=sqlite3.connect(p); fec=tmp/f'{len(sorties)}.txt'; export_fec.exporter(c,2026,str(fec)); c.close()
 sorties.append({'route':url,'statut':r.status_code,'fec_sha256':hashlib.sha256(fec.read_bytes()).hexdigest()})
post('/immobilisations/bien',dict(annee=2026,libelle='Bien fictif audit',date_acquisition='2026-01-01',prix_total='12000',quote_part_terrain='0'))
c=sqlite3.connect(p); bid=c.execute('SELECT MAX(id) FROM bien').fetchone()[0];c.close()
post('/immobilisations/ventiler',MultiDict([('annee','2026'),('bien_id',str(bid)),('date_mise_service','2026-01-01'),('montant_mobilier','8000'),('duree_mobilier','10'),('sup_cle','mobilier'),('sup_libelle','Mobilier supplementaire fictif'),('sup_montant','4000'),('sup_duree','5')]))
c=sqlite3.connect(p); ids=[r[0] for r in c.execute('SELECT id FROM composant WHERE bien_id=? ORDER BY id',(bid,))];c.close()
post(f'/immobilisations/composant/{ids[0]}/duree',dict(annee=2026,duree_annees=8))
post(f'/immobilisations/composant/{ids[1]}/supprimer',dict(annee=2026))
post(f'/immobilisations/bien/{bid}/ceder',dict(annee=2026,date_cession='2026-06-30',prix_cession='9000'))
print(json.dumps(sorties,ensure_ascii=False))
