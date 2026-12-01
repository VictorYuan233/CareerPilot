"""Cross-member protocol validation at the unified assembly boundary."""
import pytest
from careerpilot.integrated_demo import PROJECT_ROOT
from careerpilot.runtime import build_careerpilot, interface_report


def test_all_shared_interfaces_align(tmp_path):
    pipeline=build_careerpilot(evidence_paths=[PROJECT_ROOT/'data/sample_profiles/synthetic_candidate.json'],
        fixture_path=PROJECT_ROOT/'data/sample_jobs/greenhouse_replay.json',output_dir=tmp_path)
    rows=interface_report(pipeline)
    assert len(rows)==5 and all(r['status']=='aligned' for r in rows)
    assert {r['method'] for r in rows}=={'discover','match','prepare','review'}


def test_incompatible_preparation_rejected_before_work(tmp_path):
    pipeline=build_careerpilot(evidence_paths=[],output_dir=tmp_path)
    class Incompatible:
        def prepare(self,goal,job,evidence):
            raise AssertionError('No operation should execute during contract validation')
    pipeline.flow.preparation=Incompatible()
    with pytest.raises(TypeError,match='keyword-only runtime'):
        interface_report(pipeline)
