"""Connectors domain implementation."""

from .google_workspace import GoogleWorkspaceConnectorManager
from .module import ConnectorsModule

__all__ = ["ConnectorsModule", "GoogleWorkspaceConnectorManager"]
