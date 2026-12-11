"""Compare les trois exercices privés sans en publier aucune valeur.
Seuls les chemins des champs différents sont imprimés. Bases effacées à la sortie.
Argument : racine du paquet 8.53.1 extrait de Git.
"""
import sys,subprocess,pickle,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];CURRENT=ROOT/'compta_lmnp'
code=r'''
import sys,tempfile,sqlite3,importlib.util,pickle
from pathlib import Path
sys.path[:0]=[sys.argv[1]+'/modules',sys.argv[1]]
import init_db,fiscal,rejeu_fec,liasse
spec=importlib.util.spec_from_file_location('or_audit',sys.argv[2]+'/tests/test_or_liasses_reelles.py')
t=importlib.util.module_from_spec(spec);spec.loader.exec_module(t)
with tempfile.TemporaryDirectory(prefix='audit-v-prive-') as d:
 class Factory:
  def mktemp(self,name):
   p=Path(d)/name;p.mkdir();return p
 t.resultats.__wrapped__(Factory())
 c=sqlite3.connect(str(Path(d)/'or/chaine.db'))
 result={a:liasse.generer(c,a) for a in (2023,2024,2025)}
 c.close()
 sys.stdout.buffer.write(pickle.dumps(result))
'''
def lire(paquet):
 r=subprocess.run([sys.executable,'-c',code,str(paquet),str(CURRENT)],capture_output=True)
 if r.returncode:raise RuntimeError('Échec de comparaison privée ; sortie non publiée pour éviter toute donnée personnelle.')
 return pickle.loads(r.stdout)
a,b=lire(Path(sys.argv[1])),lire(CURRENT)
def diff(a,b,path=''):
 if isinstance(a,dict) and isinstance(b,dict):
  out=[]
  for k in sorted(set(a)|set(b),key=str):
   if k not in a or k not in b:out.append(path+'.'+str(k)+' [champ ajouté/retiré]')
   else:out+=diff(a[k],b[k],path+'.'+str(k))
  return out
 if isinstance(a,(tuple,list)) and isinstance(b,(tuple,list)):
  if len(a)!=len(b):return [path+' [longueur différente]']
  return sum((diff(x,y,path+f'[{i}]') for i,(x,y) in enumerate(zip(a,b))),[])
 return [] if a==b else [path]
for annee in a:
 d=diff(a[annee],b[annee]);print(json.dumps(dict(exercice=annee,differences=d),ensure_ascii=False))
