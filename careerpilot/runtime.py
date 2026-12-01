"""Canonical team assembly and validation of the existing shared protocols."""
import inspect

from careerpilot.agents.preparation import LivePreparation
from careerpilot.member4_runtime import Member4Pipeline as CareerPilotPipeline, build_member4
from careerpilot.orchestrator import Orchestrator
from careerpilot.schemas import DiscoveryAgent, PreparationAgent, VerificationAgent

__all__ = ['CareerPilotPipeline', 'build_careerpilot', 'interface_report']


def _contract_row(owner, instance, method, protocol, *, unbound=False):
    expected=inspect.signature(getattr(protocol,method))
    actual=inspect.signature(getattr(instance,method))
    runtime=actual.parameters.get('runtime')
    if runtime is None or runtime.kind is not inspect.Parameter.KEYWORD_ONLY:
        raise TypeError(owner+'.'+method+' must accept keyword-only runtime')
    positional=[object() for name,p in expected.parameters.items()
                if name!='self' and p.kind in {p.POSITIONAL_ONLY,p.POSITIONAL_OR_KEYWORD}]
    if unbound:
        positional.insert(0,object())
    try:
        actual.bind(*positional,runtime=object())
    except TypeError as error:
        raise TypeError(owner+'.'+method+' does not match the shared protocol') from error
    return {'member':owner,'method':method,'shared_protocol':protocol.__name__,
            'signature':str(expected),'runtime':'keyword-only','status':'aligned'}


def interface_report(pipeline):
    """Validate call shapes without calling a model, approving or altering a session."""
    if not isinstance(pipeline.flow,Orchestrator):
        raise TypeError('Member 1 must own the workflow through Orchestrator')
    return [
        _contract_row('Member 2',pipeline.discovery,'discover',DiscoveryAgent),
        _contract_row('Member 2',pipeline.discovery,'match',DiscoveryAgent),
        _contract_row('Member 3 adapter',pipeline.flow.preparation,'prepare',PreparationAgent),
        _contract_row('Member 3 live',LivePreparation,'prepare',PreparationAgent,unbound=True),
        _contract_row('Member 4',pipeline.verifier,'review',VerificationAgent),
    ]


def build_careerpilot(*, evidence_paths, output_dir, boards=None, config=None,
                     fixture_path=None, search_mode='replay', evidence_search=None,
                     candidate_key='SYNTH-CANDIDATE-001', learning=None, learning_dir=None):
    """Construct the four-member workflow with unchanged Member 1–3 contracts."""
    pipeline=build_member4(evidence_paths=evidence_paths,output_dir=output_dir,boards=boards,
        config=config,fixture_path=fixture_path,search_mode=search_mode,evidence_search=evidence_search,
        candidate_key=candidate_key,learning=learning,learning_dir=learning_dir)
    interface_report(pipeline)
    return pipeline
