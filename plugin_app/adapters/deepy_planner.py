"""Stateless Deepy LLM prompt planner with robust JSON extraction and deterministic fallback."""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Optional

from plugin_app.core_schemas import AssetCategory, DeepyAssetPlan

EnhanceFn = Callable[[list[str], str, int, int], list[str]]
AvailableFn = Callable[[], bool]

DEEPY_3D_PLANNER_INSTRUCTIONS = (
    "You are a 3D game asset production planner. Convert the user's request into a single valid JSON object "
    "with NO markdown fences and NO extra commentary. Required keys:\n"
    '- "asset_name": concise short English or bilingual title (2-4 words)\n'
    '- "category": one of "prop", "building", "unit", "hero", "creature"\n'
    '- "rig_enabled": boolean (true for characters/units/heroes/creatures, false for props/vehicles/buildings)\n'
    '- "optimized_3d_prompt": concise English 3D object description (geometry, materials, proportions)\n'
    '- "concept_image_prompt": English 2D concept art prompt engineered for 3D reconstruction; MUST include: '
    "isolated single subject, pure white studio background, full object visible without cropping, "
    "front three-quarter view, even diffuse studio lighting, no floor shadows, no text or watermark\n"
    '- "recommended_generator_model": prefer "hunyuan3d_21_shape" for high-quality PBR 3D; '
    'use "qwen35_glb_coder" only if user explicitly asks for simple procedural low-poly code\n'
    '- "rationale": brief Traditional Chinese explanation (1-2 sentences) of the chosen category, rigging, and model.'
)

_THINK_RE = re.compile(r"<think>.*?</think>", flags=re.IGNORECASE | re.DOTALL)
_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", flags=re.IGNORECASE | re.DOTALL)

_ALLOWED_MODELS = frozenset({"hunyuan3d_21_shape", "trellis2_shape", "pixal3d", "qwen35_glb_coder"})

_CONCEPT_STUDIO_SUFFIX = (
    "isolated single subject, pure white studio background, full object visible without cropping, "
    "front three-quarter view, even diffuse studio lighting, sharp material details, "
    "no floor shadows, no text, no watermark"
)


def strip_thinking_and_fences(raw_text: str) -> str:
    """Remove <think>...</think> reasoning tags and surrounding markdown code fences."""
    cleaned = _THINK_RE.sub("", raw_text or "").strip()
    fence_match = _FENCE_RE.search(cleaned)
    if fence_match:
        return fence_match.group(1).strip()
    return cleaned


def extract_first_json_object(text: str) -> Optional[dict[str, Any]]:
    """Extract and parse the first balanced top-level JSON object from arbitrary LLM text."""
    start = text.find("{")
    while start != -1:
        depth = 0
        in_str = False
        escaped = False
        for idx in range(start, len(text)):
            ch = text[idx]
            if in_str:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    candidate = text[start : idx + 1]
                    try:
                        parsed = json.loads(candidate)
                        if isinstance(parsed, dict):
                            return parsed
                    except json.JSONDecodeError:
                        break
        start = text.find("{", start + 1)
    return None


def _heuristic_category_and_rig(prompt: str) -> tuple[AssetCategory, bool]:
    lower = prompt.lower()
    if any(k in lower for k in ("boss", "hero", "knight", "warrior", "paladin", "英雄", "騎士", "主角", "戰士")):
        return AssetCategory.HERO, True
    if any(k in lower for k in ("dragon", "monster", "beast", "wolf", "goblin", "creature", "龍", "怪物", "生物", "魔獸")):
        return AssetCategory.CREATURE, True
    if any(k in lower for k in ("soldier", "archer", "peasant", "npc", "character", "human", "士兵", "角色", "人物", "單位")):
        return AssetCategory.UNIT, True
    if any(k in lower for k in ("house", "tower", "castle", "building", "bridge", "wall", "建築", "城堡", "塔", "房屋")):
        return AssetCategory.BUILDING, False
    return AssetCategory.PROP, False


def _fallback_plan(user_prompt: str, reason: str) -> DeepyAssetPlan:
    clean_prompt = (user_prompt or "").strip() or "stylized 3D game prop"
    category, rig_enabled = _heuristic_category_and_rig(clean_prompt)
    short_name = " ".join(clean_prompt.split()[:4])[:40] or "Game Asset"
    rec_model = (
        "qwen35_glb_coder"
        if any(k in clean_prompt.lower() for k in ("procedural", "code", "程式化", "簡易方塊"))
        else "hunyuan3d_21_shape"
    )
    return DeepyAssetPlan(
        asset_name=short_name,
        category=category,
        rig_enabled=rig_enabled,
        optimized_3d_prompt=f"{clean_prompt}, clean game-ready 3D asset, realistic PBR materials",
        concept_image_prompt=f"{clean_prompt}, {_CONCEPT_STUDIO_SUFFIX}",
        recommended_generator_model=rec_model,
        rationale=f"已降級使用規則規劃器（{reason}）：分類={category.value}，骨架={'啟用' if rig_enabled else '停用'}，模型={rec_model}。",
    )


class DeepyPromptPlanner:
    """無狀態 Deepy 智慧規劃器：透過注入的 in_process.enhance 產出結構化 DeepyAssetPlan。"""

    def __init__(
        self,
        enhance_fn: Optional[EnhanceFn] = None,
        available_fn: Optional[AvailableFn] = None,
    ) -> None:
        self._enhance_fn = enhance_fn
        self._available_fn = available_fn

    def is_available(self) -> bool:
        if self._enhance_fn is None:
            return False
        if self._available_fn is None:
            return True
        try:
            return bool(self._available_fn())
        except Exception:
            return False

    def plan(self, user_prompt: str, seed: int = 42) -> DeepyAssetPlan:
        clean_prompt = (user_prompt or "").strip()
        if not clean_prompt:
            return _fallback_plan("", "未輸入 Prompt")
        if not self.is_available():
            return _fallback_plan(clean_prompt, "Deepy 本地 LLM 離線或獨立模式")

        try:
            assert self._enhance_fn is not None
            outputs = self._enhance_fn(
                [clean_prompt],
                DEEPY_3D_PLANNER_INSTRUCTIONS,
                512,
                max(0, int(seed)),
            )
            raw_text = str(outputs[0]) if outputs else ""
        except Exception as exc:
            return _fallback_plan(clean_prompt, f"Deepy 推論例外: {exc}")

        cleaned = strip_thinking_and_fences(raw_text)
        parsed = extract_first_json_object(cleaned)
        if parsed is None:
            return _fallback_plan(clean_prompt, "Deepy 回傳非合法 JSON 格式")

        # Normalize category & model defensively before Pydantic validation
        if isinstance(parsed.get("category"), str):
            cat_lower = parsed["category"].strip().lower()
            valid_cats = {c.value for c in AssetCategory}
            parsed["category"] = cat_lower if cat_lower in valid_cats else AssetCategory.PROP.value

        rec_model = str(parsed.get("recommended_generator_model", "") or "").strip()
        if rec_model not in _ALLOWED_MODELS:
            parsed["recommended_generator_model"] = "hunyuan3d_21_shape"

        try:
            return DeepyAssetPlan.model_validate(parsed)
        except Exception as exc:
            return _fallback_plan(clean_prompt, f"Deepy JSON 欄位驗證失敗: {exc}")
