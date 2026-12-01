"""Presentation and evidence export helpers; never infer a run from source existence."""
from pathlib import Path
import csv
import hashlib
from html import escape
import json
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
import zipfile

import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
import numpy as np

COLORS = ['#0072B2', '#E69F00', '#8B5FBF']
plt.rcParams.update({'font.size': 11, 'axes.titlesize': 13, 'axes.labelsize': 11})


def html_table(rows):
    rows=list(rows)
    fields=list(dict.fromkeys(k for row in rows for k in row))
    return "<div style='overflow-x:auto'><table style='border-collapse:collapse;font:14px system-ui'><thead><tr>"+''.join('<th style="padding:8px;border:1px solid #cbd5e1">'+escape(str(k))+'</th>' for k in fields)+"</tr></thead><tbody>"+''.join('<tr>'+''.join('<td style="padding:8px;border:1px solid #cbd5e1">'+escape(str(row.get(k,'')))+'</td>' for k in fields)+'</tr>' for row in rows)+"</tbody></table></div>"


def table(rows):
    from IPython.display import display, HTML
    display(HTML(html_table(rows)))
    return rows


def save_json(path, data):
    from careerpilot.member4_io import atomic_write
    atomic_write(path, json.dumps(data, indent=2, ensure_ascii=False))


def run_tests(repo, directory, label, paths=(), env=None):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    xml = directory / (label + '.xml')
    started = time.perf_counter()
    run = subprocess.run([sys.executable, '-m', 'pytest', '-q', '-rs', '--junitxml='+str(xml), *map(str, paths)],
                         cwd=repo, capture_output=True, text=True, env=env, timeout=240)
    # Failure details stay private; public reports contain counts and skip categories only.
    (directory/(label+'.log')).write_text(run.stdout+'\n'+run.stderr, encoding='utf-8')
    nodes = list(ET.parse(xml).getroot().iter('testcase')) if xml.exists() else []
    skipped = sum(n.find('skipped') is not None for n in nodes)
    failed = sum(n.find('failure') is not None or n.find('error') is not None for n in nodes)
    skip_categories = {}
    for node in nodes:
        skip = node.find('skipped')
        if skip is not None:
            message = skip.get('message', '')
            kind = ('asyncio_bridge_disabled' if 'ASYNCIO' in message else
                    'optional_google_adk_unavailable' if 'google.adk' in message else 'other_optional_test')
            skip_categories[kind] = skip_categories.get(kind, 0) + 1
    summary = {'suite': label, 'total': len(nodes), 'passed': len(nodes)-skipped-failed,
               'failed': failed, 'skipped': skipped, 'returncode': run.returncode,
               'duration_seconds': round(time.perf_counter()-started, 3), 'skip_categories': skip_categories,
               'count_basis': 'JUnit testcase records; pytest subtests are not additional test functions'}
    save_json(directory/(label+'_summary.json'), summary)
    table([{k:v for k,v in summary.items() if not isinstance(v,dict)}])
    if run.returncode:
        raise AssertionError(label+' failed; inspect private test log before continuing')
    return summary


def save_figure(fig, directory, name, caption, show=True):
    from IPython.display import display, Image
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    fig.text(.02, .015, caption, fontsize=10, va='bottom', wrap=True)
    fig.tight_layout(rect=(0, .13, 1, 1))
    path = directory/(name+'.png')
    fig.savefig(path, dpi=180, bbox_inches='tight')
    plt.close(fig)
    if show:
        display(Image(filename=str(path)))
    return path


def architecture(directory, show=True):
    """Copy the user-reference redesigns; keep exported figures identical to attachments."""
    import shutil
    from IPython.display import display, Image
    root=Path(__file__).resolve().parents[1]/'docs/figures'
    output=Path(directory)
    output.mkdir(parents=True,exist_ok=True)
    paths=[]
    for name in ['overall_architecture.png','shielded_rl_architecture.png']:
        source=root/name
        if not source.is_file():
            raise FileNotFoundError('Architecture asset missing; run notebook materialization or extract the complete source package: '+name)
        target=output/name
        if source.resolve()!=target.resolve():
            shutil.copyfile(source,target)
        if show:
            display(Image(filename=str(target)))
        paths.append(target)
    from evaluation.academic_figures import register_architecture
    register_architecture(output)
    return paths


def retrieval_figure(report,directory,**kwargs):
    from evaluation.process_figures import retrieval_figure as render
    return render(report,directory,**kwargs)


def repair_figure(history,state,directory,**kwargs):
    from evaluation.process_figures import repair_figure as render
    return render(history,state,directory,**kwargs)


