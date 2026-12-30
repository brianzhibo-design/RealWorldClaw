"""RealWorld Router — Extensible Multi-Part Hardware Routing Protocol Engine (RWRP v1)."""

from .credentials import (
    ROUTER_CREDENTIAL_SPECS,
    clear_router_credentials,
    get_credentials_status,
    load_router_credentials,
    save_router_credentials,
)
from .open_printer_fleet import (
    build_local_printer_manifest,
    register_open_printer_fleet,
    unregister_open_printer_fleet,
)
from .plugin_registry import (
    PLUGIN_MANIFEST_SCHEMA,
    PluginValidationError,
    clear_plugin_manifests,
    get_registered_plugins,
    load_plugin_manifests,
    register_provider_manifest,
    unregister_provider_manifest,
    validate_endpoint_url,
    validate_provider_manifest,
)
from .providers import BUILTIN_PROVIDER_IDS, PROVIDER_SPECS, get_provider_catalog
from .router import (
    ASSEMBLY_PRESETS,
    NODE0_FULL_ASSEMBLY_PRESET,
    ROUTER_VERSION,
    ROUTING_STRATEGIES,
    ProviderCircuitBreaker,
    RealWorldRouter,
    plan_assembly,
    probe_providers,
    resolve_assembly_preset,
    route_hardware_job,
)

__version__ = ROUTER_VERSION

__all__ = [
    "ASSEMBLY_PRESETS",
    "BUILTIN_PROVIDER_IDS",
    "NODE0_FULL_ASSEMBLY_PRESET",
    "PLUGIN_MANIFEST_SCHEMA",
    "PROVIDER_SPECS",
    "PluginValidationError",
    "ProviderCircuitBreaker",
    "ROUTER_CREDENTIAL_SPECS",
    "ROUTER_VERSION",
    "ROUTING_STRATEGIES",
    "RealWorldRouter",
    "build_local_printer_manifest",
    "clear_plugin_manifests",
    "clear_router_credentials",
    "get_credentials_status",
    "get_provider_catalog",
    "get_registered_plugins",
    "load_plugin_manifests",
    "load_router_credentials",
    "plan_assembly",
    "probe_providers",
    "register_open_printer_fleet",
    "register_provider_manifest",
    "resolve_assembly_preset",
    "route_hardware_job",
    "save_router_credentials",
    "unregister_open_printer_fleet",
    "unregister_provider_manifest",
    "validate_endpoint_url",
    "validate_provider_manifest",
]
