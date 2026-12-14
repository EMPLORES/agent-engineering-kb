
from dataclasses import dataclass

from models import (
    DeploymentPlan,
    EnvironmentAnalysis,
    ImplementationRequest,
)


@dataclass
class ImplementationContext:
    request: ImplementationRequest
    environment_analysis: EnvironmentAnalysis | None = None
    deployment_plan: DeploymentPlan | None = None
