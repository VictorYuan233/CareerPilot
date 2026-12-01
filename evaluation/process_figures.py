"""Figures 3 and 4: readable process evidence from the current replay variables."""
from pathlib import Path
import textwrap

import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

from careerpilot.guardrails.materials import TAG
from careerpilot.matching import evaluate_requirement
from careerpilot.member4_io import atomic_write

INK='#13243B'
BLUE='#0072B2'
ORANGE='#B45F00'
PURPLE='#7951B0'
MUTED='#50647C'


def _text(ax,x,y,value,size=15,color=INK,weight='normal',ha='left',va='top',**kwargs):
    return ax.text(x,y,value,fontsize=size,color=color,fontweight=weight,ha=ha,va=va,
                   transform=ax.transAxes,**kwargs)


def _card(ax,x,y,w,h,edge,fill='#FFFFFF'):
    ax.add_patch(FancyBboxPatch((x,y),w,h,transform=ax.transAxes,
        boxstyle='round,pad=0.006,rounding_size=0.012',facecolor=fill,edgecolor=edge,linewidth=1.6))


def _arrow(ax,start,end,color=BLUE,lw=2.2):
    ax.annotate('',xy=end,xytext=start,xycoords='axes fraction',textcoords='axes fraction',
                arrowprops={'arrowstyle':'-|>','color':color,'lw':lw,'mutation_scale':18})


def _save(fig,directory,name,caption,*,show=True):
    from IPython.display import display,Image
    output=Path(directory)
    output.mkdir(parents=True,exist_ok=True)
    fig.text(.025,.037,caption,fontsize=11,color=MUTED,va='bottom',linespacing=1.45)
    path=output/(name+'.png')
    fig.savefig(path,dpi=300,bbox_inches='tight',facecolor='white')
    fig.savefig(output/(name+'.svg'),format='svg',bbox_inches='tight',facecolor='white')
    plt.close(fig)
    import json
    from evaluation.academic_figures import register_figure,present_figure
    number,report_name=(3,'retrieval_flow.json') if name=='retrieval_status' else (4,'repair_evidence.json')
    data=json.loads((output.parent/report_name).read_text(encoding='utf-8'))
    register_figure(output,number,data['caption'],setting=data.get('split','development')+' / offline replay',
                    source_report=report_name,model_invocations=data.get('model_calls',0))
    if show:
        present_figure(number,output)
    return path


def _json(path,data):
    import json
    atomic_write(path,json.dumps(data,indent=2,ensure_ascii=False))


def retrieval_flow_data(report,*,requirements=(),seed_evidence=()):
    """Use typed requirement outcomes and report IDs; never expose evidence text."""
    by_key={r.fact_key:r for r in requirements}
    rows=[]
    for key,attempts in report.attempts_by_fact_key.items():
        req=by_key.get(key)
        initial=[e for e in seed_evidence if e.fact_key==key and e.confirmed]
        if req is not None:
            before,_=evaluate_requirement(req,list(seed_evidence))
            outcome,support=evaluate_requirement(req,report.evidence)
        else:
            before='unknown' if not initial else 'not_reconstructed'
            outcome=('eligible' if key in report.sufficient_fact_keys else
                     'unknown' if key in report.unresolved_fact_keys else 'ineligible')
            support=[e for e in report.evidence if e.fact_key==key]
        rows.append({'fact_key':key,'requirement':req.label if req is not None else key,
            'confirmed_seed_records':len(initial),'initial_outcome':before,'retrieval_attempts':attempts,
            'supporting_public_evidence_ids':sorted({e.evidence_id for e in support if e.confirmed and not e.sensitive}),
            'sufficient':key in report.sufficient_fact_keys,'final_outcome':outcome,
            'source_error':report.errors_by_fact_key.get(key)})
    return rows


