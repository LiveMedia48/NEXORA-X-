"""Universal technology interoperability primitives."""
from .interoperability import (
    CompatibilityStatus,
    TechnologyProfile,
    TechnologyRegistry,
    collect_platform_inventory,
    technology_registry,
)

__all__ = [
    "CompatibilityStatus",
    "TechnologyProfile",
    "TechnologyRegistry",
    "collect_platform_inventory",
    "technology_registry",
]
