"""Rejeu web/CLI sur des dossiers fictifs ; aucune application réelle ouverte."""
import sys,os,sqlite3,tempfile,json,io,contextlib
from pathlib import Path
from datetime import date
from unittest.mock import patch
from urllib.parse import urlparse,parse_qs
ROOT=Path(__file__).resolve().parents[2];sys.path[:0]=[str(ROOT/'compta_lmnp/modules'),str(ROOT/'compta_lmnp')]
import init_db,emprunts,recurrentes,echeancier,operations,import_bancaire
TMP=Path(tempfile.mkdtemp(prefix='audit-u-canaux-'))
def base(nom):
 p=TMP/f'{nom}.db';c=init_db.init(str(p),'blanc',annee_cible=2026)
 c.execute("INSERT INTO exploitant(nom,siren,adresse) VALUES ('EXEMPLE AUDIT','000000000','Adresse fictive')")
 c.execute("INSERT INTO bien(exploitant_id,libelle,date_acquisition) VALUES (1,'Bien fictif','2026-01-01')");c.commit();return c,p
def pret(c,assurance='2.50'):
 return emprunts.creer(c,bien_id=1,preteur='Banque fictive',capital='1200',taux='12',nb_echeances=12,periodicite='mensuelle',date_deblocage='2025-12-15',date_premiere_echeance='2026-01-31',assurance=assurance)
def n(c):return c.execute('SELECT COUNT(*) FROM ecriture').fetchone()[0]
echeancier._aujourd_hui=lambda:date(2026,12,31)
c,p=base('web');pret(c);c2=sqlite3.connect(p)
for conn in (c,c2): emprunts.apercu(conn,date(2026,1,1),date(2026,12,31))
os.environ['COMPTA_DB']=str(p);os.environ['COMPTA_DB_BAC_A_SABLE']=str(TMP/'bac.db')
import app
app.HERE=str(TMP);cl1=app.app.test_client();cl2=app.app.test_client()
for cl in (cl1,cl2): assert cl.get('/emprunts?annee=2026').status_code==200
keys=[x.cle for x in emprunts.apercu(c,date(2026,1,1),date(2026,12,31))]
data=dict(annee=2026,du='2026-01-01',au='2026-12-31',retenir=keys)
r1=cl1.post('/emprunts/generer',data=data);n1=n(c);r2=cl2.post('/emprunts/generer',data=data)
print('web_rejeu',r1.status_code,r2.status_code,n1,n(c2))
page=cl1.get('/saisie?annee=2026').get_data(as_text=True)
print('saisie', 'Interêts' in page or 'Intérêts' in page,'Assurance emprunteur échéance' in page)
r=cl1.post('/operation/1/dupliquer',data={'annee':'2026'});print('web_duplication_deux_parts_refusee','err' in parse_qs(urlparse(r.location).query),n(c))
c.close();c2.close()
# Même route, emprunt sans assurance : preuve accessible à l'utilisateur.
c,p=base('sans-assurance');pret(c,'0');emprunts.generer(c,date(2026,1,1),date(2026,1,31),{'emprunt:1:2026-01-31'})
# Le contexte des routes résout _conn à l'appel.
def connection():
 cc=sqlite3.connect(p);cc.row_factory=sqlite3.Row;return cc
with patch.object(app,'_conn',connection):
 r=cl1.post('/operation/1/dupliquer',data={'annee':'2026'})
 print('web_duplication_une_part',parse_qs(urlparse(r.location).query),n(c))
c.close()
# CLI : deux connexions ouvertes sur le même aperçu, deux confirmations.
import cli
for source in ('emprunt','recurrent'):
 c,p=base('cli-'+source)
 if source=='emprunt':pret(c)
 else:recurrentes.creer(c,type='assurance',bien_id=1,montant=25,periodicite='mensuelle',jour=31,date_debut='2026-01-01')
 c2=sqlite3.connect(p);mod=emprunts if source=='emprunt' else recurrentes
 for cc in (c,c2):mod.apercu(cc,date(2026,1,1),date(2026,12,31))
 with patch.object(cli,'DB',str(p)),patch.object(sys,'argv',['cli.py',source,'generer','--oui']):
  with contextlib.redirect_stdout(io.StringIO()):cli.main()
  premier=n(c)
  with contextlib.redirect_stdout(io.StringIO()):cli.main()
 print('cli_rejeu',source,premier,n(c2));c.close();c2.close()
# L'import bancaire ajoute une opération sans multiplier celles de l'échéance.
c,p=base('import');pret(c);emprunts.generer(c,date(2026,1,1),date(2026,1,31),{'emprunt:1:2026-01-31'})
props=[dict(type='assurance',montant=25,date_operation='2026-01-15',libelle='Autre assurance fictive')]
print('import_apres_echeance',import_bancaire.enregistrer(c,props,{0}),[tuple(x) for x in c.execute('SELECT ecriture_id,COUNT(*),SUM(montant) FROM operation GROUP BY ecriture_id')])