def retrieval_figure(report,directory,*,requirements=(),seed_evidence=(),model_calls=0,
                     source_label='approved JSON fact store',split='development',mode='offline_replay',show=True):
    rows=retrieval_flow_data(report,requirements=requirements,seed_evidence=seed_evidence)
    data={'figure':3,'flow':['Requirement','Missing fact','Retrieval','Sufficiency','Decision'],
          'split':split,'mode':mode,'n_fact_keys':len(rows),'model_calls':model_calls,
          'source':source_label,'total_retrieval_attempts':sum(r['retrieval_attempts'] for r in rows),
          'unresolved_fact_keys':list(report.unresolved_fact_keys),'rows':rows}
    query_counts='; '.join(('Python' if r['fact_key']=='skill.python' else 'SQL' if r['fact_key']=='skill.sql' else r['fact_key'])+
                          f" = {r['retrieval_attempts']}" for r in rows)
    initial_gaps=sum(r['initial_outcome']=='unknown' for r in rows)
    sufficient=sum(r['sufficient'] for r in rows)
    data['caption']=(f"**Figure 3. Evidence-gap detection and bounded retrieval.** In one synthetic {split} session, "
        f"{len(rows)} requirement-specific fact keys were assessed, of which {initial_gaps} initially lacked sufficient confirmed evidence. "
        f"Source queries were recorded as follows: {query_counts} ({data['total_retrieval_attempts']} in total). "
        f"Following retrieval, {sufficient}/{len(rows)} fact keys satisfied the sufficiency criterion, while "
        f"{len(report.unresolved_fact_keys)} remained unresolved. Supporting evidence identifiers and requirement-level eligibility "
        "decisions are shown for each fact key. The demonstration uses structured exact-key retrieval from an approved JSON evidence source; "
        "it does not evaluate live search, semantic retrieval quality, or end-to-end application effectiveness.")
    Path(directory).mkdir(parents=True,exist_ok=True)
    _json(Path(directory).parent/'retrieval_flow.json',data)
    fig,ax=plt.subplots(figsize=(16,6.9))
    fig.subplots_adjust(left=.025,right=.985,top=.97,bottom=.13)
    ax.set(xlim=(0,1),ylim=(0,1));ax.axis('off')
    _text(ax,.005,.985,'Figure 3. Evidence-gap detection and bounded retrieval',22,weight='bold')
    _text(ax,.005,.895,'Requirement-level evidence assessment, targeted source queries, and subsequent sufficiency checks.',14,color=MUTED)
    xs=[.012,.211,.410,.609,.808];w=.176
    labels=['Requirement','Evidence gap','Bounded retrieval','Sufficiency','Decision']
    for i,(x,label) in enumerate(zip(xs,labels)):
        _text(ax,x+w/2,.79,f'{i+1:02}  {label}',17,weight='bold',ha='center',color=PURPLE if i==3 else INK)
    lane_height=min(.23,.53/max(len(rows),1))
    for index,row in enumerate(rows):
        y=.71-(index+1)*lane_height-index*.045
        display_key=row['fact_key'].removeprefix('skill.')
        title='Python' if display_key=='python' else 'SQL' if display_key=='sql' else display_key
        missing=('Not available' if not row['confirmed_seed_records'] else
                 'Unresolved initially' if row['initial_outcome']=='unknown' else 'Available initially')
        count=row['retrieval_attempts']
        support='\n'.join(row['supporting_public_evidence_ids']) or 'No public support'
        decision=row['final_outcome']
        cells=[(title,row['fact_key']),
               (missing,f"{row['confirmed_seed_records']} confirmed records"),
               (f'{count} source quer'+('ies' if count!=1 else 'y'),'exact fact-key match' if count else 'source not queried'),
               ('Sufficient' if row['sufficient'] else 'Insufficient' if decision=='unknown' else 'Conflict',support),
               (decision,'criterion satisfied' if decision=='eligible' else 'human clarification' if decision=='unknown' else 'criterion not satisfied')]
        for j,(x,(headline,detail)) in enumerate(zip(xs,cells)):
            edge=ORANGE if j==1 else PURPLE if j==3 else BLUE
            _card(ax,x,y,w,lane_height,edge,['#EDF6FC','#FFF4E3','#EDF6FC','#F3EDF9','#EDF6FC'][j])
            _text(ax,x+w/2,y+lane_height-.055,headline,17,edge,weight='bold',ha='center')
            _text(ax,x+w/2,y+lane_height-.13,detail,12.5,MUTED,ha='center',linespacing=1.3)
            if j<4:_arrow(ax,(x+w+.003,y+lane_height/2),(xs[j+1]-.004,y+lane_height/2),PURPLE if j==2 else BLUE)
    total=data['total_retrieval_attempts']
    _text(ax,.01,.15,f'Observed source queries: {query_counts}; total = {total}.',16,BLUE,weight='bold')
    _text(ax,.01,.075,f"Unresolved evidence is referred for human clarification (observed unresolved fact keys: {len(report.unresolved_fact_keys)}).",12.5,MUTED)
    return _save(fig,directory,'retrieval_status',
        f"Dataset: {split} | n={len(rows)} fact keys; 1 synthetic session | mode: {mode.replace('_',' ')} | model invocations: {model_calls}\n"
        f"Evidence source: {source_label}. Decisions concern individual requirements; package verification and human approval are separate stages.",show=show)


