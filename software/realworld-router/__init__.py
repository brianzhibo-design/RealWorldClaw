"""RealWorld Router — Multi-Provider Physical Hardware Routing Engine (OpenRouter for Atoms)."""

from .credentials import (
    ROUTER_CREDENTIAL_SPECS,
    clear_router_credentials,
    get_credentials_status,
    load_router_credentials,
    save_router_credentials,
)
from .providers import PROVIDER_SPECS, get_provider_catalog
from .router import RealWorldRouter, ROUTING_STRATEGIES, route_hardware_job

__version__ = "0.1.0"

__all__ = [
    "PROVIDER_SPECS",
    "ROUTER_CREDENTIAL_SPECS",
    "ROUTING_STRATEGIES",
    "RealWorldRouter",
    "clear_router_credentials",
    "get_credentials_status",
    "get_provider_catalog",
    "load_router_credentials",
    "route_hardware_job",
    "save_router_credentials",
]
