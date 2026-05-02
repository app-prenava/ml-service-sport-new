import yaml

from app.config import settings
from app.exceptions import RuleEngineError


class RecommendationService:
    def __init__(self) -> None:
        with open(settings.rules_path, "r", encoding="utf-8") as f:
            self.rulebook = yaml.safe_load(f)

        self.activity_lookup = {
            item["code"]: item for item in self.rulebook["activities"]
        }

    def _build_items(self, codes: list[str], level: str) -> list[dict]:
        items = []
        for code in codes:
            activity = self.activity_lookup.get(code)
            if not activity:
                continue
            items.append(
                {
                    "code": activity["code"],
                    "name": activity["name"],
                    "category": activity["category"],
                    "recommendation_level": level,
                }
            )
        return items

    def recommend(self, risk_label: str, model_input: dict, context: dict) -> dict:
        try:
            base = self.rulebook["rules"]["high_risk" if risk_label == "high" else "low_risk"]

            highly = set(base["highly_recommended"])
            caution = set(base["allowed_with_caution"])
            avoid = set(base["avoid"])

            gestational_age = context["gestational_age_weeks"]

            if context.get("placenta_position_restriction", False):
                move_to_avoid = {
                    "brisk_walking", "stationary_cycling", "swimming", "water_aerobics",
                    "aqua_walking", "slow_hiking", "elliptical_light", "light_dance"
                }
                highly -= move_to_avoid
                caution -= move_to_avoid
                avoid |= move_to_avoid

            if context.get("back_pain", False):
                promote = {"pelvic_tilt", "chair_yoga", "stretching", "cat_cow_modified", "breathing_exercises"}
                avoid_back = {"jump_rope", "running", "jogging", "basketball", "futsal"}
                highly |= promote
                caution -= promote
                highly -= avoid_back
                caution -= avoid_back
                avoid |= avoid_back

            if context.get("low_impact_preference", False):
                move_to_avoid = {"jogging", "running", "jump_rope", "basketball", "futsal"}
                highly -= move_to_avoid
                caution -= move_to_avoid
                avoid |= move_to_avoid

            if not context.get("water_access", False):
                water_codes = {"swimming", "water_aerobics", "aqua_walking"}
                highly -= water_codes
                caution -= water_codes
                avoid |= water_codes

            if gestational_age >= 28:
                third_trimester_reduce = {"brisk_walking", "stair_climbing_light", "light_dance"}
                highly -= third_trimester_reduce
                caution |= third_trimester_reduce

            if model_input.get("bmi", 0) >= 30:
                highly.discard("brisk_walking")
                caution.add("brisk_walking")

            if model_input.get("previous_complications", False):
                downgrade = {"stationary_cycling", "light_dance", "slow_hiking", "elliptical_light"}
                highly -= downgrade
                caution |= downgrade

            highly_items = self._build_items(sorted(highly), "highly_recommended")
            caution_items = self._build_items(sorted(caution), "allowed_with_caution")
            avoid_items = self._build_items(sorted(avoid), "avoid")

            all_items = highly_items + caution_items + avoid_items
            all_items = sorted(all_items, key=lambda x: x["name"])

            return {
                "highly_recommended": highly_items,
                "allowed_with_caution": caution_items,
                "avoid": avoid_items,
                "all": all_items,
            }
        except Exception as e:
            raise RuleEngineError(f"Gagal membuat rekomendasi olahraga: {str(e)}") from e


recommendation_service = RecommendationService()