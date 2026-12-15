"""Covid-03 / Phase II Step 19A: deterministic historical VDGEI sensitivity.
No evidence regrading, new clinical claims, or Phase1 writes.
"""
from pathlib import Path
from datetime import datetime, timezone
from itertools import product
import hashlib, io, json, zipfile, traceback
import numpy as np
import pandas as pd

SOURCES={
 '17A':('Step17A_Drug_Target_Evidence_Audit','20261215T062546_397779Z','Step17A_review_bundle.zip','9ef6a174913daf913726cf458afefcb59f3ac5e8647720e81c0b16b68e1c1947'),
 '18C':('Step18C_LINCS_Transcriptional_Reversal','20261215T065236_394125Z','Step18C_review_bundle.zip','841a598d792e6edbc86d3db5e292453992df6a97ef3848067c829c9539984d07')}
COMP=['G /40','D /25','H /15','I /10','R /10']
MAX=np.array([40,25,15,10,10],float)
EXPECTED=[76,73,68,55,50,48]
POLICY={
 'scope':'Six frozen historical VDGEI candidates only; original evidence grades and scores unchanged.',
 'weight_grid':'All 3^5 combinations of component multipliers 0.75, 1, 1.25, with positive maxima renormalized to total 100. Cross with deduction multipliers 0.5, 1, 1.5 (729 scenarios).',
 'ablation':'Omit one component at a time; rescale remaining component maxima to 100 and cross with the same deduction multipliers (15 separate scenarios).',
 'score':'clip(sum(component_score * normalized_component_multiplier) + original_signed_deduction * deduction_multiplier, 0, 100). Tier A >=80; B >=70 and <80; C <70. No integer rounding before tier assignment; round to 10 decimals for numerical tie handling.',
 'rank':'Competition rank: 1 + number of strictly greater scores; top ties identified separately. Original ranks preserved in evidence table.',
 'interpretation':'Scenario fractions are descriptive robustness measures, not probabilities or confidence intervals. Grid is a post-hoc sensitivity design, not clinical calibration. No search for favorable weights. Shared targets, evidence dependencies and possible evidence grading errors are not resolved.',
 'external_evidence':'External network evidence and LINCS reversal are presented separately, not used to regrade or add points. Missing LINCS data stay missing.'}

def need(ok,msg):
 if not ok: raise ValueError(msg)
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
 return h.hexdigest()
def readcsv(z,n): return pd.read_csv(io.BytesIO(z.read(n)),keep_default_na=False)
def verify(p,digest):
 need(sha(p)==digest,'Hash mismatch: '+str(p))
 with zipfile.ZipFile(p) as z:
  need(z.testzip() is None,'Corrupt ZIP: '+str(p))
  for r in readcsv(z,'output_manifest.csv').itertuples():
   b=z.read(r.file);need(len(b)==r.bytes and hashlib.sha256(b).hexdigest()==r.sha256,'Manifest mismatch '+r.file)
