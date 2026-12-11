"""Audit U : scénarios fictifs, aucune donnée personnelle lue. Exécution depuis la racine."""
import sys, tempfile, sqlite3, json
from pathlib import Path
from datetime import date
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'compta_lmnp/modules'),str(ROOT/'compta_lmnp')]
import init_db, operations as op, emprunts as em, echeancier as ec, recurrentes as re
import ecritures, controles, liasse, fiscal, quittances, cession
# Forcer AUSSI le seed : fec_path seul ne choisit pas le référentiel fictif.
init_db.dossier_demonstration = lambda: ("seed_demo.sql", str(ROOT/"compta_lmnp/demo/FEC_DEMO_2025.txt"))
TMP=Path(tempfile.mkdtemp(prefix='audit-u-'))
def out(n,**kw): print(n,json.dumps(kw,ensure_ascii=False,default=str,sort_keys=True))
def base():
 p=TMP/f'{len(list(TMP.glob("*.db")))}.db'
 c=init_db.init(str(p),'blanc',annee_cible=2026)
 c.execute("INSERT INTO exploitant(nom,siren,adresse) VALUES ('EXEMPLE AUDIT','000000000','Adresse fictive')")
 c.execute("INSERT INTO bien(exploitant_id,libelle,date_acquisition,prix_total) VALUES (1,'Bien fictif','2021-01-01',12000)")
 c.commit(); return c,p
def counts(c): return [c.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in ('ecriture','ligne','operation','echeance_generee')]
def solde(c,cp): return c.execute('SELECT ROUND(COALESCE(SUM(debit-credit),0),2) FROM ligne WHERE compte_num=?',(cp,)).fetchone()[0]
def pret(c,**kw):
 d=dict(bien_id=1,preteur='Banque fictive',capital='1200',taux='12',nb_echeances=12,periodicite='mensuelle',date_deblocage='2025-12-15',date_premiere_echeance='2026-01-31',assurance='2.50'); d.update(kw); return em.creer(c,**d)
DU,AU=date(2026,1,1),date(2026,12,31)
def gen(c,ids=None,au=AU):
 a=em.apercu(c,DU,au,aujourd_hui=AU,emprunt_ids=ids)
 return em.generer(c,DU,au,{x.cle for x in a if x.cochee_par_defaut},aujourd_hui=AU,emprunt_ids=ids)
def composant(c,nom='Mobilier fictif',dms='2021-01-01',acq=True):
 cid=c.execute("INSERT INTO composant(bien_id,libelle,valeur_brute,duree_annees,date_mise_service,compte_immo,compte_amort,amortissable) VALUES (1,?,1200,10,?,'218400','281840',1)",(nom,dms)).lastrowid
 c.commit()
 if acq: op.saisir_acquisition(c,compte_immo='218400',montant=1200,date_operation='2026-01-01',libelle=nom)
 return cid
# A : refus sans residu, même si la deuxième part est fautive.
for label,parts,kw in [('une',[12],{}),('centime',[.01],{}),('zero',[12,0],{}),('negatif',[12,-1],{}),('nan',[12,float('nan')],{}),('inf',[12,float('inf')],{}),('produit',[12],{'type':'loyer'}),('bien',[12],{'bien_id':999}),('date',[12],{'date_operation':'2026-02-29'})]:
 c,p=base(); args=dict(parts=[dict(type=kw.pop('type','interets_emprunt'),montant=x) for x in parts],date_operation='2026-01-31',bien_id=1,libelle='Paiement fictif'); args.update(kw)
 try: r=op.saisir_ventilee(c,**args); result='accepte'; c.commit()
 except Exception as e: result=type(e).__name__
 out('A2-'+label,resultat=result,compteurs=counts(c)); c.close()
