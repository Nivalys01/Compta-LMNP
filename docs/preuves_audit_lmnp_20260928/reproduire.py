"""Audit comptable 28/09/2026 : données fictives, bases temporaires uniquement.
Exécution : .venv/bin/python docs/preuves_audit_lmnp_20260928/reproduire.py
Les assertions figent les anomalies OBSERVÉES en 8.60.0, pas les règles attendues.
"""
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'compta_lmnp/modules'))
import init_db
import operations
import ecritures
import amortissement
import fiscal
import cession
import liasse
import controles

OUT = {}
TMP = tempfile.TemporaryDirectory(prefix='audit-lmnp-20260928-')
COUNTER = 0


def base():
    global COUNTER
    COUNTER += 1
    c = init_db.init(str(Path(TMP.name) / f'{COUNTER}.db'), 'blanc', annee_cible=2026)
    c.execute("INSERT INTO exploitant(nom,siren,adresse) VALUES ('AUDIT FICTIF','000000000','Fictive')")
    c.execute("INSERT INTO bien(exploitant_id,libelle,date_acquisition,prix_total) VALUES (1,'A','2026-01-01',12000)")
    c.commit()
    return c


def immo(c, vb=12000, duree=10, dms='2026-01-01', bien=1):
    cid = c.execute("INSERT INTO composant(bien_id,libelle,valeur_brute,duree_annees,date_mise_service,compte_immo,compte_amort,amortissable) VALUES (?,?,?,?,?,'218400','281840',1)", (bien, f'Mobilier {bien}', vb, duree, dms)).lastrowid
    c.commit()
    return cid


def od(c, lignes, piece='AUDIT', journal='OD', date='2026-01-01'):
    return ecritures.inserer(c, journal=journal, date=date, annee=int(date[:4]), piece_ref=piece, libelle=piece, lignes=lignes)


def op(c, typ, montant, bien=1):
    return operations.saisir(c, type=typ, montant=montant, date_operation='2026-06-01', bien_id=bien, piece_ref=typ)


def codes(c):
    return [{'code': a.code, 'niveau': a.niveau} for a in controles.controler(c, 2026)]


# 1. Cession dans les comptes du PCG applicable depuis 2025.
c = base()
for n, lib, t, cl in [('657000','VNC cession','charge',6), ('757000','Produit cession','produit',7)]:
    c.execute('INSERT INTO compte(numero,libelle,type,classe) VALUES (?,?,?,?)', (n,lib,t,cl))
c.commit()
od(c, [('213150',80000,0),('108000',0,80000)],journal='AN')
od(c, [('657000',80000,0),('213150',0,80000)])
od(c, [('108000',100000,0),('757000',0,100000)])
r = fiscal.simuler(c,2026)
assert r['resultat_fiscal'] == 20000
OUT['01_cession_nouveaux_comptes'] = {'resultat_fiscal_observe':r['resultat_fiscal'], 'attendu_hors_autres_operations':0, 'agregats':r['agregats']}
c.close()

# 2. Acompte de dotation : la simulation rajoute le plan annuel complet.
c = base(); immo(c)
od(c, [('218400',12000,0),('108000',0,12000)])
od(c, [('681120',600,0),('281840',0,600)],piece='DOTATION-SEMESTRE')
r = fiscal.simuler(c,2026)
g = amortissement.generer_cloture(c,2026)
assert r['agregats']['dotation'] == 1800 and g['total'] == 600
OUT['02_simulation_dotation_partielle'] = {'simulation':r['agregats']['dotation'], 'dotation_finale_comptable':fiscal.agregats(c,2026)['dotation'], 'dotation_2033c':liasse.immobilisations_2033c(c,2026)['totaux']['dotation']}
c.close()

# 3. L'écart inférieur à 1 % du brut ignore une dotation déjà enregistrée.
c = base(); immo(c,vb=100000,duree=50)
c.execute("UPDATE composant SET libelle='Structure', compte_immo='213150',compte_amort='281315'");c.commit()
od(c, [('213150',100000,0),('108000',0,100000)])
od(c, [('681120',1000,0),('281315',0,1000)],piece='DOTATION-SEMESTRE')
g = fiscal.cloturer(c,2026)
assert g['agregats']['dotation'] == 3000
OUT['03_double_dotation_seuil'] = {'deja_comptabilise':1000,'genere':2000,'total_observe':fiscal.agregats(c,2026)['dotation'],'total_attendu':2000,'cloture_sans_forcer':True,'controles':codes(c)}
c.close()

# 4. Un emprunt ne doit pas modifier la répartition du report fiscal.
c = base()
c.execute("INSERT INTO bien(exploitant_id,libelle,date_acquisition,prix_total) VALUES (1,'B','2026-01-01',12000)")
c.commit()
op(c,'loyer',1000,1); op(c,'loyer',1000,2)
immo(c,duree=6,bien=1); immo(c,duree=6,bien=2)
od(c,[('218400',24000,0),('108000',0,24000)])
avant = fiscal._insuffisances_par_bien(c,2026,{1:2000,2:2000})
op(c,'emprunt_recu',10000,1)
apres = fiscal._insuffisances_par_bien(c,2026,{1:2000,2:2000})
assert avant == {1:1000,2:1000} and apres == {1:0,2:1000}
OUT['04_emprunt_ventilation_39c'] = {'poids_avant':avant,'poids_apres':apres,'report_global_inchange':2000,'repartition_avant':fiscal._repartir(2000,avant),'repartition_apres':fiscal._repartir(2000,apres)}
r = fiscal.cloturer(c,2026)
OUT['04_emprunt_ventilation_39c']['suivi_cloture_sans_forcer'] = fiscal.suivi_39c_par_bien(c,2026)
c.close()

