"""Talks to Google's Gemini API over plain HTTP.

Google's own library waits and retries silently when a free limit is reached, and users
sat waiting for that. Here we switch to the second model straight away.
"""

import asyncio
import json
import logging
import os
import re
import time
from collections.abc import AsyncIterator

import httpx2 as httpx

logger = logging.getLogger(__name__)

URL = "https://generativelanguage.googleapis.com/v1/interactions"
MODELS = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite")  # each has its own limits
PATIENCE = 1.5  # seconds before the second model is asked too
SILENCE = 15  # seconds without any data before giving up
MAX_WAIT = 25  # a limit that ends sooner than this is worth waiting for

# One client for everyone, so its connection to Google stays open between messages
http = httpx.AsyncClient(timeout=httpx.Timeout(SILENCE, connect=5))
_resting: dict[str, float] = {}  # model -> when it can be used again


class GeminiError(Exception):
    def __init__(self, message: str, busy: bool = False):
        super().__init__(message)
        self.busy = busy


def rest(model: str, message: str) -> None:
    """Google says how long a limit lasts, like "retry in 14h6m5s"."""
    found = re.search(r"retry in (?:(\d+)h)?(?:(\d+)m)?([\d.]+)s", message)
    hours, minutes, seconds = found.groups() if found else (0, 0, 20)
    wait = int(hours or 0) * 3600 + int(minutes or 0) * 60 + float(seconds)
    _resting[model] = time.monotonic() + wait
    logger.warning("%s reached its limit, not used for %.0f s", model, wait)


async def ask(model: str, request: dict) -> httpx.Response:
    """Sends the request. Returns when the model starts to answer."""
    reply = await http.send(
        http.build_request(
            "POST",
            URL,
            headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
            json=request | {"model": model, "stream": True, "store": False},
        ),
        stream=True,
    )
    if reply.status_code == 200:
        return reply
    message = (await reply.aread()).decode()
    await reply.aclose()
    if reply.status_code == 429:
        rest(model, message)
    raise GeminiError(f"{model}: {message[:300]}", busy=reply.status_code == 429)


async def wait_for_a_model() -> list[str]:
    """Models that aren't rate limited. Waits if both are, but not for long."""
    wait = min(_resting.get(model, 0) for model in MODELS) - time.monotonic()
    if wait > MAX_WAIT:
        raise GeminiError("Both models reached their limits", busy=True)
    if wait > 0:
        await asyncio.sleep(wait)
    return [m for m in MODELS if _resting.get(m, 0) <= time.monotonic()]


async def first_to_answer(request: dict) -> httpx.Response:
    """Asks one model. If it is slow or fails, the other one joins, and the first wins."""
    waiting_models = await wait_for_a_model()
    tasks: set[asyncio.Task] = set()
    problem = GeminiError("Nobody answered")
    try:
        while waiting_models or tasks:
            if waiting_models:
                tasks.add(asyncio.create_task(ask(waiting_models.pop(0), request)))
            done, tasks = await asyncio.wait(
                tasks,
                timeout=PATIENCE if waiting_models else None,
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in done:
                if error := task.exception():
                    logger.warning("A model failed: %r", error)
                    problem = error
                else:
                    return task.result()
        raise problem
    finally:
        for task in tasks:
            task.cancel()


async def read_events(reply: httpx.Response) -> AsyncIterator[dict]:
    try:
        async for line in reply.aiter_lines():
            if line.startswith("data: {"):
                yield json.loads(line[6:])
    finally:
        await reply.aclose()


async def stream_answer(request: dict) -> AsyncIterator[dict]:
    """Streams the text of one answer, then its finished steps for the chat history."""
    for attempt in range(2):
        steps, usage, spoke = {}, None, False
        try:
            async for event in read_events(await first_to_answer(request)):
                kind = event["event_type"]
                if kind == "step.start":
                    steps[event["index"]] = event["step"] | {"json": "", "text": ""}
                elif kind == "step.delta":
                    step, delta = steps[event["index"]], event["delta"]
                    if delta["type"] == "text":
                        spoke = True
                        step["text"] += delta["text"]
                        yield {"type": "piece", "text": delta["text"]}
                    elif delta["type"] == "arguments_delta":
                        step["json"] += delta["arguments"]
                    elif delta["type"] == "thought_signature":
                        # Gemini wants this back, to remember why it called a tool
                        step["signature"] = delta["signature"]
                elif kind == "interaction.completed":
                    usage = event["interaction"]["usage"]
        except httpx.HTTPError as error:
            logger.warning("The connection to Gemini failed: %r", error)
        except GeminiError as error:
            if attempt or not error.busy:
                raise
        if usage:
            break
        if spoke or attempt:
            raise GeminiError("Gemini stopped in the middle of an answer")

    for step in steps.values():
        arguments, text = step.pop("json"), step.pop("text")
        if step["type"] == "function_call" and arguments:
            step["arguments"] = json.loads(arguments)
        if step["type"] == "model_output":
            step["content"] = [{"type": "text", "text": text}]
        yield {"type": "step", "step": step}
    yield {
        "type": "usage",
        "input": usage["total_input_tokens"],
        "output": usage["total_output_tokens"] + usage.get("total_thought_tokens", 0),
    }
