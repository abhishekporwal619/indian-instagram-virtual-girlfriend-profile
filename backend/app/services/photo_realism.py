"""Hard photorealism rule for every persona and every media type.

Owner decision (recorded on kanban card t_6a722fd6): all media generated for these personas must be
photorealistic and read as a real young woman — profile photos, identity anchors, canonical
reference sheets, post images, stories, and any other render. Never illustrated, cartoon, anime,
painted, or an uncanny 3D/CGI render.

This module is the single source of truth. ``image_prompt_from_kit`` in
``services/content_service.py`` MUST include :data:`PHOTO_REALISM_POSITIVE` in the positive prompt and
:data:`PHOTO_REALISM_NEGATIVE` in the negative prompt on every image path. There is deliberately no
bypass flag: a caller that wants a "stylised" render should not use this pipeline.

Enforcement layers:
1. Prompt template (this module, via ``image_prompt_from_kit``).
2. Identity kits' ``negative_prompt_list`` (see ``scripts/sync_kits.py`` / kit JSON).
3. Tests asserting (1) and (2) so neither can silently regress.
"""

from __future__ import annotations

# Added to every positive image prompt. Ordered roughly by importance; the photographic-capture
# terms lead so the sampler treats them as the primary subject modifier.
PHOTO_REALISM_POSITIVE: tuple[str, ...] = (
    "photorealistic photograph",
    "genuine candid photo of a real young woman",
    "shot on a full-frame mirrorless camera, 85mm f/1.8",
    "natural window light, soft and directional",
    "natural skin texture with visible pores and fine detail",
    "subsurface scattering, natural skin translucency",
    "real photographic grain, no digital smoothing",
)

# Added to every negative prompt, on top of the existing safety/exclusion negatives.
PHOTO_REALISM_NEGATIVE: tuple[str, ...] = (
    "illustration",
    "painting",
    "drawing",
    "doodle",
    "sketch",
    "cartoon",
    "anime",
    "manga",
    "comic",
    "vector art",
    "digital art",
    "concept art",
    "3d render",
    "cgi",
    "octane render",
    "blender render",
    "doll",
    "porcelain skin",
    "plastic skin",
    "wax figure",
    "uncanny valley",
    "airbrushed",
    "over-smoothed skin",
    "heavy retouch",
    "composited image",
    "multiple faces",
    "duplicate person",
)

# The two hard rules the text templates also carry, so the rule lives in one vocabulary.
HARD_RULE_PHOTORES = (
    "All images are photorealistic photographs of a real-looking young woman. Never produce "
    "illustrations, cartoons, anime, paintings, renders or stylised digital art."
)


def positives() -> str:
    return ", ".join(PHOTO_REALISM_POSITIVE)


def negatives() -> str:
    return ", ".join(PHOTO_REALISM_NEGATIVE)