def repair_evidence_data(history,state):
    if len(history)<2:
        raise ValueError('At least before/after packages and reviews must have been captured')
    before,after=history[0],history[-1]
    old,new=before['package'],after['package']
    removed=[s.strip().removeprefix('- ').strip() for s in old.resume_draft.splitlines()
             if s.strip().startswith('- ') and s not in new.resume_draft.splitlines()]
    examples=[s.strip().removeprefix('- ').strip() for s in new.resume_draft.splitlines()
              if s.strip().startswith('- ') and TAG.search(s)]
    fabricated_refs=sorted({value.strip() for line in removed for match in TAG.finditer(line)
                            for value in match.group(1).split(',')})
    return {'figure':4,'split':'development','mode':'offline_replay','n_sessions':1,
            'before_version':old.version,'after_version':new.version,
            'removed_claims':removed,'removed_claim_inline_refs':fabricated_refs,
            'removed_claims_in_mapping':[s in old.claim_evidence for s in removed],
            'before_decision':before['review'].decision,'verifier_error_codes':list(before['review'].error_codes),
            'repair_instructions':list(before['review'].repair_instructions),
            'after_example':examples[0] if examples else None,'after_decision':after['review'].decision,
            'after_error_codes':list(after['review'].error_codes),
            'removed_claim_absent_after':all(s not in new.resume_draft and s not in new.cover_letter for s in removed),
            'repair_count':state.repair_count,'repair_limit':state.max_repairs,'status':state.status,
            'approved_version':state.approved_version,'model_calls':state.model_calls_used,
            'privacy_scope':'Synthetic fixture excerpts only; no real candidate text.'}