def bonus_rows(data):
    retrieval=data.get('retrieval') or {};trace=data.get('observability') or {};evaluation=data.get('evaluation') or {};rl=data.get('rl') or {};mcp=data.get('mcp') or {};live=data.get('live') or {}
    def row(name,ran,mode,evidence,limitation,implemented=True):
        return {'Bonus':name,'Implementation':'Member 4 adapter' if implemented else 'None','Run evidence':evidence,
                'Mode':mode,'Status':('demonstrated' if ran else 'implemented_not_run') if implemented else 'not_implemented','Limitation':limitation}
    return [row('Agentic RAG',sum(retrieval.get('attempts_by_fact_key',{}).values())>0,'offline replay','retrieval_summary.json','Structured fact-key lookup, no vector database'),
            row('Observability',trace.get('events',0)>0,'offline','observability/session_trace_summary.json','Operation durations exclude human wait'),
            row('Evaluation',bool(evaluation.get('summaries')),'author_challenge / offline','bonus_offline/comparison_summary.json','Review-level; no team-held-out'),
            row('Advanced guardrails',bool(evaluation.get('cases_per_variant')),'author_challenge / offline','bonus_offline/comparison.csv','Author-visible synthetic cases'),
            row('RL simulator',bool(rl.get('training_episodes')),'simulation','learning/learning_simulation.json','Synthetic reward, no human approval'),
            row('RL real-policy update',bool(data.get('rl_real_update')),'offline/live consent','rl_real_update.json' if data.get('rl_real_update') else 'No approved update','Requires separate action and outcome approval'),
            row('Live semantic review',bool(live.get('observations')),'live development','live_development_observations.json','Two cases; no accuracy percentage'),
            row('Live workflow',bool(data.get('live_workflow')),'live','live_workflow/session_trace_summary.json','Synthetic fixture; package approval separate'),
            row('MCP',any(c.get('status')=='success' for c in mcp.get('tool_calls',[])),'stdio protocol','mcp_transport.json' if mcp else 'No protocol run','Requires actual successful tool call'),
            row('A2A',False,'none','not implemented','No A2A protocol implementation',False)]


def dashboard(data,directory,*,show=True):
    directory=Path(directory);rows=bonus_rows(data)
    manifest={'schema_version':1,'notebook_version':'current','evidence':data,'bonuses':rows}
    save_json(directory/'bonus_evidence_manifest.json',manifest)
    body=html_table(rows)
    html="<!doctype html><meta charset='utf-8'><title>CareerPilot execution evidence</title><style>body{font:15px system-ui;margin:24px;color:#162536}table{border-collapse:collapse;width:100%}td,th{padding:10px;border:1px solid #ccd5df;text-align:left}th{background:#e4eef8}img{max-width:100%}figcaption{line-height:1.6}</style><h1>CareerPilot: evidence from the current execution</h1><p>Statuses require recorded execution evidence. Synthetic development, author-visible challenges, simulation, and live observations retain distinct interpretation limits.</p>"+body
    registry=directory/'figure_manifest.json'
    if registry.is_file():
        entries=json.loads(registry.read_text(encoding='utf-8'))['figures'].values()
        for entry in sorted(entries,key=lambda item:item['number']):
            html+="<figure><img src='figures/"+escape(entry['file'])+"' alt='"+escape(entry['title'])+"'><figcaption>"+escape(entry['caption'])+"</figcaption></figure>"
    (directory/'bonus_evidence_dashboard.html').write_text(html,encoding='utf-8')
    if show:
        from IPython.display import display,HTML
        display(HTML(body))
    return manifest


def export_zip(repo,report_dir,written,base_commit):
    repo=Path(repo);report_dir=Path(report_dir)
    if (repo/'.git').exists():
        tracked=subprocess.check_output(['git','-C',str(repo),'ls-tree','-r','--name-only',base_commit],text=True).splitlines()
    else:
        source_manifest=json.loads((repo/'team_source_manifest.json').read_text(encoding='utf-8'))
        if source_manifest['base_commit'] != base_commit:
            raise ValueError('wrong_source_baseline')
        tracked=list(source_manifest['files'])
    # Public code + synthetic fixture baseline only. Never traverse local-data for sources.
    base=[p for p in tracked if p.startswith(('careerpilot/','tests/','data/','docs/')) or p in {'requirements.txt','requirements-live.txt','requirements-demo.txt','README.md','.gitignore'}]
    sources=list(dict.fromkeys(base+list(written)))
    allowed_names={'environment.json','member4_source_manifest.json','bonus_evidence_manifest.json','bonus_evidence_dashboard.html',
                   'member4_test_report.md','figure_captions.md','figure_manifest.json','retrieval_summary.json','retrieval_flow.json','repair_summary.json','repair_evidence.json','test_summary.json','live_development_observations.json','mcp_transport.json','rl_real_update.json','handoff.md'}
    allowed_prefixes={'figures','bonus_offline','observability','learning','live_bonus','live_workflow'}
    report_files=[p for p in report_dir.rglob('*') if p.is_file() and p.suffix in {'.csv','.json','.html','.png','.svg','.md'}
                  and (p.name in allowed_names or p.relative_to(report_dir).parts[0] in allowed_prefixes)
                  and not p.name.startswith('simulation_policy_')]
    pairs=[(repo/p,p) for p in sources]+[(p,'member4_reports/'+p.relative_to(report_dir).as_posix()) for p in report_files]
    pairs.append((report_dir/'member4_source_manifest.json','member4_source_manifest.json'))
    target=repo/'CareerPilot_Source.zip'
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as archive:
        for path,name in pairs:
            if Path(name).is_absolute() or '..' in Path(name).parts or '\\' in name or ':' in name:
                raise ValueError('unsafe_archive_path')
            archive.write(path,name)
    with zipfile.ZipFile(target) as archive:
        names=set(archive.namelist());expected={n for _,n in pairs}
        assert names==expected and archive.testzip() is None
        assert not any(n.startswith('local-data/') or 'pending_episode' in n or 'feedback.json' in n for n in names)
        source_manifest=json.loads(archive.read('member4_source_manifest.json'))
        for name,digest in source_manifest['files'].items():
            assert hashlib.sha256(archive.read(name)).hexdigest()==digest
    return target,{'entries':len(expected),'integrity_verified':True,'source_hashes_verified':True,
                  'note':'Only public source, prompt templates and synthetic baseline fixtures; no runtime prompts, feedback DB or pending policies.'}
