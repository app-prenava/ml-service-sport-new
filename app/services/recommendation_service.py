import logging
import shutil
import tempfile
from pathlib import Path

import httpx
import yaml

from app.config import settings
from app.exceptions import RuleEngineError

logger = logging.getLogger(__name__)

RISK_LEVELS = ("highly_recommended", "allowed_with_caution", "avoid")


class RecommendationService:
    def __init__(self) -> None:
        if not self._sync_from_backend():
            self._load_from_local_file()

    def _load_from_local_file(self) -> None:
        with open(settings.rules_path, "r", encoding="utf-8") as f:
            self.rulebook = yaml.safe_load(f)
        self._rebuild_lookup()
        logger.warning(
            "Memuat rulebook dari file lokal (sync ke backend gagal/tidak tersedia)."
        )

    def _rebuild_lookup(self) -> None:
        self.activity_lookup = {
            item["code"]: item for item in self.rulebook["activities"]
        }

    def _sync_from_backend(self) -> bool:
        if not settings.backend_sync_url:
            logger.warning("BACKEND_SYNC_URL belum diset, skip sync ke backend.")
            return False

        try:
            response = httpx.get(
                settings.backend_sync_url,
                timeout=settings.backend_sync_timeout_seconds,
            )
            response.raise_for_status()
            rows = response.json()["data"]
        except Exception as e:
            logger.error(f"Gagal sync rules dari backend: {e}")
            return False

        new_rulebook = self._build_rulebook_from_rows(rows)
        self._persist_to_disk(new_rulebook)

        self.rulebook = new_rulebook
        self._rebuild_lookup()
        logger.info(f"Rulebook berhasil di-sync dari backend ({len(rows)} aktivitas).")
        return True

    @staticmethod
    def _build_rulebook_from_rows(rows: list[dict]) -> dict:
        activities = []
        rules = {
            "high_risk": {level: [] for level in RISK_LEVELS},
            "low_risk": {level: [] for level in RISK_LEVELS},
        }

        for row in rows:
            code = row["code"]

            activities.append({
                "code": code,
                "name": row["name"],
                "category": row.get("category") or "uncategorized",
            })

            risk_high = row.get("risk_level_high")
            if risk_high in RISK_LEVELS:
                rules["high_risk"][risk_high].append(code)

            risk_low = row.get("risk_level_low")
            if risk_low in RISK_LEVELS:
                rules["low_risk"][risk_low].append(code)

        return {"activities": activities, "rules": rules}

    @staticmethod
    def _persist_to_disk(rulebook: dict) -> None:
        try:
            target = Path(settings.rules_path)
            target.parent.mkdir(parents=True, exist_ok=True)

            with tempfile.NamedTemporaryFile(
                "w", encoding="utf-8", dir=target.parent, delete=False, suffix=".tmp"
            ) as tmp:
                yaml.safe_dump(rulebook, tmp, allow_unicode=True, sort_keys=False)
                tmp_path = tmp.name

            shutil.move(tmp_path, target)
        except Exception as e:
            logger.error(f"Gagal menulis cache rules.yml ke disk: {e}")

    def sync_now(self) -> bool:
        return self._sync_from_backend()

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