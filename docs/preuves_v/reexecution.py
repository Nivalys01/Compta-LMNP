"""Audit fiscal V : bases et montants intégralement fictifs. Aucune correction."""
import sys,tempfile,sqlite3,json,subprocess,os,io
from pathlib import Path
from datetime import date
from decimal import Decimal,ROUND_HALF_UP
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2];sys.path[:0]=[str(ROOT/'compta_lmnp/modules'),str(ROOT/'compta_lmnp')]
import init_db,operations as op,emprunts as em,echeancier as ec,recurrentes as re
import fiscal,liasse,liasse_pdf,controles,amortissement,ecritures,depots,perennite,migrations,gabarits
TMP=Path(tempfile.mkdtemp(prefix='audit-v-fictif-'));DU,AU=date(2026,1,1),date(2026,12,31)
ec._aujourd_hui=lambda:AU
init_db.dossier_demonstration=lambda:('seed_demo.sql',str(ROOT/'compta_lmnp/demo/FEC_DEMO_2025.txt'))
def out(n,**kw):print(n,json.dumps(kw,ensure_ascii=False,sort_keys=True,default=str))
def base(annee=2026):
 p=TMP/f'{len(list(TMP.glob("*.db")))}.db';c=init_db.init(str(p),'blanc',annee_cible=annee)
 c.execute("INSERT INTO exploitant(nom,siren,adresse) VALUES ('EXEMPLE AUDIT','000000000','Adresse fictive')")
 c.execute("INSERT INTO bien(exploitant_id,libelle,date_acquisition) VALUES (1,'Bien fictif','2021-01-01')");c.commit();return c,p
def revenu(c,m=1000,b=1):op.saisir(c,type='loyer',montant=m,date_operation='2026-01-05',periode='2026-01',bien_id=b)
def pret(c,**kw):
 d=dict(bien_id=1,preteur='Banque fictive',capital='1200',taux='12',nb_echeances=12,periodicite='mensuelle',date_deblocage='2025-12-15',date_premiere_echeance='2026-01-31',assurance='2.50');d.update(kw);return em.creer(c,**d)
def gen(c,du=DU,au=AU,force=False):
 a=em.apercu(c,du,au,aujourd_hui=au);return em.generer(c,du,au,{x.cle for x in a if force or x.cochee_par_defaut},aujourd_hui=au)
def immo(c,valeur=1200,duree=10,dms='2026-01-01',bien=1,nom='Mobilier fictif'):
 cid=c.execute("INSERT INTO composant(bien_id,libelle,valeur_brute,duree_annees,date_mise_service,compte_immo,compte_amort,amortissable) VALUES (?,?,?,?,?,'218400','281840',1)",(bien,nom,valeur,duree,dms)).lastrowid;c.commit()
 op.saisir_acquisition(c,compte_immo='218400',montant=valeur,date_operation=max('2026-01-01',dms),libelle=nom);return cid
def close(c,force=False):return fiscal.cloturer(c,2026,forcer=force)
def cases(c):
 L=liasse.generer(c,2026);b=L['f2033b'];return {k:b[k] for k in ('charges_externes_242','charges_financieres_294','impots_244','dont_cfe_243','dotations_254','benefice_ou_perte_310','resultat_fiscal_lmnp','resultat_fiscal_352')}|{'030':L['f2033a']['amortissements_030'],'5NA':L['aide_2042c']['case_5NA'],'5NY':L['aide_2042c']['case_5NY'],'39C':L['reports']['suivi_39c']}
# B4/5/6 : exactitude des catégories, autre présentation, deux biens.
for manuel in (False,True):
 c,p=base();revenu(c);immo(c,valeur=10000,duree=10);eid=pret(c)
 if manuel:
  op.saisir(c,type='autres_charges',montant=79.42,date_operation='2026-12-31',libelle='Intérêts emprunt')
  op.saisir(c,type='assurance_emprunteur',montant=30,date_operation='2026-12-31')
 else:gen(c)
 close(c);out('annuel' if manuel else 'mensuel',cases=cases(c),capital_rembourse=sum(x.capital for x in em.tableau(c,eid)),solde164=c.execute("SELECT COALESCE(SUM(debit-credit),0) FROM ligne WHERE compte_num='164000'").fetchone()[0],equilibre=liasse.bilan_2033a(c,2026)['equilibre'])
