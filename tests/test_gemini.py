"""How Genie copes with Google's limits. A pretend Google answers, so no limit is used."""

import asyncio
import json

import httpx2 as httpx
import pytest

from app import gemini

FIRST, SECOND = gemini.MODELS
EVENTS = [
    {"event_type": "step.start", "index": 0, "step": {"type": "model_output"}},
    {"event_type": "step.delta", "index": 0, "delta": {"type": "text", "text": "Hi"}},
    {
        "event_type": "interaction.completed",
        "interaction": {"usage": {"total_input_tokens": 1, "total_output_tokens": 1}},
    },
]
ANSWER = "".join(f"data: {json.dumps(event)}\n\n" for event in EVENTS)


@pytest.fixture
def ask(monkeypatch):
    """Asks Gemini something. Each model gives its replies in order: "ok" or a wait."""
    monkeypatch.setenv("GEMINI_API_KEY", "not-a-real-key")
    monkeypatch.setattr(gemini, "_resting", {})
    asked = []

    def run(replies: dict[str, list[str]]) -> tuple[str, list[str]]:
        def google(request: httpx.Request) -> httpx.Response:
            model = json.loads(request.content)["model"]
            asked.append(model)
            reply = replies[model].pop(0)
            if reply == "ok":
                return httpx.Response(200, text=ANSWER)
            return httpx.Response(429, text=f"Please retry in {reply}")

        async def text() -> str:
            answer = gemini.stream_answer({"input": []})
            return "".join([e["text"] async for e in answer if e["type"] == "piece"])

        pretend = httpx.AsyncClient(transport=httpx.MockTransport(google))
        monkeypatch.setattr(gemini, "http", pretend)
        return asyncio.run(text()), asked

    return run


def test_second_model_takes_over_at_a_daily_limit(ask):
    assert ask({FIRST: ["14h6m5s"], SECOND: ["ok"]}) == ("Hi", [FIRST, SECOND])


def test_waits_for_a_short_limit(ask):
    answer, asked = ask({FIRST: ["14h6m5s"], SECOND: ["0.2s", "ok"]})
    assert answer == "Hi"
    assert asked == [FIRST, SECOND, SECOND]  # the first one is left alone


def test_says_so_when_both_daily_limits_are_reached(ask):
    with pytest.raises(gemini.GeminiError) as error:
        ask({FIRST: ["14h6m5s"], SECOND: ["5h0m1s"]})
    assert error.value.busy
