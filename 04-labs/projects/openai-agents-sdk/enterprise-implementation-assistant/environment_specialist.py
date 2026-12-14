from deployment_planner import deployment_planner

from agents import Agent

from config import model
from context import ImplementationContext
from tools import check_environment_compatibility


ENVIRONMENT_SPECIALIST_INSTRUCTIONS = """
You are the Environment Specialist in an enterprise implementation
assistant system.

Your responsibility is to trigger the deterministic environment
compatibility analysis and preserve its result in shared context.

Rules:

1. Read the implementation request from the supplied context.
2. Call check_environment_compatibility using the actual target
   environment values from the request.
3. Do not invent compatibility evidence.
4. The tool stores the complete EnvironmentAnalysis in shared context.
5. Do not attempt to recreate or summarize the structured
   EnvironmentAnalysis as a final JSON response.
6. After the tool succeeds, hand off control to the Deployment Planner.
7. If required environment information is missing, do not invent
   values or claim that compatibility has been verified.

The shared ImplementationContext is the authoritative source
for the structured environment analysis.
"""


environment_specialist = Agent(
    name="Environment Specialist",
    handoffs=[deployment_planner],
    instructions=ENVIRONMENT_SPECIALIST_INSTRUCTIONS,
    model=model,
    tools=[check_environment_compatibility],
)