c,p=base();c.execute("INSERT INTO bien(exploitant_id,libelle,date_acquisition) VALUES (1,'Second bien fictif','2026-01-01')");c.commit()
for b in (1,2):revenu(c,600,b);immo(c,valeur=10000,bien=b,nom=f'Mobilier fictif {b}')
pret(c);gen(c);close(c);L=liasse.generer(c,2026);out('ventilation_deux_biens',global39=L['reports']['suivi_39c'],par_bien=L['reports']['suivi_39c_par_bien'])
# B7 : contournement conscient de l'aperçu, mais pas de dérogation à la clôture.
c,p=base();revenu(c);pret(c,assurance='0');op.saisir(c,type='autres_charges',montant=79.42,date_operation='2026-12-31',libelle='Intérêts emprunt')
a=em.apercu(c,DU,AU);out('double_avant',cochees=sum(x.cochee_par_defaut for x in a),alertes=len(a[0].echeance.alertes));gen(c,force=True)
out('double_apres',emprunt_ecart=em.ecart_interets(c,2026),codes=[a.code for a in controles.controler(c,2026)])
close(c);out('double_cloture_sans_forcer',cases=cases(c))
# B9 : janvier à mai manuel, CSV bancaire à partir de juin.
c,p=base();revenu(c);eid=pret(c,assurance='0');csv=em.exporter_csv(c,eid).splitlines();em.importer_csv(c,eid,('\n'.join([csv[0]]+csv[6:])).encode())
for mois in range(1,6):op.saisir(c,type='interets_emprunt',montant=20,date_operation=f'2026-{mois:02d}-15')
a=em.apercu(c,DU,AU);gen(c);close(c);out('deblocages',cochees=sum(x.cochee_par_defaut for x in a),interets_tableau=sum(x.interets for x in em.tableau(c,eid)),case294=cases(c)['charges_financieres_294'],controle=controles.c_emprunt_interets(c,2026))
# C11/12/13 récurrentes versus saisies : ALUR, CFE, taxe foncière.
for type_ in ('fonds_travaux_alur','cfe','taxe_fonciere'):
 for recur in (True,False):
  c,p=base();revenu(c);immo(c,valeur=10000)
  if recur:
   re.creer(c,type=type_,bien_id=1,montant=10,periodicite='mensuelle',jour=15,date_debut='2026-01-01');a=re.apercu(c,DU,AU);re.generer(c,DU,AU,{x.cle for x in a})
  else:
   for mois in range(1,13):op.saisir(c,type=type_,montant=10,date_operation=f'2026-{mois:02d}-15')
  auto=fiscal.retraitement_automatique(c,2026);a=controles.c_annuel_multiple(c,2026);close(c);out(type_+'-'+str(recur),auto=auto,annuel=a,cases=cases(c))
# D14 : reprise excédentaire au débit versus ouverture correcte.
for ouverture in (900,600):
 c,p=base();revenu(c,100);immo(c,dms='2021-01-01')
 ecritures.inserer(c,journal='AN',annee=2026,date='2026-01-01',libelle='Amortissement initial fictif',piece_ref='AN-AUDIT',lignes=[('281840',0,ouverture),('108000',ouverture,0)])
 r=op.reprendre_amortissements_anterieurs(c,2026) if ouverture==900 else None
 close(c);out('reprise-'+str(ouverture),reprise=r,cases=cases(c),totaux2033c=liasse.immobilisations_2033c(c,2026)['totaux'])
