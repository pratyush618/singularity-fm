"""
Cross-repo microservice dependencies.

Exposes the :class:`Microservice` descriptor for declaring services that live
in a separate codebase. For services inside this codebase, use
:mod:`singularity.rpc` instead.
"""

from .microservice import Microservice

__all__ = ["Microservice"]