# 5. Compensation ALUR automatique / déduction manuelle afférente au bien.
c = base()
op(c,'loyer',10000); op(c,'fonds_travaux_alur',1000)
od(c,[('681120',9500,0),('281840',0,9500)])
r = fiscal._calcul_fiscal(c,2026,fiscal.agregats(c,2026),-3000)
assert r['plafond_effectif'] == 9000 and r['resultat_fiscal'] == -2000
OUT['05_deduction_charges_afferentes'] = {'scenario':'1000 ALUR verse; 3000 travaux entretien finances par fonds anterieur, deduction extra-comptable','plafond_observe':r['plafond_effectif'],'plafond_attendu':7000,'resultat_observe':r['resultat_fiscal'],'resultat_attendu':0,'report_observe':r['suivi_39c']['report_annee'],'report_attendu':2500}
op(c,'maintenance',3000)
alternative = fiscal._calcul_fiscal(c,2026,fiscal.agregats(c,2026),0)
assert alternative['resultat_fiscal'] == 0
OUT['05_deduction_charges_afferentes']['resultat_si_charge_comptable_au_lieu_deduction'] = alternative['resultat_fiscal']
c.close()

# 6. Révision de durée : le nouveau plan est recalculé depuis l'origine.
c = base(); immo(c,vb=12000,duree=20,dms='2021-01-01')
od(c,[('218400',12000,0),('281840',0,6000),('108000',0,6000)],journal='AN')
d = amortissement.dotations_exercice(c,2026,a_comptabiliser=True)
OUT['06_revision_duree'] = {'cout':12000,'cumul_cinq_ans_sur_dix':6000,'nouvelle_duree_totale':20,'duree_residuelle':15,'dotation_observee':sum(x['dotation'] for x in d),'dotation_prospective_attendue':400,'controles':codes(c)}
assert not d
c.close()

# 7. Cession après une dotation intermédiaire : celle-ci est ajoutée au prorata.
c = base(); immo(c)
od(c,[('218400',12000,0),('108000',0,12000)])
od(c,[('681120',300,0),('281840',0,300)],piece='DOTATION-TRIMESTRE',date='2026-03-31')
r = cession.ceder_bien(c,1,'2026-06-30',15000)
OUT['07_cession_dotation_intermediaire'] = {'dotation_totale_observee':fiscal.agregats(c,2026)['dotation'],'dotation_attendue':595.07,'vnc_observee':r['vnc_sortie'],'vnc_attendue':11404.93,'complement_genere':r['dotation_complementaire']}
assert fiscal.agregats(c,2026)['dotation'] == 895.07
c.close()

# 8. Retirer une durée efface la lecture des traces d'exercices précédents.
c = base(); cid = immo(c)
od(c,[('218400',12000,0),('108000',0,12000)])
fiscal.cloturer(c,2026)
avant = liasse.immobilisations_2033c(c,2026)['totaux']
# Même mutation que la route modifier la durée : zéro => non amortissable.
c.execute('UPDATE composant SET duree_annees=NULL,amortissable=0,compte_amort=NULL WHERE id=?',(cid,));c.commit()
apres = liasse.immobilisations_2033c(c,2026)['totaux']
assert avant['amort_fin'] == 1200 and apres['amort_fin'] == 0
OUT['08_historique_duree_zero'] = {'amort_avant':avant['amort_fin'],'amort_apres':apres['amort_fin'],'amort_comptabilise_inchange':1200}
c.close()

# 9. Après vente de A, l'ouverture du compte commun comprend encore A.
c = base()
c.execute("INSERT INTO bien(exploitant_id,libelle,date_acquisition,prix_total) VALUES (1,'B','2025-01-01',12000)")
c.commit()
immo(c,dms='2025-01-01',bien=1); immo(c,dms='2025-01-01',bien=2)
od(c,[('218400',24000,0),('281840',0,2400),('108000',0,21600)],journal='AN')
cession.ceder_bien(c,1,'2026-06-30',15000)
s = fiscal.simuler(c,2026)
g = amortissement.generer_cloture(c,2026)
OUT['09_simulation_apres_cession_compte_partage'] = {'prevision_complement_observe':s['dotation_previsionnelle'],'complement_reel_cloture':g['total'],'complement_attendu_bien_B':1200}
assert s['dotation_previsionnelle'] == 0 and g['total'] == 1200
c.close()

# 10. Vente distincte de mobilier intégralement amorti : PV court terme.
c = base(); immo(c,duree=5,dms='2020-01-01')
od(c,[('218400',12000,0),('281840',0,12000)],journal='AN')
cession.assurer_schema(c);c.commit()
# Vente du mobilier seul, sans lancer la vente de tout le logement.
od(c,[('281840',12000,0),('218400',0,12000)],piece='SORTIE-MOBILIER',date='2026-06-30')
od(c,[('108000',1000,0),('775000',0,1000)],piece='VENTE-MOBILIER',date='2026-06-30')
r = fiscal.simuler(c,2026)
assert r['resultat_fiscal'] == 0
OUT['10_cession_mobilier'] = {'prix_mobilier_seul':1000,'vnc':0,'resultat_fiscal_observe':r['resultat_fiscal'],'pv_court_terme_attendue':1000}
c.close()

print(json.dumps(OUT,ensure_ascii=False,indent=2))
TMP.cleanup()