c,p=base(); eid=pret(c); gen(c)
rows=c.execute("SELECT e.id,ROUND(SUM(o.montant),2),(SELECT credit FROM ligne WHERE ecriture_id=e.id AND compte_num='108000') FROM ecriture e JOIN operation o ON o.ecriture_id=e.id GROUP BY e.id").fetchall()
out('A3',echeances=len(rows),sommes_egales=all(r[1]==r[2] for r in rows),compte164=solde(c,'164000'))
oids=[r[0] for r in c.execute('SELECT id FROM operation WHERE ecriture_id=1')]
r=op.annuler(c,oids[0]);
try: op.annuler(c,oids[1]); seconde='acceptee'
except ValueError: seconde='refusee'; c.rollback()
out('B4',annulees=r['operations_annulees'],seconde=seconde,solde661=solde(c,'661100'),solde616=solde(c,'616110'),rejeu=len(gen(c)['creees']))
# Emprunt sans assurance : la duplication doit rester interdite.
c,p=base(); pret(c,assurance='0'); gen(c,au=date(2026,1,31)); r=op.dupliquer(c,1)
out('duplication_sans_assurance',retour=r,operations=[tuple(r) for r in c.execute('SELECT date_operation,montant,source FROM operation')],solde661=solde(c,'661100'))
# Suppression d'un composant saisi SANS acquisition qui ressemble à un autre.
c,p=base(); a=composant(c); b=composant(c,acq=False); before=solde(c,'218400'); r=op.supprimer_composant(c,b)
out('suppression_homonyme',avant=before,apres=solde(c,'218400'),retour=r,composants_restants=c.execute('SELECT COUNT(*) FROM composant').fetchone()[0],bilan=liasse.bilan_2033a(c,2026),tableau=liasse.immobilisations_2033c(c,2026)['totaux'])
# Suppression après reprise : le compte 28 doit perdre ce composant aussi.
c,p=base(); a=composant(c); r=op.reprendre_amortissements_anterieurs(c,2026); op.supprimer_composant(c,a)
out('suppression_apres_reprise',reprise=r,bilan=liasse.bilan_2033a(c,2026),tableau=liasse.immobilisations_2033c(c,2026)['totaux'],reprise_restante=op.amortissements_anterieurs_manquants(c,2026),controles=[(a.code,a.niveau) for a in controles.controler(c,2026)])
# Deux connexions : génération intercalée APRÈS contrôle de suppression.
c,p=base(); eid=pret(c); c2=sqlite3.connect(p); c2.execute('PRAGMA foreign_keys=ON'); original=em._transaction
with patch.object(em,'_transaction',lambda conn,geste: (gen(c2),original(conn,geste))[1]): em.supprimer(c,eid)
out('suppression_concurrente',emprunts=c.execute('SELECT COUNT(*) FROM emprunt').fetchone()[0],compteurs=counts(c),solde661=solde(c,'661100'),controle=controles.c_emprunt_interets(c,2026))
c2.close()
# Deux connexions : tableau modifié APRÈS lecture des échéances avant verrou.
c,p=base(); eid=pret(c); c2=sqlite3.connect(p); original=ec.generer
with patch.object(ec,'generer',lambda conn,ech,retenues,**kw:(em.modifier(c2,eid,taux='6'),original(conn,ech,retenues,**kw))[1]): gen(c)
out('generation_tableau_perime',tableau_interets=sum(x.interets for x in em.tableau(c,eid)),comptabilise=solde(c,'661100'),compteurs=counts(c)); c2.close()
# Doublons : deux emprunts distincts de même assurance.
c,p=base(); a=pret(c); b=pret(c,capital='2400',preteur='Autre banque fictive'); gen(c,{a},date(2026,1,31)); ap=em.apercu(c,DU,date(2026,1,31),aujourd_hui=AU,emprunt_ids={b})
out('deux_emprunts',cochee=ap[0].cochee_par_defaut,doublons=ap[0].doublons)
# Refus à la troisième saisie d'un lot, deux chemins.
for module,fun in [(em,'saisir_ventilee'),(re,'saisir')]:
 c,p=base()
 if module is em: pret(c)
 else: re.creer(c,type='assurance',bien_id=1,montant=25,periodicite='mensuelle',jour=31,date_debut='2026-01-01')
 ap=module.apercu(c,DU,AU,aujourd_hui=AU); before=counts(c); original=getattr(op,fun); n=[0]
 def inject(*a,**kw):
  n[0]+=1
  if n[0]==3: raise RuntimeError('Panne fictive')
  return original(*a,**kw)
 with patch.object(op,fun,inject):
  try: module.generer(c,DU,AU,{x.cle for x in ap if x.cochee_par_defaut},aujourd_hui=AU)
  except ec.LotAnnule: pass
 out('atomicite-'+fun,avant=before,apres=counts(c))
