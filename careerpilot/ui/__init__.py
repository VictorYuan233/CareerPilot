"""Interactive demo interface (Gradio) for presenting CareerPilot."""

from careerpilot.ui.demo import DemoSession

__all__ = ["DemoSession", "build_app", "launch"]


def build_app(*args, **kwargs):
    from careerpilot.ui.app import build_app as _build
    return _build(*args, **kwargs)


def launch(*args, **kwargs):
    from careerpilot.ui.app import launch as _launch
    return _launch(*args, **kwargs)
