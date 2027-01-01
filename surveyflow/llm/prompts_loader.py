from pathlib import Path

_DIR = Path(__file__).parent / "prompts"
PROMPT_NAMES = ["survey_understanding", "requirement_parser", "objective_answer",
                "subjective_answer", "answer_validation", "report_generation",
                "structured_repair"]


def load_prompt(name: str) -> str:
    path = _DIR / f"{name}.md"
    if not path.exists():
        raise FileNotFoundError(f"prompt template not found: {name}")
    return path.read_text(encoding="utf-8")