# Consommateurs : deux charges partageant une écriture, puis annulation.
c,p=base(); op.saisir(c,type='loyer',montant=800,date_operation='2026-01-31',periode='2026-01'); pret(c); gen(c,au=date(2026,1,31))
out('consommateurs',doublons=controles.c_doublons(c,2026),periodes=controles.c_periode_incoherente(c,2026),quittance=quittances.montants_depuis_ecritures(c,1,'2026-01'),alur=fiscal.retraitement_automatique(c,2026),loyers_manquants=len(controles.c_completude_loyers(c,2026)))
out('bases_temporaires',repertoire=TMP)
# Une seule échéance annulée : les deux comptes reviennent à zéro.
c,p=base(); pret(c); gen(c,au=date(2026,1,31)); op.annuler(c,1)
out('annulation_unique',solde661=solde(c,'661100'),solde616=solde(c,'616110'),rejeu=len(gen(c,au=date(2026,1,31))['creees']))
# Reprise au débit, deux appels ; compensation sans ligne zéro.
for oppose in (False,True):
 c,p=base(); composant(c)
 ecritures.inserer(c,journal='AN',annee=2026,date='2026-01-01',libelle='Ouverture fictive',piece_ref='AN-FICTIF',lignes=[('281840',0,900),('108000',900,0)])
 if oppose:
  c.execute("INSERT INTO composant(bien_id,libelle,valeur_brute,duree_annees,date_mise_service,compte_immo,compte_amort,amortissable) VALUES (1,'Agencement fictif',600,10,'2021-01-01','218100','281810',1)")
  c.commit()
 r=op.reprendre_amortissements_anterieurs(c,2026)
 try: op.reprendre_amortissements_anterieurs(c,2026); bis='accepte'
 except ValueError: bis='refuse deja coherent'
 out('reprise-'+str(oppose),retour=r,solde28=solde(c,'281840'),bis=bis,lignes=[tuple(x) for x in c.execute('SELECT compte_num,debit,credit FROM ligne WHERE ecriture_id=(SELECT MAX(id) FROM ecriture)')])
# Fenêtre de doublon : sept et huit jours, puis annuelle et attente totale.
for j in (24,23):
 c,p=base(); pret(c)
 op.saisir(c,type='assurance_emprunteur',montant=2.50,date_operation=f'2026-01-{j}',source='import')
 a=em.apercu(c,DU,date(2026,1,31),aujourd_hui=AU)[0]
 out('doublon-'+str(31-j)+'jours',doublons=len(a.doublons),cochee=a.cochee_par_defaut)
# Isoler le seuil des récurrentes (sans alerte annuelle d'emprunt).
for j in (24,23):
 c,p=base(); re.creer(c,type='assurance',bien_id=1,montant=25,periodicite='mensuelle',jour=31,date_debut='2026-01-01')
 op.saisir(c,type='assurance',montant=25,date_operation=f'2026-01-{j}',source='import')
 a=re.apercu(c,DU,date(2026,1,31),aujourd_hui=AU)[0]
 out('recurrente-'+str(31-j)+'jours',doublons=len(a.doublons),cochee=a.cochee_par_defaut)
