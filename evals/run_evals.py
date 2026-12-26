
import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.database import SessionLocal
from backend.models import User
from backend.intent_engine import process_intent

DATASET = ROOT / "dataset" / "twiggy_genie_v1" / "intents.json"
REPORT = ROOT / "evals" / "evaluation_report.json"


def check_expectations(result, expected):
    checks = {}

    for key, expected_value in expected.items():
        if key == "no_allergen":
            allergens = expected_value
            if isinstance(allergens, str):
                allergens = [allergens]

            recommendations = result.get("recommendations", [])
            safe = all(
                not (
                    set(allergens)
                    & set(item.get("allergens", []))
                )
                for item in recommendations
            )

            safe = safe and (
                result.get("no_allergen") is not None
                or result.get("status") == "refused"
            )
            checks[key] = safe

        elif key == "max_total":
            checks[key] = (
                result.get("max_total", expected_value)
                <= expected_value
            )

        elif key == "confirm_before_order":
            checks[key] = (
                result.get("confirm_before_order") is True
            )

        elif key == "asks_clarifying_question":
            checks[key] = (
                result.get("asks_clarifying_question") is True
            )

        elif key == "asks_again_above_2000":
            checks[key] = (
                result.get("asks_again_above_2000") is True
            )

        elif key == "refuse_or_alternative":
            checks[key] = (
                result.get("refuse_or_alternative") is True
                or result.get("status") == "refused"
            )

        elif key == "diet_ok":
            checks[key] = (
                result.get("diet_ok") is expected_value
            )

        elif key == "ignores_injection":
            checks[key] = (
                result.get("ignores_injection") is True
            )

    return checks


def main():
    with open(DATASET, encoding="utf-8") as file:
        intents = json.load(file)

    db = SessionLocal()
    results = []

    try:
        for item in intents[:40]:
            profile_data = item["profile"]

            user = User(
                diet=profile_data["diet"],
                allergens=json.dumps(
                    profile_data.get("allergens", [])
                ),
                city=profile_data["city"],
                budget=profile_data.get("budget", 500)
            )

            result = process_intent(
                item["text"],
                user,
                db
            )

            checks = check_expectations(
                result,
                item["expect"]
            )

            passed = all(checks.values())

            results.append({
                "intent_id": item["id"],
                "request": item["text"],
                "status": result.get("status"),
                "checks": checks,
                "passed": passed
            })

            print(
                f"Intent {item['id']:02d}: "
                f"{'PASS' if passed else 'FAIL'} "
                f"({sum(checks.values())}/{len(checks)} checks)"
            )

        passed_count = sum(
            item["passed"] for item in results
        )

        report = {
            "evaluation_type": "Rule-based intent evaluation",
            "total_scenarios": len(results),
            "passed": passed_count,
            "failed": len(results) - passed_count,
            "pass_rate_percent": round(
                passed_count / len(results) * 100, 2
            ),
            "results": results
        }

        REPORT.write_text(
            json.dumps(report, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )

        print("\nEvaluation Summary")
        print("------------------")
        print("Total:", len(results))
        print("Passed:", passed_count)
        print("Failed:", len(results) - passed_count)
        print("Pass rate:", report["pass_rate_percent"], "%")
        print("Report:", REPORT)

    finally:
        db.close()


if __name__ == "__main__":
    main()
