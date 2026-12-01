"""Academic English figures and captions derived from explicit run evidence."""
from pathlib import Path
import json


from careerpilot.member4_io import atomic_write

INK = '#13243B'
MUTED = '#50647C'
COLORS = ['#0072B2', '#C77900', '#7951B0']
FIGURES = {
    1: ('overall_architecture', 'CareerPilot: a responsible four-agent workflow'),
    2: ('shielded_rl_architecture', 'Safety-constrained contextual-bandit strategy learning'),
    3: ('retrieval_status', 'Evidence-gap detection and bounded retrieval'),
    4: ('repair_before_after', 'Verifier-guided revision of an unsupported claim'),
}


def register_figure(directory, number, caption, **evidence):
    """Register a generated asset; a design illustration never implies execution."""
    output = Path(directory)
    filename, title = FIGURES[number]
    if not (output / (filename + '.png')).is_file():
        raise FileNotFoundError(filename)
    target = output.parent / 'figure_manifest.json'
    manifest = json.loads(target.read_text(encoding='utf-8')) if target.is_file() else {
        'schema_version': 1, 'language': 'English', 'figures': {}}
    formats = ['png'] + (['svg'] if (output / (filename + '.svg')).is_file() else [])
    manifest['figures'][str(number)] = {
        'number': number, 'title': title, 'file': filename + '.png',
        'formats': formats, 'caption': caption, 'evidence': evidence}
    atomic_write(target, json.dumps(manifest, indent=2, ensure_ascii=False))
    entries = sorted(manifest['figures'].values(), key=lambda item: item['number'])
    atomic_write(output.parent / 'figure_captions.md',
                 '# Academic figure captions\n\n' + '\n\n'.join(item['caption'] for item in entries) + '\n')
    return manifest['figures'][str(number)]


def present_figure(number, directory):
    from IPython.display import display, Image, Markdown
    directory = Path(directory)
    entry = json.loads((directory.parent / 'figure_manifest.json').read_text(encoding='utf-8'))['figures'][str(number)]
    display(Image(filename=str(directory / entry['file'])))
    display(Markdown(entry['caption']))


def register_architecture(directory):
    captions = {
        1: ('**Figure 1. CareerPilot: a responsible four-agent workflow.** '
            'Member 1 orchestrates bounded execution; Member 2 discovers jobs and retrieves evidence; '
            'Member 3 prepares application materials; and Member 4 independently verifies the resulting package. '
            'Unknown eligibility requires clarification. Revision is orchestrated by Member 1, with at most two repairs. '
            'Final approval is bound to the reviewed material revision, and feedback reuse requires separate scoped consent. '
            'This architecture illustration describes interfaces and control boundaries; it is not evidence of a live run, '
            'human approval, or automatic application submission.'),
        2: ('**Figure 2. Safety-constrained contextual-bandit strategy learning.** '
            'A safety shield restricts the admissible strategy set before contextual Thompson sampling. '
            'An adapter supplies the selected strategy through existing team interfaces. Observed outcomes contribute '
            'to a bounded reward and an update of the selected Beta-Bernoulli arm. Policy persistence closes the learning loop. '
            'Real-policy updates require separately approved actions and outcomes; the synthetic simulator uses simulated feedback. '
            'The diagram specifies a design and does not establish a completed human-approved policy update.'),
    }
    for number, caption in captions.items():
        register_figure(directory, number, caption, setting='architecture design', measured_sample_size=None,
                        model_invocations=None, source='built-in image_gen; reviewed against team interfaces')
    return captions