# Source de génération périmée, récurrente aussi.
c,p=base(); mid=re.creer(c,type='assurance',bien_id=1,montant=25,periodicite='mensuelle',jour=31,date_debut='2026-01-01'); c2=sqlite3.connect(p); orig=ec.generer
with patch.object(ec,'generer',lambda conn,ech,retenues,**kw:(re.activer(c2,mid,False),orig(conn,ech,retenues,**kw))[1]):
 a=re.apercu(c,DU,date(2026,1,31),aujourd_hui=AU); r=re.generer(c,DU,date(2026,1,31),{x.cle for x in a},aujourd_hui=AU)
out('recurrente_suspendue_concurrente',actif=re.modele(c,mid)['actif'],creees=len(r['creees']),charges=c.execute('SELECT SUM(montant) FROM operation').fetchone()[0]); c2.close()
# Unicité par date et par rang, deux connexions avec le même aperçu.
c,p=base(); pret(c); c2=sqlite3.connect(p); a=em.apercu(c,DU,AU,aujourd_hui=AU); keys={x.cle for x in a}; em.apercu(c2,DU,AU,aujourd_hui=AU)
r1=em.generer(c,DU,AU,keys,aujourd_hui=AU); r2=em.generer(c2,DU,AU,keys,aujourd_hui=AU)
refus=[]
for jour,rang in [('2026-01-31',999),('2026-01-30',1)]:
 try: c.execute("INSERT INTO echeance_generee(source,source_id,date_echeance,etat,genere_le,rang) VALUES ('emprunt',1,?,'generee','2026-12-31',?)",(jour,rang)); c.commit(); refus.append(False)
 except sqlite3.IntegrityError: c.rollback(); refus.append(True)
out('idempotence',premier=len(r1['creees']),second=len(r2['creees']),compteurs=counts(c),refus_date_rang=refus); c2.close()
# Mêmes écritures après remplacement non verrouillé, export et réimport.
c,p=base(); eid=pret(c); gen(c,au=date(2026,1,31)); avant=c.execute('SELECT * FROM ligne').fetchall(); x=em.tableau(c,eid)[1]
em.remplacer_ligne(c,eid,2,date_echeance=x.date.isoformat(),capital=str(x.capital),interets='15',assurance=str(x.assurance)); em.importer_csv(c,eid,em.exporter_csv(c,eid).encode())
out('tableau_sans_reecriture',identique=avant==c.execute('SELECT * FROM ligne').fetchall(),solde164=solde(c,'164000'))
# Charges ALUR ventilées : réintégration par opération, annulation groupée.
c,p=base(); r=op.saisir_ventilee(c,parts=[{'type':'charge_copro','montant':100},{'type':'fonds_travaux_alur','montant':25}],date_operation='2026-01-31',bien_id=1,libelle='Appel fictif'); c.commit(); avant=fiscal.retraitement_automatique(c,2026); op.annuler(c,r['operation_ids'][0]); out('alur_ventile',avant=avant,apres=fiscal.retraitement_automatique(c,2026))
# Migration réelle 8 -> 11, démo explicitement anonymisée, dépôt sans écriture.
import migrations, export_fec, depots
states=[]
for mig in (True,False):
 path=TMP/f'migration-{mig}.db'; cc=init_db.init_demo(str(path),str(ROOT/'compta_lmnp/demo/FEC_DEMO_2025.txt'),2026)
 if mig:
  for t in ('emprunt_ligne','emprunt','echeance_operation','echeance_generee','modele_recurrent','depot_declaration'): cc.execute(f'DROP TABLE {t}')
  cc.execute("UPDATE meta SET valeur='8' WHERE cle='version_schema'"); cc.commit(); cc.close(); migrations.migrer(str(path)); cc=sqlite3.connect(path)
 def state():
  fec=TMP/'etat.txt'; export_fec.exporter(cc,2025,str(fec))
  return (fec.read_bytes(),cc.execute('SELECT compte_num,ROUND(SUM(debit),2),ROUND(SUM(credit),2) FROM ligne GROUP BY compte_num ORDER BY compte_num').fetchall(),controles.rapport(cc,2025))
 s=state(); depots.enregistrer(cc,annee=2025,type='liasse_2031',nature='initiale',date_depot='2026-05-12',aujourd_hui=AU)
 out('depot-'+str(mig),fec_balance_controles_inchanges=s==state()); states.append(s)
