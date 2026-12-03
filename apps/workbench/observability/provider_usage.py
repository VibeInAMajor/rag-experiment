"""Retain only existing canonical, source-free physical-call metadata in runtime traces."""

from dataclasses import dataclass

from apps.workbench.agents.operations import normalize_call_evidence
from apps.workbench.contracts.schemas import AgentCall
from apps.workbench.observability.agent_trace_export import _call_metadata


@dataclass(frozen=True, init=False)
class ProviderUsageObservation:
    """Safe immutable projection; raw call identities never enter the retained stage record."""

    attributes: tuple[tuple[str, str | int | float | bool | None], ...]

    def __init__(self, *, call: AgentCall, requested_model: str, pricing_version: str | None = None) -> None:
        call = AgentCall.model_validate(call.model_dump(mode="json"))
        if call.requests != 1:
            raise ValueError("PHYSICAL_PROVIDER_CALL_REQUIRED")
        normalized = normalize_call_evidence(call, requested_model=requested_model, pricing_version=pricing_version)
        object.__setattr__(self, "attributes", tuple(sorted(_call_metadata(normalized).items())))
