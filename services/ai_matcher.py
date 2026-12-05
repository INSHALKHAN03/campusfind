import json
import os
from typing import Any, Dict, List, Tuple


class GeminiMatchError(Exception):
    """Raised when the Gemini API key is missing or the upstream call fails."""


def _build_prompt(source_item: Dict[str, Any], candidates: List[Dict[str, Any]]) -> str:
    source_summary = {
        "id": source_item["id"],
        "report_type": source_item["report_type"],
        "title": source_item["title"],
        "category": source_item["category"],
        "description": source_item["description"],
        "location": source_item["location"],
        "event_date": source_item["event_date"],
    }

    candidate_summaries = [
        {
            "candidate_id": c["id"],
            "report_type": c["report_type"],
            "title": c["title"],
            "category": c["category"],
            "description": c["description"],
            "location": c["location"],
            "event_date": c["event_date"],
        }
        for c in candidates
    ]

    return (
        "Compare the SOURCE campus item against each CANDIDATE opposite-type item.\n"
        "Evaluate similarity based on:\n"
        "1. Semantic object description (brand, model, color, accessories, unique markings).\n"
        "2. Category compatibility.\n"
        "3. Campus location proximity or plausible movement between buildings.\n"
        "4. Date consistency (found date should generally be on or after lost date).\n\n"
        "Rules:\n"
        "- Return a match_score integer from 0 to 100 for every candidate.\n"
        "- Score 80-100 only when specific identifying details strongly align.\n"
        "- Score 50-79 for plausible partial matches sharing category/location/general traits.\n"
        "- Score below 30 for unrelated items.\n"
        "- Keep each explanation concise (1-2 clear sentences) citing concrete evidence.\n"
        "- Never state or imply automatic ownership approval; admin verification is always required.\n\n"
        f"SOURCE ITEM:\n{json.dumps(source_summary, indent=2)}\n\n"
        f"CANDIDATE ITEMS:\n{json.dumps(candidate_summaries, indent=2)}"
    )


def find_smart_matches(
    source_item: Dict[str, Any],
    candidates: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], str]:
    """
    Uses the official Google GenAI SDK (`google-genai`) to compare a lost/found item
    against opposite-type open items and return ranked match suggestions.
    """
    if not candidates:
        return [], "No open opposite-type campus items are currently available to compare."

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "MY_GEMINI_API_KEY":
        raise GeminiMatchError(
            "GEMINI_API_KEY is not configured. Set a valid Gemini API key in your .env file before running AI matching."
        )

    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        raise GeminiMatchError(
            "The google-genai package is not installed. Run `pip install -r requirements.txt`."
        ) from exc

    model_name = os.environ.get("GEMINI_MODEL", "gemini-4-hydrogen").strip() or "gemini-4-hydrogen"

    response_schema = types.Schema(
        type=types.Type.OBJECT,
        properties={
            "matches": types.Schema(
                type=types.Type.ARRAY,
                description="Ranked match evaluations for the candidate items.",
                items=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "candidate_id": types.Schema(
                            type=types.Type.INTEGER,
                            description="Exact candidate_id from the provided candidate list.",
                        ),
                        "match_score": types.Schema(
                            type=types.Type.INTEGER,
                            description="Confidence score between 0 and 100.",
                        ),
                        "explanation": types.Schema(
                            type=types.Type.STRING,
                            description="Clear 1-2 sentence explanation of why this candidate does or does not match.",
                        ),
                        "matched_factors": types.Schema(
                            type=types.Type.ARRAY,
                            items=types.Schema(type=types.Type.STRING),
                            description="Short labels of matching signals such as Category, Location, Color, Brand.",
                        ),
                    },
                    required=["candidate_id", "match_score", "explanation", "matched_factors"],
                ),
            )
        },
        required=["matches"],
    )

    prompt = _build_prompt(source_item, candidates)

    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=(
                    "You are a university Campus Lost & Found matching assistant. "
                    "Your job is strictly to score similarity and explain potential matches "
                    "between lost and found reports. You never approve claims automatically."
                ),
                response_mime_type="application/json",
                response_schema=response_schema,
            ),
        )
    except Exception as exc:
        raise GeminiMatchError(f"Gemini API request failed: {exc}") from exc

    raw_text = (response.text or "").strip()
    if not raw_text:
        raise GeminiMatchError("Gemini API returned an empty response.")

    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise GeminiMatchError("Gemini API returned malformed JSON.") from exc

    candidate_map = {int(c["id"]): c for c in candidates}
    normalized: List[Dict[str, Any]] = []

    for entry in parsed.get("matches", []):
        try:
            cid = int(entry.get("candidate_id"))
        except (TypeError, ValueError):
            continue
        if cid not in candidate_map:
            continue

        try:
            score = int(entry.get("match_score", 0))
        except (TypeError, ValueError):
            score = 0
        score = max(0, min(100, score))

        explanation = str(entry.get("explanation", "")).strip()
        if not explanation:
            explanation = "Evaluated based on description, category, and campus location."

        raw_factors = entry.get("matched_factors") or []
        factors = [str(f).strip() for f in raw_factors if str(f).strip()][:5]

        candidate = candidate_map[cid]
        normalized.append(
            {
                "candidate_id": cid,
                "match_score": score,
                "explanation": explanation,
                "matched_factors": factors,
                "candidate": {
                    "id": candidate["id"],
                    "title": candidate["title"],
                    "report_type": candidate["report_type"],
                    "category": candidate["category"],
                    "location": candidate["location"],
                    "event_date": candidate["event_date"],
                    "status": candidate["status"],
                    "custody_info": candidate.get("custody_info", ""),
                    "image_filename": candidate.get("image_filename", ""),
                },
            }
        )

    normalized.sort(key=lambda m: m["match_score"], reverse=True)
    return normalized, model_name