out('migration8_11',fec_balance_controles_identiques=states[0]==states[1])
# Garde-fou sans données de travail : perte simulée du tableau, schéma 11 conservé.
for panne in ('vide','absent'):
 c,p=base(); pret(c)
 with patch.object(ec,'_aujourd_hui',lambda: AU):
  avant=controles.c_emprunt_interets(c,2026)
  c.execute('DELETE FROM emprunt_ligne' if panne=='vide' else 'DROP TABLE emprunt_ligne'); c.commit()
  apres=controles.c_emprunt_interets(c,2026)
  general=[x.code for x in controles.controler(c,2026) if x.code.startswith('EMPRUNT') or x.code=='CONTROLE_IMPOSSIBLE']
 out('controle-tableau-'+panne,avant=avant,apres=apres,controle_general=general,emprunts=c.execute('SELECT COUNT(*) FROM emprunt').fetchone()[0])
# Import à trois décimales strictement refusé, ancien tableau intact.
c,p=base(); eid=pret(c); avant=em.tableau(c,eid); texte=em.exporter_csv(c,eid); texte=texte.replace('12,00','12,001',1)
try: em.importer_csv(c,eid,texte.encode()); resultat='accepte'
except ValueError as exc: resultat=str(exc)
out('csv_trois_decimales',resultat=resultat,tableau_intact=avant==em.tableau(c,eid))
# Toutes les écritures des scénarios nouveaux restent en partie double.
def anomalies_ecritures(cc):
 return cc.execute("SELECT e.id FROM ecriture e JOIN exercice x ON x.annee=e.exercice_annee LEFT JOIN ligne l ON l.ecriture_id=e.id GROUP BY e.id HAVING COUNT(l.id)<2 OR ROUND(SUM(l.debit-l.credit),2)<>0 OR e.ecriture_date<x.date_debut OR e.ecriture_date>x.date_fin OR TRIM(COALESCE(e.libelle,''))='' OR TRIM(COALESCE(e.piece_ref,''))=''").fetchall()
checks=[]
for path in TMP.glob('[0-9]*.db'):
 cc=sqlite3.connect(path); checks.extend(anomalies_ecritures(cc)); cc.close()
out('invariants_ecritures',bases=len(list(TMP.glob('[0-9]*.db'))),violations=checks)
# Bornes de génération : exercices courts, clos, futur, cession.
for mode in ('court','clos','futur','cession'):
 for module in (em,re):
  c,p=base()
  if module is em: pret(c)
  else: re.creer(c,type='assurance',bien_id=1,montant=25,periodicite='mensuelle',jour=31,date_debut='2026-01-01')
  if mode=='court': c.execute("UPDATE exercice SET date_debut='2026-03-01',date_fin='2026-10-31'")
  if mode=='clos': c.execute("UPDATE exercice SET statut='clos'")
  if mode=='cession':
   cession.assurer_schema(c); c.execute("UPDATE bien SET date_cession='2026-03-31'")
  c.commit(); auj=date(2026,5,15) if mode=='futur' else AU
  a=module.apercu(c,DU,AU,aujourd_hui=auj)
  r=module.generer(c,DU,AU,{x.cle for x in a},aujourd_hui=auj)
  out('bornes-'+module.__name__+'-'+mode,creees=len(r['creees']),dates=[r[0] for r in c.execute('SELECT DISTINCT date_operation FROM operation ORDER BY date_operation')])
# Faux positif connu : le second emprunt n'est effectivement pas généré par défaut.
c,p=base(); a=pret(c); b=pret(c,capital='2400',preteur='Autre banque fictive'); gen(c,{a},date(2026,1,31)); r=gen(c,{b},date(2026,1,31))
out('deux_emprunts_generation',creees_second=len(r['creees']),charges_second_attendues='26.50',montant_operations=c.execute('SELECT SUM(montant) FROM operation').fetchone()[0])