def dump(p,obj): p.write_text(json.dumps(obj,indent=2,allow_nan=False),encoding='utf-8')
def tier(s): return np.where(s>=80,'A',np.where(s>=70,'B','C'))
def analyze(paths):
 for k,p in paths.items():verify(p,SOURCES[k][3])
 with zipfile.ZipFile(paths['17A']) as z:f=readcsv(z,'final_6_candidate_audit.csv')
 with zipfile.ZipFile(paths['18C']) as z:r=readcsv(z,'drug_reversal_summary.csv')
 f=f.sort_values('Rank').reset_index(drop=True)
 need(len(f)==6 and f.Rank.tolist()==list(range(1,7)) and f['Candidate drug / product'].is_unique,'Candidate identity or rank mismatch')
 need(f.VDGEI.tolist()==EXPECTED,'Historical scores mismatch')
 x=f[COMP].to_numpy(float);d=f.Deduction.to_numpy(float)
 need(np.isfinite(x).all() and (x>=0).all() and (x<=MAX).all() and np.isfinite(d).all() and (d<=0).all(),'Invalid rubric values')
 orig=np.clip(x.sum(1)+d,0,100);need(np.array_equal(orig,f.VDGEI) and np.array_equal(tier(orig),f.Tier),'Historical score/tier mismatch')
 scenarios=[]; rows=[]
 def add(family,multipliers,penalty,omitted=''):
  a=np.array(multipliers,float);w=a*100/(a@MAX);scores=np.round(np.clip(x@w+d*penalty,0,100),10)
  ranks=1+(scores[None,:]>scores[:,None]).sum(1);top=int((ranks==1).sum());sid=f's{len(scenarios)+1:04d}'
  base=family=='weight_grid' and np.array_equal(a,np.ones(5)) and penalty==1
  scenarios.append(dict(scenario_id=sid,family=family,omitted=omitted,deduction_multiplier=penalty,is_original=int(base),**{f'multiplier_{c[0]}':float(v) for c,v in zip(COMP,a)},**{f'weight_max_{c[0]}':float(v) for c,v in zip(COMP,w*MAX)}))
  if base:need(np.array_equal(scores,orig) and np.array_equal(ranks,f.Rank),'Baseline scenario mismatch')
  for i,s in enumerate(scores):rows.append(dict(scenario_id=sid,family=family,candidate=f.loc[i,'Candidate drug / product'],target=f.loc[i,'Target gene'],score=float(s),tier=str(tier(s)),rank=int(ranks[i]),top_tied=int(ranks[i]==1 and top>1),sole_top=int(ranks[i]==1 and top==1),original_rank=int(f.loc[i,'Rank']),original_tier=f.loc[i,'Tier']))
 for a in product([.75,1,1.25],repeat=5):
  for p in [.5,1,1.5]:add('weight_grid',a,p)
 for i,c in enumerate(COMP):
  a=np.ones(5);a[i]=0
  for p in [.5,1,1.5]:add('leave_one_out',a,p,c[0])
 sc=pd.DataFrame(scenarios); ev=pd.DataFrame(rows)
 need(len(sc)==744 and len(ev)==4464 and not ev.duplicated(['scenario_id','candidate']).any() and sc.is_original.sum()==1,'Scenario QC failed')
 summaries=[]
 for (fam,c),g in ev.groupby(['family','candidate'],sort=False):
  summaries.append(dict(family=fam,candidate=c,scenarios=len(g),score_min=float(g.score.min()),score_median=float(g.score.median()),score_max=float(g.score.max()),rank_best=int(g['rank'].min()),rank_worst=int(g['rank'].max()),rank1_count=int(g['rank'].eq(1).sum()),sole_rank1_count=int(g.sole_top.sum()),rank1_tied_count=int(g.top_tied.sum()),original_rank_retained_count=int(g['rank'].eq(g.original_rank).sum()),original_tier_retained_count=int(g.tier.eq(g.original_tier).sum()),tier_A_count=int(g.tier.eq('A').sum()),tier_B_count=int(g.tier.eq('B').sum()),tier_C_count=int(g.tier.eq('C').sum())))
 sm=pd.DataFrame(summaries)
 # Pairwise ordering for grid; ties are not counted as either win.
 wide=ev[ev.family.eq('weight_grid')].pivot(index='scenario_id',columns='candidate',values='score');pairs=[]
 for i,a in enumerate(f['Candidate drug / product']):
  for b in f['Candidate drug / product'].iloc[i+1:]:
   delta=wide[a]-wide[b];pairs.append(dict(candidate_a=a,candidate_b=b,scenarios=len(delta),a_higher=int((delta>0).sum()),tie=int((delta==0).sum()),b_higher=int((delta<0).sum())))
 # Integrate evidence separately, with explicit missingness.
 q=r[r.subset.eq('common')].copy();need(len(q)==9 and not q.duplicated(['candidate','contrast']).any(),'Reversal summary mismatch')
 need(set(q.candidate)=={'Doxycycline','Sildenafil','Moclobemide'} and set(q.contrast)=={'COV_vs_H','P_vs_H','COV_vs_P'},'Unexpected reversal identities')
 need(q.genes.eq(936).all() and q.cell_lines.eq(7).all(),'Unexpected LINCS coverage')
 q=q.pivot(index='candidate',columns='contrast',values='median_cell_reversal').rename(columns=lambda c:'LINCS_'+c+'_median_reversal').reset_index()
 evidence=f.merge(q,left_on='Candidate drug / product',right_on='candidate',how='left',validate='one_to_one').drop(columns='candidate')
 evidence['LINCS_status']=np.where(evidence['LINCS_COV_vs_H_median_reversal'].notna(),'DESCRIPTIVE_LANDMARK_REVERSAL','NO_MATCHED_PHASE_II_SIGNATURE')
 need(evidence['LINCS_COV_vs_H_median_reversal'].notna().sum()==3,'Evidence join mismatch')
 return sc,ev,sm,pd.DataFrame(pairs),evidence

