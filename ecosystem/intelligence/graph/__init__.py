"""Knowledge graph and repo topology facade."""

# runtime_graph first: repo_view pulls channels → observability, which imports GraphRuntimeMonitor from this package.
from .runtime_graph import GraphResolver, GraphRuntimeMonitor
from .repo_view import FlowSpec, ModuleSpec, RepoGraphView
from .scope_resolver import ScopeResolver

__all__ = [
    "FlowSpec",
    "GraphResolver",
    "GraphRuntimeMonitor",
    "ModuleSpec",
    "RepoGraphView",
    "ScopeResolver",
]
