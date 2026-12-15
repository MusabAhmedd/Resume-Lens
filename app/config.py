import os


class Config:
    MAX_UPLOAD = 5 * 1024 * 1024
    MAX_CONTENT_LENGTH = MAX_UPLOAD + 64 * 1024
    MAX_FORM_MEMORY_SIZE = 128 * 1024
    MAX_FORM_PARTS = 5
    EVAL_PER_MIN = 4
    EVAL_GLOBAL_PER_MIN = 4
    REPORT_TTL = 900
    REPORT_LIMIT = 128

    @staticmethod
    def provider() -> dict[str, str | bool]:
        return {
            "TRUST_PROXY": os.getenv("TRUST_PROXY", "0") == "1",
            "GROQ_API_KEY": os.getenv("GROQ_API_KEY", "").strip(),
            "OPENAI_CHAT_MODEL": os.getenv("OPENAI_CHAT_MODEL", "openai/gpt-oss-20b"),
            "GEMINI_API_KEY": os.getenv("GEMINI_API_KEY", "").strip(),
            "GEMINI_CHAT_MODEL": os.getenv("GEMINI_CHAT_MODEL", "gemini-3.1-flash-lite"),
        }


# (rule-based share, judgment share); missing judgment keeps the rule score.
BLEND_WEIGHTS: dict[str, tuple[int, int]] = {
    "content": (75, 25),
    "structure": (85, 15),
    "skills": (75, 25),
    "impact": (85, 15),
    "ats": (85, 15),
}
OVERALL_WEIGHTS: dict[str, int] = {
    "content": 25,
    "structure": 20,
    "skills": 15,
    "impact": 25,
    "ats": 15,
}
