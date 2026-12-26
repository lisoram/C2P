"""
The assistant core's model call with Gemini function calling (Module 4 Phase F5): one
generate_content call, no retry (the core stops it at CALL_LIMIT_S and treats a failure as
busy or unavailable). The lookups are offered as function declarations; the SDK never calls
anything itself (automatic function calling is off): the core runs the lookups.
"""

from typing import Any

from app.services.assistant.core import Lookup, ModelReply, ReplyFailed

SERVER_DEADLINE_S = 10  # sent to Google; an 8 s deadline gave HTTP 400 (Phase F3)
TEMPERATURE = 0.0


def gemini_model(model_name: str, usage_label: str):
    """A Model for the core (core.Model) using `model_name`."""

    async def call(
        system: str, transcript: list[tuple[str, Any]], lookups: list[Lookup]
    ) -> ModelReply:
        from google.genai import types

        from app.core.gemini import get_gemini_client
        from app.services.extraction import gemini_extractor

        contents = []
        for kind, data in transcript:
            if kind == "user":
                contents.append(types.Content(role="user", parts=[types.Part.from_text(text=data)]))
            elif kind == "model":
                contents.append(data.raw)  # as the model sent it (keeps its thought signatures)
            elif kind == "results":
                contents.append(types.Content(role="user", parts=[
                    types.Part.from_function_response(name=name, response=response)
                    for name, response in data
                ]))  # fmt: skip
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=TEMPERATURE,
            tools=[
                types.Tool(
                    function_declarations=[
                        types.FunctionDeclaration(
                            name=lk.name,
                            description=lk.description,
                            parameters_json_schema=lk.parameters,
                        )
                        for lk in lookups
                    ]
                )
            ],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            http_options=types.HttpOptions(timeout=SERVER_DEADLINE_S * 1000),
        )
        response = await get_gemini_client().aio.models.generate_content(
            model=model_name, contents=contents, config=config
        )
        gemini_extractor._log_usage(model_name, response, usage_label)
        candidate = (response.candidates or [None])[0]
        content = candidate.content if candidate is not None else None
        if content is None or not content.parts:
            raise ReplyFailed("empty reply")
        calls = [
            (p.function_call.name, dict(p.function_call.args or {}))
            for p in content.parts
            if p.function_call is not None
        ]
        text = "".join(p.text for p in content.parts if p.text and not p.thought) or None
        return ModelReply(text=None if calls else text, calls=calls, raw=content)

    return call