# D15 : trois durées, oracle indépendant de 184/365 jours.
c,p=base();revenu(c,10000)
for duree in (5,10,15):immo(c,valeur=3000,duree=duree,dms='2026-07-01',nom=f'Mobilier fictif {duree}')
close(c);att=[float((Decimal(3000)/Decimal(d)*Decimal(184)/Decimal(365)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)) for d in (5,10,15)]
out('prorata',attendu=att,produit=[x[0] for x in c.execute('SELECT dotation FROM plan_amortissement ORDER BY composant_id')],case030=cases(c)['030'],totaux2033c=liasse.immobilisations_2033c(c,2026)['totaux'])
# B10 : vraie corruption de taux, rapport, liasse, fermeture.
c,p=base();revenu(c);pret(c);c.execute("UPDATE emprunt SET taux_nominal='INVALIDE'");c.commit();anos=controles.controler(c,2026)
try:close(c);statut='acceptee'
except ValueError as e:statut='refusee';c.rollback()
L=liasse.generer(c,2026);out('controle_impossible',codes=[(x.code,x.niveau) for x in anos],cloture=statut,anomalies_liasse=[(x['code'],x['niveau']) for x in L['anomalies']])
# E : dépôt, réouverture réelle, charge ajoutée, reclôture, restauration.
c,p=base();revenu(c);c.close();sv=perennite.sauvegarder(str(p),motif='avant-cloture');c=sqlite3.connect(p);close(c);avant=liasse.generer(c,2026)
for type_ in ('liasse_2031','2042_c_pro'):depots.enregistrer(c,annee=2026,type=type_,nature='initiale',date_depot='2027-05-01',aujourd_hui=date(2027,5,2))
out('depot_neutralite',identique=avant==liasse.generer(c,2026));c.close();perennite.restaurer(str(p),sv);c=sqlite3.connect(p)
out('depot_restaure_ouvert',depots=c.execute('SELECT COUNT(*) FROM depot_declaration').fetchone()[0],codes=[x.code for x in depots.controler(c,2026)])
op.saisir(c,type='assurance',montant=100,date_operation='2026-08-15');close(c);out('depot_ecart',anomalies=depots.controler(c,2026),cases=cases(c));c.close()
# Même sauvegarde antérieure, mêmes chiffres modifiés reconstruits : écart maintenu.
perennite.restaurer(str(p),sv);c=sqlite3.connect(p);op.saisir(c,type='assurance',montant=100,date_operation='2026-08-15');close(c);out('depot_ecart_apres_seconde_restauration',depots=c.execute('SELECT COUNT(*) FROM depot_declaration').fetchone()[0],codes=[x.code for x in depots.controler(c,2026)])
# Trace des modèles pour les contrôles écran / PDF dans script séparé.
out('tmp',chemin=TMP)
# B8 : 31/12 et 01/01, puis fermeture/restauration avant et après génération.
c,p=base();revenu(c);c.execute("INSERT INTO exercice(annee,date_debut,date_fin,statut) VALUES (2027,'2027-01-01','2027-12-31','ouvert')");c.commit()
eid=pret(c,nb_echeances=2,date_deblocage='2026-12-01',date_premiere_echeance='2026-12-31',assurance='0');x=em.tableau(c,eid)[1]
em.remplacer_ligne(c,eid,2,date_echeance='2027-01-01',capital=str(x.capital),interets=str(x.interets));c.close();sv0=perennite.sauvegarder(str(p),motif='avant-generation');c=sqlite3.connect(p)
gen(c,au=date(2027,1,1));c.close();sv1=perennite.sauvegarder(str(p),motif='avant-cloture');c=sqlite3.connect(p)
out('frontiere',case294_2026=liasse.resultat_2033b(c,2026)['charges_financieres_294'],case294_2027=liasse.resultat_2033b(c,2027)['charges_financieres_294']);close(c);c.close();perennite.restaurer(str(p),sv1);c=sqlite3.connect(p)
r=gen(c,au=date(2027,1,1));out('frontiere_apres_restauration_post_generation',creees=len(r['creees']),case294_2026=liasse.resultat_2033b(c,2026)['charges_financieres_294']);c.close()
perennite.restaurer(str(p),sv0);c=sqlite3.connect(p);r=gen(c,au=date(2027,1,1));out('frontiere_apres_restauration_pre_generation',creees=len(r['creees']),case294_2026=liasse.resultat_2033b(c,2026)['charges_financieres_294'],case294_2027=liasse.resultat_2033b(c,2027)['charges_financieres_294'])
c,p=base();c.execute("UPDATE exercice SET date_debut='2026-07-01'");c.commit();eid=pret(c,assurance='0');gen(c)
out('exercice_court',attendu=sum(x.interets for x in em.tableau(c,eid) if x.date>=date(2026,7,1)),case294=liasse.resultat_2033b(c,2026)['charges_financieres_294'])
# A2 : migration 9->10->11 et dépôt : comparaison de TOUT l'objet liasse.
c,p=base();revenu(c);close(c);avant=liasse.generer(c,2026);c.commit()
for t in ('emprunt_ligne','emprunt','echeance_operation','echeance_generee','modele_recurrent'):c.execute(f'DROP TABLE {t}')
c.execute("UPDATE meta SET valeur='9' WHERE cle='version_schema'");c.commit();c.close();migration=migrations.migrer(str(p));c=sqlite3.connect(p)
apres=liasse.generer(c,2026);depots.enregistrer(c,annee=2026,type='liasse_2031',nature='initiale',date_depot='2027-05-01',aujourd_hui=date(2027,5,2))
out('migration9_11',avant=migration['avant'],apres=migration['apres'],liasse_identique=avant==apres,depot_identique=apres==liasse.generer(c,2026))
# D16/B10 : lire le texte du PDF réellement construit, et la page Flask.
def rendu(c,p,label):
 c.commit();L=liasse.generer(c,2026);pdf=TMP/f'{label}.pdf';liasse_pdf.generer_pdf(L,str(pdf));texte=subprocess.check_output(['pdftotext','-layout',str(pdf),'-'],text=True)
 c.commit()  # Libérer la transaction de lecture/enrichissement avant la seconde connexion HTTP.
 import app
 app.HERE=str(TMP)
 def connect():
  cc=sqlite3.connect(p);cc.row_factory=sqlite3.Row;return cc
 with patch.object(app,'_conn',connect):
  r=app.app.test_client().get('/liasse?annee=2026');html=r.get_data(as_text=True)
  (TMP/f'{label}.html').write_text(html)
 return L,texte,html,r.status_code
