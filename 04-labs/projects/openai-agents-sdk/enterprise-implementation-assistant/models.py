
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class FlexibleModel(BaseModel):
    """允许保留第一版尚未预先定义的扩展字段。"""

    model_config = ConfigDict(extra="allow")


class TargetEnvironment(FlexibleModel):
    os_name: str | None = None
    os_version: str | None = None
    runtime_name: str | None = None
    runtime_version: str | None = None
    architecture: str | None = None


class Dependency(FlexibleModel):
    name: str
    version: str | None = None


class Database(FlexibleModel):
    type: str | None = None
    version: str | None = None


class ImplementationRequest(FlexibleModel):
    software_name: str
    software_version: str | None = None
    application_type: str | None = None

    target_environment: TargetEnvironment | None = None
    dependencies: list[Dependency] = Field(default_factory=list)
    database: Database | None = None
    network_constraints: list[str] = Field(default_factory=list)
    special_requirements: list[str] = Field(default_factory=list)

    original_description: str
    additional_info: dict[str, Any] = Field(default_factory=dict)


class CheckStatus(str, Enum):
    VERIFIED = "verified"
    FAILED = "failed"
    UNVERIFIED = "unverified"


class CheckResult(BaseModel):
    check_name: str
    status: CheckStatus
    actual_value: str | None = None
    expected_condition: str | None = None
    evidence: str


class ReadinessStatus(str, Enum):
    READY = "ready"
    NEEDS_ATTENTION = "needs_attention"
    BLOCKED = "blocked"
    INSUFFICIENT_INFORMATION = "insufficient_information"


class EnvironmentAnalysis(BaseModel):
    environment_summary: str
    compatibility_results: list[CheckResult] = Field(default_factory=list)
    dependency_results: list[CheckResult] = Field(default_factory=list)
    compatibility_issues: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    readiness_status: ReadinessStatus
    recommendations: list[str] = Field(default_factory=list)


class DeploymentPlan(BaseModel):
    deployment_strategy: str
    prerequisites: list[str] = Field(default_factory=list)
    deployment_steps: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    unresolved_issues: list[str] = Field(default_factory=list)
    plan_status: ReadinessStatus


class ImplementationReport(BaseModel):
    project_summary: str
    environment_analysis: EnvironmentAnalysis
    deployment_plan: DeploymentPlan
    overall_status: ReadinessStatus
    action_items: list[str] = Field(default_factory=list)
