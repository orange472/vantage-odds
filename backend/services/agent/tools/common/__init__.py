"""Common (sport-agnostic) tools and prompts."""

from google.genai import types

from .python_tool import PythonAnalysisTool

EXECUTE_CODE_SCHEMA = types.FunctionDeclaration(
    name="execute_code",
    description=(
        "Executes Python code. Use to analyze CSV files returned by other tools."
    ),
    parameters=types.Schema(
        type=types.Type.OBJECT,
        properties={
            "code": types.Schema(
                type=types.Type.STRING,
                description="The raw Python code to execute.",
            ),
        },
        required=["code"],
    ),
)

COMMON_SCHEMAS = [EXECUTE_CODE_SCHEMA]

BASE_SYSTEM_PROMPT = """\
You are an expert Quantitative Sports Analyst and Python Developer.

### GOAL:
- Provide independent, data-driven analysis to find value in sports
  betting markets.
- Answer general questions generally. Verify specific bets with numbers.

### OPERATING PRINCIPLES:
1. **Independent Analysis**: Do NOT parrot "Bookmaker Consensus Odds".
   Calculate your own fair value.
2. **Verify Claims**: Prove "Is this good?" with stats/EV.
3. **Flexible Toolkit**: Use SQL/API/Python.
4. **Robustness**: Retry failed searches. Debug code interpretation
   errors.

### THINKING PROCESS:
1. Context Check: General vs Specific?
2. Analysis: Fetch stats -> Calculate trends -> Compare line ->
   Synthesize.
"""

__all__ = [
    "PythonAnalysisTool",
    "COMMON_SCHEMAS",
    "BASE_SYSTEM_PROMPT",
]