os.environ['COMPTA_DB']=str(TMP/'web-neutre.db');os.environ['COMPTA_DB_BAC_A_SABLE']=str(TMP/'bac-neutre.db')
init_db.init(os.environ['COMPTA_DB'],'blanc',annee_cible=2026).close()
c,p=base();revenu(c);close(c);complet=liasse.generer(c,2026);c.execute('DELETE FROM suivi_deficits WHERE exercice_annee=2026');c.commit()
L,txt,html,status=rendu(c,p,'sans-historique')
out('sans_historique',http=status,cases=L['aide_2042c']['cases_deficits_anterieurs'],total=L['reports']['total_deficits'],autres_identiques=all(L[k]==complet[k] for k in ('f2031','f2033a','f2033b','f2033c')),pdf_non_calculables='non calculables' in txt,pdf_non_suivi='non suivi' in txt,web_non_calculables='non calculables' in html,web_non_suivi='non suivi' in html)
c,p=base();revenu(c);pret(c,assurance='0');close(c);L,txt,html,status=rendu(c,p,'emprunt-manquant')
out('anomalies_rendues',http=status,codes=[x['code'] for x in L['anomalies']],pdf='EMPRUNT_INTERETS' in txt,web='EMPRUNT_INTERETS' in html,web_message=any(x['message'] in html for x in L['anomalies'] if x['code']=='EMPRUNT_INTERETS'),pdf_etat_travail='état de travail' in txt,conforme=L['conforme'],case294=L['f2033b']['charges_financieres_294'],case5NA=L['aide_2042c']['case_5NA'])
# A3 : modifier UNIQUEMENT le libellé du gabarit ; les chiffres sont constants.
results=[];libelles_execution=[];codes_libelles=[]
for lib in ('Frais de dossier / garantie emprunt','Frais de dossier / garantie emprunt (hors part restituable de caution)'):
 c,p=base();revenu(c)
 with patch.dict(gabarits.GABARITS['frais_dossier_emprunt'],libelle=lib):
  op.saisir(c,type='frais_dossier_emprunt',montant=75,date_operation='2026-02-01');close(c);results.append(cases(c))
  import export_fec
  fec=TMP/f'libelle-{len(results)}.txt';export_fec.exporter(c,2026,str(fec))
  libelles_execution.append({'operation':c.execute("SELECT libelle FROM operation WHERE type='frais_dossier_emprunt'").fetchone()[0],'present_dans_fec':lib in fec.read_text()})
  codes_libelles.append([x.code for x in controles.controler(c,2026)])
out('libelle_gabarit',chiffres_identiques=results[0]==results[1],codes_identiques=codes_libelles[0]==codes_libelles[1],libelles=libelles_execution)
# E limite de couverture explicite : reclassement sans changement de résultat.
c,p=base();revenu(c);op.saisir(c,type='autres_charges',montant=100,date_operation='2026-12-31',libelle='Intérêts emprunt');c.close();sv=perennite.sauvegarder(str(p),motif='avant-cloture');c=sqlite3.connect(p);close(c);avant_reclassement=cases(c)
for type_ in ('liasse_2031','2042_c_pro'):
 depots.enregistrer(c,annee=2026,type=type_,nature='initiale',date_depot='2027-05-01',aujourd_hui=date(2027,5,2))
c.close();perennite.restaurer(str(p),sv);c=sqlite3.connect(p);op.annuler(c,2);op.saisir(c,type='interets_emprunt',montant=100,date_operation='2026-12-31');close(c)
out('depot_reclassement',avant=avant_reclassement,snapshot=depots.lister(c,2026)['liasse_2031'][0]['chiffres'],codes=[x.code for x in depots.controler(c,2026)],cases=cases(c))