def run(root,paths):
 out=root/'Results'/'Step19A_VDGEI_Weight_Sensitivity'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ');out.mkdir(parents=True,exist_ok=False)
 s={'step':'P2-Step19A','status':'BLOCKED_OR_ERROR','script_sha256':sha(Path(__file__)),'errors':[]}
 dump(out/'analysis_policy.json',POLICY)
 try:
  sc,ev,sm,pairs,evidence=analyze(paths)
  for n,t in [('weight_scenarios.csv',sc),('candidate_scenario_scores.csv',ev),('candidate_robustness_summary.csv',sm),('pairwise_rank_sensitivity.csv',pairs),('candidate_evidence_separate.csv',evidence)]:t.to_csv(out/n,index=False,encoding='utf-8-sig')
  s.update(status='VDGEI_SENSITIVITY_COMPLETE_REVIEW_REQUIRED',sources={k:sha(p) for k,p in paths.items()},weight_grid_scenarios=729,leave_one_out_scenarios=15,candidate_evaluations=len(ev),historical_scores_unchanged=True,grid_summary=sm[sm.family.eq('weight_grid')].to_dict('records'))
 except Exception as exc:
  s['errors'].append(str(exc));(out/'traceback.txt').write_text(traceback.format_exc(),encoding='utf-8')
 dump(out/'step19a_summary.json',s)
 pd.DataFrame([{'file':p.name,'bytes':p.stat().st_size,'sha256':sha(p)} for p in sorted(out.iterdir()) if p.is_file()]).to_csv(out/'output_manifest.csv',index=False)
 bundle=out/'Step19A_review_bundle.zip'
 with zipfile.ZipFile(bundle,'w',compression=zipfile.ZIP_DEFLATED) as z:
  for p in sorted(out.iterdir()):
   if p.is_file() and p!=bundle:z.write(p,p.name)
 print('\n=== PHASE II / STEP 19A ===');print('Status:',s['status']);print('Grid:',s.get('weight_grid_scenarios'),'| Ablation:',s.get('leave_one_out_scenarios'),'| Evaluations:',s.get('candidate_evaluations'))
 for r in s.get('grid_summary',[]):print(r['candidate'],'| rank range:',r['rank_best'],r['rank_worst'],'| rank1:',r['rank1_count'],'| tiers A/B/C:',r['tier_A_count'],r['tier_B_count'],r['tier_C_count'])
 if s['errors']:print('Error:',s['errors'][0])
 print('Upload:',bundle);print('Historical scores unchanged. No clinical calibration or Phase1 access.')
 return s

if __name__=='__main__':
 root=Path(__file__).resolve().parents[1]
 paths={k:root/'Results'/folder/stamp/name for k,(folder,stamp,name,_) in SOURCES.items()}
 run(root,paths)
