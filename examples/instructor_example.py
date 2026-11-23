import os

"""Example: KiboFwkRestApp with Instructor structured outputs.

The handler uses Instructor to extract a validated Pydantic model
from the LLM response.  The user defines the schema — the framework
just accelerates the setup.

Run:
    OPENAI_API_KEY=sk-... uv run python examples/instructor_example.py

Test:
    curl -X POST http://127.0.0.1:8080/invoke \
        -H "Content-Type: application/json" \
        -H "X-API-Key: sk-frontend-abc" \
        -d '{"input": {"text": "Paris is the capital of France with about 2.1 million people"}}'

    # Returns:
    # {"output": {"name": "Paris", "country": "France", "population": 2100000, ...}}

Stream test:
    curl -N -X POST http://127.0.0.1:8080/stream \
        -H "Content-Type: application/json" \
        -H "X-API-Key: sk-frontend-abc" \
        -d '{"input": {"text": "Tokyo is the capital of Japan with 14 million people. Madrid is the capital of Spain with 3.3 million."}}'
"""

from typing import List

from pydantic import BaseModel, Field

from kibo_fwk import KiboFwkRestApp, HttpServerParams
from kibo_fwk.instructor import create_client, extract

app = KiboFwkRestApp(HttpServerParams(api_keys={"sk-frontend-abc": "web-app"}))


# -- User-defined schemas (the framework imposes nothing) --


class CityInfo(BaseModel):
    """Structured information about a city."""

    name: str = Field(description="City name")
    country: str = Field(description="Country the city belongs to")
    population: int = Field(description="Approximate population")
    is_capital: bool = Field(description="Whether it is the country's capital")


class CitiesExtraction(BaseModel):
    """Multiple cities extracted from text."""

    cities: List[CityInfo] = Field(description="List of cities found in the text")


# -- Handlers --


@app.entrypoint
async def invoke(payload, context):
    """Single extraction: returns one validated CityInfo."""
    text = payload.get("text", "")

    city = await extract(
        response_model=CityInfo,
        messages=[
            {
                "role": "system",
                "content": (
                    "Extract city information from the text. "
                    "If the text contains factual errors (wrong country, wrong capital status, etc.) "
                    "correct them using your knowledge."
                ),
            },
            {
                "role": "user",
                "content": text,
            },
        ],
    )

    return city.model_dump()


@app.stream_log
async def stream_with_log(payload, context):
    """Streaming extraction: yields multiple cities one by one.

    Demonstrates using a reusable Instructor client together with
    a streaming handler.
    """
    text = payload.get("text", "")

    # Create a reusable client for multiple calls in the same request
    client = create_client("openai/gpt-4o-mini", async_client=True)

    result = await client.create(
        response_model=CitiesExtraction,
        messages=[
            {
                "role": "user",
                "content": f"Extract ALL cities mentioned in this text: {text}",
            }
        ],
    )

    for city in result.cities:
        yield {"city": city.model_dump()}


if __name__ == "__main__":
    app.run(host=os.getenv("HOST", "0.0.0.0"), port=int(os.getenv("PORT", "8080")))
