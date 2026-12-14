
import asyncio

from agents import Runner

from context import ImplementationContext
from coordinator import coordinator
from models import (
    Database,
    Dependency,
    ImplementationReport,
    ImplementationRequest,
    TargetEnvironment,
)


async def main():
    # 1. Create an implementation request.
    request = ImplementationRequest(
        software_name="Enterprise Application",
        software_version="1.0.0",
        application_type="Web Application",
        target_environment=TargetEnvironment(
            os_name="Ubuntu",
            os_version="24.04",
            runtime_name="Python",
            runtime_version="3.12",
            architecture="x86_64",
        ),
        dependencies=[
            Dependency(name="FastAPI", version="0.115.0"),
            Dependency(name="SQLAlchemy", version="2.0.0"),
        ],
        database=Database(
            type="PostgreSQL",
            version="16",
        ),
        network_constraints=[
            "The application server must access the database server."
        ],
        special_requirements=[
            "The deployment process must support environment configuration."
        ],
        original_description=(
            "Deploy an enterprise web application using Python 3.12 "
            "on Ubuntu 24.04. The application uses FastAPI and "
            "SQLAlchemy, with PostgreSQL as its database."
        ),
    )

    # 2. Create the shared implementation context.
    context = ImplementationContext(
        request=request,
    )

    # 3. Start the Coordinator and execute the handoff workflow.
    print("Starting Enterprise Implementation Assistant...")

    result = await Runner.run(
        coordinator,
        input=request.model_dump_json(indent=2),
        context=context,
    )

    print("\n=== Agent Workflow Completed ===")
    print("Final agent output:")
    print(result.final_output)

    # 4. Verify that both specialists completed their tasks.
    if context.environment_analysis is None:
        raise RuntimeError(
            "Environment Specialist did not save EnvironmentAnalysis."
        )

    if context.deployment_plan is None:
        raise RuntimeError(
            "Deployment Planner did not save DeploymentPlan."
        )

    # 5. Assemble the final report deterministically.
    report = ImplementationReport(
        project_summary=request.original_description,
        environment_analysis=context.environment_analysis,
        deployment_plan=context.deployment_plan,
        overall_status=context.deployment_plan.plan_status,
    )

    # 6. Display the structured report.
    print("\n=== Final Implementation Report ===")
    print(report.model_dump_json(indent=2))


if __name__ == "__main__":
    asyncio.run(main())
