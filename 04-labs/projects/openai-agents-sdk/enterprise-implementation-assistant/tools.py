
from agents import function_tool, RunContextWrapper

from context import ImplementationContext
from models import (
    CheckResult,
    DeploymentPlan,
    EnvironmentAnalysis,
    ReadinessStatus,
    TargetEnvironment,
)
from rules.compatibility_rules import check_runtime_compatibility


@function_tool
def validate_required_fields(
    software_name: str = "",
    original_description: str = "",
    os_name: str = "",
    os_version: str = "",
    runtime_name: str = "",
    runtime_version: str = "",
    software_version: str | None = None,
    dependencies: list[str] | None = None,
) -> dict:
    """检查实施请求是否具备进入环境分析阶段所需的信息。"""

    missing_required = []
    missing_recommended = []

    if not software_name.strip():
        missing_required.append("software_name")

    if not original_description.strip():
        missing_required.append("original_description")

    if not os_name.strip():
        missing_required.append("target_environment.os_name")

    if not os_version.strip():
        missing_required.append("target_environment.os_version")

    if not runtime_name.strip():
        missing_required.append("target_environment.runtime_name")

    if not runtime_version.strip():
        missing_required.append("target_environment.runtime_version")

    if not software_version:
        missing_recommended.append("software_version")

    if not dependencies:
        missing_recommended.append("dependencies")

    return {
        "is_complete": len(missing_required) == 0,
        "missing_required_fields": missing_required,
        "missing_recommended_fields": missing_recommended,
        "message": (
            "Required information is complete."
            if not missing_required
            else "Required information is missing. "
                 "Collect the missing fields before environment analysis."
        ),
    }


@function_tool
def check_environment_compatibility(
    ctx: RunContextWrapper[ImplementationContext],
    software_name: str,
    os_name: str,
    os_version: str,
    runtime_name: str,
    runtime_version: str,
) -> str:
    """执行环境兼容性检查，并将结构化分析结果保存到共享 Context。"""

    environment = TargetEnvironment(
        os_name=os_name,
        os_version=os_version,
        runtime_name=runtime_name,
        runtime_version=runtime_version,
    )

    check = check_runtime_compatibility(environment)

    if check.status.value == "failed":
        readiness_status = ReadinessStatus.BLOCKED
    elif check.status.value == "unverified":
        readiness_status = ReadinessStatus.NEEDS_ATTENTION
    else:
        readiness_status = ReadinessStatus.READY

    analysis = EnvironmentAnalysis(
        environment_summary=(
            f"{software_name} targets "
            f"{os_name} {os_version} with "
            f"{runtime_name} {runtime_version}."
        ),
        compatibility_results=[
            CheckResult.model_validate(check.model_dump())
        ],
        compatibility_issues=(
            [check.check_name]
            if check.status.value != "verified"
            else []
        ),
        readiness_status=readiness_status,
        recommendations=(
            ["The configured compatibility check passed. "
             "Dependencies and database compatibility still require separate verification."]
            if readiness_status == ReadinessStatus.READY
            else [
                "Review the compatibility finding before proceeding with deployment planning."
            ]
        ),
    )

    ctx.context.environment_analysis = analysis

    return analysis.model_dump_json()

@function_tool
def get_environment_analysis(
    ctx: RunContextWrapper[ImplementationContext],
) -> dict:
    """读取共享 Context 中已经保存的环境分析。"""

    analysis = ctx.context.environment_analysis

    if analysis is None:
        return {
            "available": False,
            "message": "Environment analysis has not been completed.",
        }

    return {
        "available": True,
        "analysis": analysis.model_dump(mode="json"),
    }



@function_tool
def save_deployment_plan(
    ctx: RunContextWrapper[ImplementationContext],
    deployment_strategy: str,
    prerequisites: list[str],
    deployment_steps: list[str],
    risks: list[str],
    unresolved_issues: list[str],
    plan_status: str,
) -> str:
    """验证部署计划状态，并将结构化计划保存到共享 Context。"""

    analysis = ctx.context.environment_analysis

    if analysis is None:
        return "Cannot save deployment plan: environment analysis is missing."

    requested_status = ReadinessStatus(plan_status)

    # Collect all available verification results.
    all_checks = (
        analysis.compatibility_results
        + analysis.dependency_results
    )

    verified_checks = [
        check for check in all_checks
        if check.status.value == "verified"
    ]

    unverified_conditions = []

    # Verify that every requested dependency has corresponding evidence.
    for dependency in ctx.context.request.dependencies:
        dependency_name = dependency.name.lower()

        has_verification = any(
            dependency_name in (
                check.check_name + " "
                + (check.actual_value or "") + " "
                + check.evidence
            ).lower()
            for check in verified_checks
        )

        if not has_verification:
            unverified_conditions.append(
                f"UNVERIFIED: Dependency compatibility for "
                f"{dependency.name} has not been confirmed."
            )

    # Verify database compatibility.
    database = ctx.context.request.database

    if database is not None:
        database_terms = ["database", "postgres", "mysql", "sqlite", "mariadb"]

        has_database_verification = any(
            any(
                term in (
                    check.check_name + " "
                    + (check.actual_value or "") + " "
                    + check.evidence
                ).lower()
                for term in database_terms
            )
            for check in verified_checks
        )

        if not has_database_verification:
            unverified_conditions.append(
                f"UNVERIFIED: Database compatibility for "
                f"{database.type or 'the specified database'} "
                f"has not been confirmed."
            )

    # Verify network constraints.
    if ctx.context.request.network_constraints:
        network_terms = ["network", "connectivity", "firewall"]

        has_network_verification = any(
            any(
                term in (
                    check.check_name + " "
                    + (check.actual_value or "") + " "
                    + check.evidence
                ).lower()
                for term in network_terms
            )
            for check in verified_checks
        )

        if not has_network_verification:
            unverified_conditions.append(
                "UNVERIFIED: Network constraints have not been validated."
            )

    # Determine the final status without allowing the model
    # to override more restrictive environment findings.
    statuses = [
        requested_status,
        analysis.readiness_status,
    ]

    if unverified_conditions:
        statuses.append(ReadinessStatus.NEEDS_ATTENTION)

    if ReadinessStatus.BLOCKED in statuses:
        final_status = ReadinessStatus.BLOCKED
    elif ReadinessStatus.INSUFFICIENT_INFORMATION in statuses:
        final_status = ReadinessStatus.INSUFFICIENT_INFORMATION
    elif ReadinessStatus.NEEDS_ATTENTION in statuses:
        final_status = ReadinessStatus.NEEDS_ATTENTION
    else:
        final_status = ReadinessStatus.READY

    # Preserve the unresolved findings in the saved plan.
    final_unresolved_issues = list(unresolved_issues)

    for issue in unverified_conditions:
        if issue not in final_unresolved_issues:
            final_unresolved_issues.append(issue)

    plan = DeploymentPlan(
        deployment_strategy=deployment_strategy,
        prerequisites=prerequisites,
        deployment_steps=deployment_steps,
        risks=risks,
        unresolved_issues=final_unresolved_issues,
        plan_status=final_status,
    )

    ctx.context.deployment_plan = plan

    return (
        "Deployment plan saved successfully. "
        f"Final plan status: {final_status.value}. "
        f"Additional unverified conditions: {len(unverified_conditions)}."
    )