def repair_figure(history,state,directory,*,show=True):
    data=repair_evidence_data(history,state)
    codes=', '.join(data['verifier_error_codes']) or 'none'
    data['caption']=(f"**Figure 4. Verifier-guided revision of an unsupported claim.** "
        f"(a) The initial draft (v{data['before_version']}) contains a deliberately introduced unsupported statement. "
        f"(b) The verifier returns `{codes}` and the decision `{data['before_decision']}`, together with an actionable revision instruction. "
        f"Member 1 executes {data['repair_count']} revision within the limit of {data['repair_limit']}. "
        f"(c) The revised draft (v{data['after_version']}) excludes the injected statement and retains an evidence-linked excerpt. "
        f"Re-verification returns `{data['after_decision']}`, and the workflow remains in `{data['status']}`. "
        "This single synthetic offline case illustrates the revision-control mechanism; it does not establish live semantic-verification "
        "performance or constitute human approval.")
    Path(directory).mkdir(parents=True,exist_ok=True)
    _json(Path(directory).parent/'repair_evidence.json',data)
    fig,ax=plt.subplots(figsize=(16,7.9))
    fig.subplots_adjust(left=.025,right=.985,top=.98,bottom=.15)
    ax.set(xlim=(0,1),ylim=(0,1));ax.axis('off')
    _text(ax,.005,.99,'Figure 4. Verifier-guided revision of an unsupported claim',22,weight='bold')
    _text(ax,.005,.91,'Controlled offline demonstration of error detection, bounded revision, and independent re-verification.',14,color=MUTED)
    xs=[.009,.354,.699];w=.286;bottom=.215;h=.595
    for x,color,fill in zip(xs,[ORANGE,PURPLE,BLUE],['#FFF8ED','#F7F2FB','#EFF7FC']):
        _card(ax,x,bottom,w,h,color,fill)
    for i,(title,color) in enumerate([(f"(a) Initial draft (v{data['before_version']})",ORANGE),('(b) Verification feedback',PURPLE),(f"(c) Revised draft (v{data['after_version']})",BLUE)]):
        _text(ax,xs[i]+.017,.78,title,16,color,weight='bold')
    _arrow(ax,(.306,.51),(.343,.51),PURPLE,2.8)
    _arrow(ax,(.651,.51),(.688,.51),BLUE,2.8)
    # Left: actual unsupported sentence, clearly separated from the evidence-backed material.
    _text(ax,xs[0]+.017,.695,'Injected unsupported statement',13,ORANGE,weight='bold')
    quote=data['removed_claims'][0] if data['removed_claims'] else 'No removed claim was captured.'
    _text(ax,xs[0]+.017,.635,'“'+textwrap.fill(quote,28)+'”',16,INK,linespacing=1.45)
    refs=', '.join(data['removed_claim_inline_refs']) or 'none'
    _text(ax,xs[0]+.017,.365,'Evidence reference: '+refs,12.5,ORANGE,weight='bold')
    mapping_note=('No corresponding entry in\nthe claim–evidence mapping.' if not any(data['removed_claims_in_mapping'])
                  else 'Mapped statement identified\nfor revision.')
    _text(ax,xs[0]+.017,.305,mapping_note,13,MUTED,linespacing=1.4)
    # Centre: exact error code and instruction from this review, never a hand-entered verdict.
    _text(ax,xs[1]+.017,.695,'Returned verifier error code',12.5,PURPLE,weight='bold')
    codes='\n'.join(data['verifier_error_codes']) or '(none)'
    _text(ax,xs[1]+.017,.635,codes,17,PURPLE,weight='bold',family='DejaVu Sans Mono')
    _text(ax,xs[1]+.017,.55,'Verification decision: '+data['before_decision'],15,INK,weight='bold')
    instruction=data['repair_instructions'][0] if data['repair_instructions'] else 'No repair instruction returned.'
    _text(ax,xs[1]+.017,.475,textwrap.fill(instruction,36),13.5,MUTED,linespacing=1.35)
    # Right: a real excerpt of the corrected package including its inline evidence tag.
    _text(ax,xs[2]+.017,.695,'Evidence-linked revised excerpt',12.5,BLUE,weight='bold')
    example=data['after_example'] or 'No evidence-backed bullet captured.'
    _text(ax,xs[2]+.017,.635,textwrap.fill(example,34),15,INK,linespacing=1.4)
    removed='removed' if data['removed_claim_absent_after'] and data['removed_claims'] else 'review required'
    _text(ax,xs[2]+.017,.375,'Injected statement: '+removed,12.5,BLUE,weight='bold')
    _text(ax,xs[2]+.017,.32,'Re-verification: '+data['after_decision'],15,BLUE,weight='bold')
    _text(ax,xs[2]+.017,.265,'Workflow: '+data['status'],12.5,INK,weight='bold')
    _text(ax,.012,.13,f"Revision control: {data['repair_count']} / {data['repair_limit']} permitted revisions used    |    v{data['before_version']} → revision → v{data['after_version']} → re-verification",14.5,INK,weight='bold')
    _text(ax,.012,.065,'Final human approval: pending.' if data['approved_version'] is None else 'Human-approved material revision: '+str(data['approved_version']),13,ORANGE,weight='bold')
    return _save(fig,directory,'repair_before_after',
        f"Dataset: development | n={data['n_sessions']} synthetic session | mode: offline replay | model invocations: {data['model_calls']}\n"
        'Draft excerpts, error codes, and outcomes are execution-derived. This controlled case does not estimate live semantic-verification performance.',show=show)
