import json
import logging
from app.core.ai_engine import AIServiceError, CloudAIEngine, cloud_ai_engine

logger = logging.getLogger("app.services.nlp_engine")


class NLPAnalysisEngine:
    """Legacy single-turn intent translator backed by Groq Cloud AI."""

    def __init__(self, client: CloudAIEngine = cloud_ai_engine):
        self.client = client

    async def translate_query_to_intent(self, user_question: str, dataset_schema: dict) -> dict:
        """
        Translates a user's natural language question into a structured query intent
        dictionary using only columns present in dataset_schema. Raises AIServiceError
        or ValueError when the AI service is unavailable or returns malformed JSON.
        """
        prompt = f"""
        Translate the following user question into a structured data query intent object based on the dataset schema.

        User Question: "{user_question}"

        Dataset Schema (Columns & Data Types):
        {json.dumps(dataset_schema, indent=2)}

        Respond ONLY with a valid, raw, minified JSON object matching the following structure:
        {{
            "target_column": "column_name_or_null",
            "aggregation": "SUM|AVG|MEDIAN|COUNT|MAX|MIN|STD|NONE",
            "filters": [
                {{
                    "column": "column_name",
                    "operator": "==|!=|>|<|>=|<=",
                    "value": "extracted_value"
                }}
            ],
            "dimension": "string_column_name_to_extract_or_null"
        }}

        Do not include any preambles, explanations, markdown formatting blocks (such as ```json), or trailing text.
        """

        system_prompt = (
            "You are a semantic query parser. Your sole job is to translate user natural language questions "
            "into structured analytical intents based strictly on the provided schema. You output ONLY raw JSON."
        )

        response_text = await self.client.generate_insight(
            prompt=prompt,
            system_prompt=system_prompt,
        )

        cleaned = (response_text or "").strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].startswith("```"):
                lines = lines[:-1]
            cleaned = "\n".join(lines).strip()

        try:
            intent = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            logger.warning("Groq intent parser returned malformed JSON: %s", type(exc).__name__)
            raise ValueError("AI service returned malformed query intent JSON.") from exc

        if not isinstance(intent, dict):
            raise ValueError("AI service output is not a JSON object.")

        filters = intent.get("filters", [])
        if not isinstance(filters, list):
            raise ValueError("AI service returned invalid filters structure.")

        return {
            "target_column": intent.get("target_column"),
            "aggregation": str(intent.get("aggregation", "NONE")).upper(),
            "filters": filters,
            "dimension": intent.get("dimension"),
            "question": user_question,
        }


nlp_analysis_engine = NLPAnalysisEngine()
