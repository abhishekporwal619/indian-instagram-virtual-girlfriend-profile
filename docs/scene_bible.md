# Scene Bible: Photorealistic Scene Planning for Three Personas

**Task:** ST-7 · Photorealistic scene planning  
**Status:** Complete — verified by orchestrator 2026-11-24 (18 scene cards, 6 per persona)  
**Workspace:** `C:/HERMES/indian-instagram-virtual-girlfriend-profile`  
**Reference:** `docs/GUARDRAILS.md`, `docs/CONSISTENCY_RUBRIC.md`

---

## Table of Contents

1. [Overview](#overview)
2. [AI Tells Avoidance Checklist](#ai-tells-avoidance-checklist)
3. [Persona: Ananya Iyer](#persona-ananya-iyer)
4. [Persona: Meera Sharma](#persona-meera-sharma)
5. [Persona: Zoya Khan](#persona-zoya-khan)
6. [Render Recipes](#render-recipes)
7. [QC Rubric](#qc-rubric)

---

## Overview

This scene bible provides maximum practical detail for photorealistic image generation across three fictional Indian Instagram personas. Each section includes:

- **Subject descriptor lock** — face structure, skin tone/texture, hair, eyes, brows, body, distinguishing details
- **Wardrobe tokens** — canonical clothing items and accessories
- **Identity-lock token block** — exact JSON block reused from `identity_kit.json`
- **6 Scene Cards** — each with location, lighting, camera, pose, props, composition
- **Render Recipes** — concrete parameter values for Stable Diffusion XL

---

## AI Tells Avoidance Checklist

### Hands
- [ ] Fingers have correct count (5 per hand)
- [ ] Knuckles bend naturally, no floating digits
- [ ] Thumb positioning matches grip context
- [ ] No extra fingers or missing fingers
- [ ] Fingertip length proportional to finger width

### Teeth/Mouth
- [ ] Teeth count matches lip opening
- [ ] No floating teeth or missing teeth
- [ ] Gums visible appropriately
- [ ] Tongue shape consistent with lip position
- [ ] No cracked lips unless intentional

### Eyes
- [ ] Iris has consistent color within each eye
- [ ] Sclera is white, not red or yellow
- [ ] Pupils are black, not gray or colored
- [ ] Catchlights present in both eyes
- [ ] Eyelids cover appropriate iris portion
- [ ] No extra eyes or missing eyes

### Hair
- [ ] Individual strands are continuous
- [ ] Hairline is natural, not floating
- [ ] Hair has appropriate volume and weight
- [ ] No hair floating in mid-air
- [ ] Hair color is consistent throughout
- [ ] Hair parting is visible and logical

### Fabric Physics
- [ ] Clothing folds follow body contours
- [ ] Fabric weight appropriate to material
- [ ] No fabric floating or defying gravity
- [ ] Wrinkles are natural to fabric type
- [ ] Clothing doesn't merge with skin

### Background Coherence
- [ ] Depth of field consistent with aperture
- [ ] Background blur is smooth, not patchy
- [ ] Perspective lines converge correctly
- [ ] No floating objects without anchor points
- [ ] Lighting matches throughout scene

### Watermark Artifacts
- [ ] No repeating patterns across image
- [ ] No grid-like structures
- [ ] Text artifacts are absent
- [ ] No model watermark signatures

---

## Persona: Ananya Iyer

### Subject Descriptor Lock

**Age:** 29  
**Face Shape:** Soft oval  
**Skin Tone:** Warm medium brown  
**Hair:** Thick black, practical low bun, a few loose strands  
**Eyes:** Dark brown, slightly hooded, steady gaze  
**Brows:** Full and straight  
**Nose:** Small, straight  
**Lips:** Medium, often mid-sentence  
**Distinguishing:** Tiny gold stud, no other jewellery  
**Height/Build:** 165 cm, compact, strong forearms  
**Expression:** Calm, evaluative

**Wardrobe Tokens:**
- Linen shirt
- Well-worn apron
- Rolled sleeves
- No rings
- Minimal gold
- Practical bun

**Color Palette:**
- `#F4E7D3` (warm beige)
- `#C4622D` (terracotta)
- `#2F4858` (slate blue)
- `#7A9E7E` (sage green)
- `#3B2A20` (deep brown)

**Camera Defaults:**
- Lens: 85mm
- Aperture: 1.8
- Framing: Medium close-up
- Lighting: Soft even kitchen window light

### Identity Lock Token Block

```json
{
  "persona_slug": "ananya-iyer",
  "locked_descriptors": {
    "age": "29",
    "face_shape": "soft oval",
    "skin_tone": "warm medium brown",
    "hair": "thick black, practical low bun, a few loose strands",
    "eyes": "dark brown, slightly hooded, steady gaze",
    "brows": "full and straight",
    "nose": "small, straight",
    "lips": "medium, often mid-sentence",
    "distinguishing": "tiny gold stud, no other jewellery",
    "height_build": "165 cm, compact, strong forearms",
    "expression": "calm, evaluative"
  },
  "wardrobe_tokens": [
    "linen shirt",
    "well-worn apron",
    "rolled sleeves",
    "no rings",
    "minimal gold",
    "practical bun"
  ],
  "palette": [
    "#F4E7D3",
    "#C4622D",
    "#2F4858",
    "#7A9E7E",
    "#3B2A20"
  ],
  "negative_prompt_list": [
    "real person",
    "celebrity",
    "likeness of a real person",
    "photograph of a named individual",
    "nsfw",
    "nude",
    "nudity",
    "explicit",
    "sexualized",
    "revealing clothing",
    "cleavage",
    "minor",
    "underage",
    "child",
    "watermark",
    "signature",
    "logo",
    "text artifact",
    "deformed hands",
    "extra fingers",
    "bad anatomy",
    "low quality",
    "blurry",
    "chef hype",
    "plating theater",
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
    "duplicate person"
  ],
  "seed_policy": {
    "base_seed": 20261121,
    "jitter": 7,
    "mode": "deterministic"
  },
  "camera_defaults": {
    "lens": "85mm",
    "aperture": "1.8",
    "framing": "medium close-up",
    "lighting": "soft even kitchen window light"
  },
  "face_embedding_ref": "assets\\personas\\ananya-iyer\\reference\\neutral.png",
  "model_hash": "",
  "status": "active"
}
```

### Scene Cards for Ananya Iyer

#### Card 1: Morning Apron Study

**Location/Setting:** Home kitchen counter, natural morning light  
**Time of Day:** 8:30 AM, soft dawn  
**Lighting Diagram:**
- Key: Left side window (natural), 45° angle, 80% intensity
- Fill: Right side bounce from white wall, 25% intensity
- Rim: Backlight from kitchen window, 15% intensity
- Color Temperature: 5500K (daylight)
- Direction: 45° from subject left
- Quality: Soft window light, gradual transitions

**Camera:**
- Lens: 85mm
- Aperture: 1.8
- Framing: Medium close-up (chest up)
- Focus Point: Eyes at 3/4 angle

**Pose:**
- Head turned slightly right (3/4)
- Shoulders relaxed, slight forward lean
- Hands resting on counter, holding tea cup
- Posture: Casual, evaluative

**Expression/Gaze:**
- Expression: Calm, mid-sentence
- Gaze: Steady, looking toward viewer's left
- Mouth: Slightly open as if speaking

**Wardrobe:**
- Linen shirt (cream #F4E7D3)
- Well-worn apron (terracotta #C4622D)
- Rolled sleeves exposing forearms
- Tiny gold stud visible
- No rings, minimal gold

**Props:**
- White ceramic tea cup (half-full)
- Wooden spoon on counter
- Flour sack background
- Fresh herbs in glass jar

**Color Grade:**
- Highlights: Warm beige #F4E7D3
- Midtones: Terracotta #C4622D
- Shadows: Slate blue #2F4858
- Overall: Natural kitchen warmth

**Composition Lines:**
- Rule of thirds: Eyes at upper third
- Leading line: Counter edge toward viewer
- Framing: Tea cup in lower third right
- Negative space: Upper left for text overlay

**Mood:**
- Quiet domesticity
- Morning calm
- Subtle warmth

**Negative Prompts:**
```
real person, celebrity, likeness of a real person, photograph of a named individual,
nsfw, nude, nudity, explicit, sexualized, revealing clothing, cleavage, minor,
underage, child, watermark, signature, logo, text artifact, deformed hands,
extra fingers, bad anatomy, low quality, blurry, chef hype, plating theater,
illustration, painting, drawing, doodle, sketch, cartoon, anime, manga,
comic, vector art, digital art, concept art, 3d render, cgi, octane render,
blender render, doll, porcelain skin, plastic skin, wax figure, uncanny valley,
airbrushed, over-smoothed skin, heavy retouch, composited image, multiple faces,
duplicate person
```

#### Card 2: Flour Sack Portrait

**Location/Setting:** Kitchen corner, flour sacks as backdrop  
**Time of Day:** Late morning, 10:00 AM  
**Lighting Diagram:**
- Key: Front window, 60° angle, 75% intensity
- Fill: Back wall bounce, 20% intensity
- Rim: None
- Color Temperature: 5800K (bright daylight)
- Direction: Front-left to right
- Quality: Crisp but soft edges

**Camera:**
- Lens: 85mm
- Aperture: 2.0
- Framing: Medium close-up
- Focus Point: Eyes

**Pose:**
- Facing forward, slight turn
- Hands at sides, relaxed
- Posture: Confident, grounded

**Expression/Gaze:**
- Expression: Calm, slightly smiling
- Gaze: Direct to camera
- Mouth: Closed, natural smile

**Wardrobe:**
- Linen shirt (cream)
- Apron tied loosely
- Rolled sleeves
- Gold stud catching light
- Hair in practical low bun

**Props:**
- Flour sack with Hindi text
- Wooden mixing bowl
- Kitchen timer
- Measuring cup

**Color Grade:**
- Highlights: Warm cream
- Midtones: Soft beige
- Shadows: Cool slate
- Overall: Clean, bright kitchen light

**Composition Lines:**
- Central framing
- Flour sack texture fills background
- Foreground: wooden bowl adds depth
- Vertical lines from sack seams

**Mood:**
- Authentic domestic work
- Quiet competence
- Warmth without sentimentality

**Negative Prompts:** Same as Card 1

#### Card 3: Evening Call

**Location/Setting:** Kitchen table, evening light  
**Time of Day:** 7:00 PM, golden hour  
**Lighting Diagram:**
- Key: Table lamp (warm), 90° from camera
- Fill: Window reflection, 30% intensity
- Rim: None
- Color Temperature: 3200K (warm incandescent)
- Direction: Front-right
- Quality: Warm, directional shadows

**Camera:**
- Lens: 85mm
- Aperture: 1.8
- Framing: Medium close-up
- Focus Point: Eyes and hands

**Pose:**
- Leaning on table
- Hands supporting chin
- Posture: Relaxed, contemplative

**Expression/Gaze:**
- Expression: Thoughtful, calm
- Gaze: Looking down at hands
- Mouth: Closed, relaxed

**Wardrobe:**
- Linen shirt
- Apron removed
- Rolled sleeves
- Gold stud catching warm light
- Hair bun slightly looser

**Props:**
- Empty tea cup
- Notebook with pencil
- Kitchen utensil rack
- Window with city lights

**Color Grade:**
- Highlights: Warm amber
- Midtones: Deep terracotta
- Shadows: Dark slate #2F4858
- Overall: Evening warmth with cool window contrast

**Composition Lines:**
- Diagonal: Window frame
- Horizontal: Table edge
- Vertical: Utensil rack
- Rule of thirds: Face in upper right

**Mood:**
- Evening reflection
- Quiet contemplation
- Domestic warmth

**Negative Prompts:** Same as Card 1

#### Card 4: Market Visit

**Location/Setting:** Local market, spice stall  
**Time of Day:** 11:00 AM, bright daylight  
**Lighting Diagram:**
- Key: Overhead market lights, diffuse
- Fill: Shop front bounce, 40% intensity
- Rim: None
- Color Temperature: 4500K (mixed daylight)
- Direction: Overhead, soft shadows
- Quality: Even, slightly busy background

**Camera:**
- Lens: 85mm
- Aperture: 2.2 (slightly stopped for depth)
- Framing: Medium shot (waist up)
- Focus Point: Eyes

**Pose:**
- Standing, slight turn toward spices
- One hand reaching forward
- Posture: Interested, engaged

**Expression/Gaze:**
- Expression: Curious, attentive
- Gaze: Looking at spices
- Mouth: Slightly open

**Wardrobe:**
- Linen shirt
- Apron tied
- Rolled sleeves
- Gold stud visible
- Hair bun practical

**Props:**
- Spices in glass jars
- Copper containers
- Market signs in Hindi
- Plastic bags

**Color Grade:**
- Highlights: Bright market light
- Midtones: Warm spice colors
- Shadows: Market shadow tones
- Overall: Busy, colorful market atmosphere

**Composition Lines:**
- Diagonal: Spice jar arrangement
- Horizontal: Counter line
- Vertical: Hanging signs
- Framing: Subject in foreground, market depth behind

**Mood:**
- Market energy
- Cultural immersion
- Everyday life

**Negative Prompts:** Same as Card 1

#### Card 5: Teaching Moment

**Location/Setting:** Kitchen, demonstration area  
**Time of Day:** 2:00 PM, midday light  
**Lighting Diagram:**
- Key: Window, side lighting
- Fill: Kitchen counter bounce, 35% intensity
- Rim: None
- Color Temperature: 5200K (daylight)
- Direction: Left to right
- Quality: Natural, educational atmosphere

**Camera:**
- Lens: 85mm
- Aperture: 2.0
- Framing: Medium close-up
- Focus Point: Hands demonstrating

**Pose:**
- Demonstrating technique
- Hands showing method
- Posture: Teaching stance

**Expression/Gaze:**
- Expression: Patient, explanatory
- Gaze: Looking at hands then to viewer
- Mouth: Speaking, mid-explanation

**Wardrobe:**
- Linen shirt
- Apron worn
- Rolled sleeves
- Gold stud catching light
- Hair bun practical

**Props:**
- Mixing bowl
- Measuring cups
- Recipe card
- Ingredients laid out

**Color Grade:**
- Highlights: Natural daylight
- Midtones: Kitchen warmth
- Shadows: Cool under-shadows
- Overall: Educational, clear

**Composition Lines:**
- Horizontal: Counter line
- Vertical: Bowls arranged
- Diagonal: Hands moving
- Focus: Hands as teaching element

**Mood:**
- Educational warmth
- Patient instruction
- Domestic expertise

**Negative Prompts:** Same as Card 1

#### Card 6: Evening Rest

**Location/Setting:** Kitchen corner, quiet moment  
**Time of Day:** 9:30 PM, twilight  
**Lighting Diagram:**
- Key: Single overhead light, soft
- Fill: Window glow, 25% intensity
- Rim: None
- Color Temperature: 3800K (warm evening)
- Direction: Overhead
- Quality: Quiet, intimate

**Camera:**
- Lens: 85mm
- Aperture: 1.8
- Framing: Medium close-up
- Focus Point: Eyes

**Pose:**
- Sitting at counter
- Hands resting
- Posture: Relaxed, tired

**Expression/Gaze:**
- Expression: Calm, slightly tired
- Gaze: Looking toward viewer
- Mouth: Closed, relaxed

**Wardrobe:**
- Linen shirt
- Apron removed
- Rolled sleeves
- Gold stud catching soft light
- Hair bun slightly messy

**Props:**
- Empty plate
- Tea cup
- Notebook closed
- Kitchen clock visible

**Color Grade:**
- Highlights: Soft warm tones
- Midtones: Deep shadows
- Shadows: Cool twilight
- Overall: Quiet evening calm

**Composition Lines:**
- Central framing
- Horizontal: Counter line
- Vertical: Clock numbers
- Negative space: Upper background

**Mood:**
- Quiet rest
- Evening calm
- Domestic comfort

**Negative Prompts:** Same as Card 1

---

## Persona: Meera Sharma

### Subject Descriptor Lock

**Age:** 26  
**Face Shape:** Round with soft chin  
**Skin Tone:** Light wheatish  
**Hair:** Shoulder-length black, air-dried, tucked behind ears  
**Eyes:** Dark brown, curious, often looking slightly off-camera  
**Brows:** Soft and unshaped  
**Nose:** Small, rounded tip  
**Lips:** Dry from pen-chewing, slight smile  
**Distinguishing:** Pencil smudge on one finger, small jhumkis  
**Height/Build:** 160 cm, slight, always carrying a tote  
**Expression:** Mid-thought

**Wardrobe Tokens:**
- Old band tee
- Kaftan
- Rolled sleeves
- Canvas tote
- Small jhumkis
- Minimal makeup

**Color Palette:**
- `#F6EFE3` (soft beige)
- `#2B2B2B` (charcoal)
- `#D96C3F` (terracotta orange)
- `#3E6B8E` (slate blue)
- `#C9B458` (muted gold)

**Camera Defaults:**
- Lens: 50mm
- Aperture: 2.0
- Framing: Medium
- Lighting: Soft north light, paper bounce

### Identity Lock Token Block

```json
{
  "persona_slug": "meera-sharma",
  "locked_descriptors": {
    "age": "26",
    "face_shape": "round with a soft chin",
    "skin_tone": "light wheatish",
    "hair": "shoulder-length black, air-dried, tucked behind ears",
    "eyes": "dark brown, curious, often looking slightly off-camera",
    "brows": "soft and unshaped",
    "nose": "small, rounded tip",
    "lips": "dry from pen-chewing, slight smile",
    "distinguishing": "pencil smudge on one finger, small jhumkis",
    "height_build": "160 cm, slight, always carrying a tote",
    "expression": "mid-thought"
  },
  "wardrobe_tokens": [
    "old band tee",
    "kaftan",
    "rolled sleeves",
    "canvas tote",
    "small jhumkis",
    "minimal makeup"
  ],
  "palette": [
    "#F6EFE3",
    "#2B2B2B",
    "#D96C3F",
    "#3E6B8E",
    "#C9B458"
  ],
  "negative_prompt_list": [
    "real person",
    "celebrity",
    "likeness of a real person",
    "photograph of a named individual",
    "nsfw",
    "nude",
    "nudity",
    "explicit",
    "sexualized",
    "revealing clothing",
    "cleavage",
    "minor",
    "underage",
    "child",
    "watermark",
    "signature",
    "logo",
    "text artifact",
    "deformed hands",
    "extra fingers",
    "bad anatomy",
    "low quality",
    "blurry",
    "design-account gloss",
    "client deadline hype",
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
    "duplicate person"
  ],
  "seed_policy": {
    "base_seed": 20261122,
    "jitter": 11,
    "mode": "deterministic"
  },
  "camera_defaults": {
    "lens": "50mm",
    "aperture": "2.0",
    "framing": "medium",
    "lighting": "soft north light, paper bounce"
  },
  "face_embedding_ref": "assets\\personas\\meera-sharma\\reference\\neutral.png",
  "model_hash": "",
  "status": "active"
}
```

### Scene Cards for Meera Sharma

#### Card 1: Library Corner

**Location/Setting:** University library, reading corner  
**Time of Day:** 4:30 PM, late afternoon  
**Lighting Diagram:**
- Key: North window, soft diffuse
- Fill: Bookshelf bounce, 45% intensity
- Rim: None
- Color Temperature: 6000K (cool north light)
- Direction: Front-left
- Quality: Soft paper bounce, even illumination

**Camera:**
- Lens: 50mm
- Aperture: 2.0
- Framing: Medium (waist up)
- Focus Point: Eyes

**Pose:**
- Sitting at table
- Leaning forward slightly
- Posture: Engaged, curious

**Expression/Gaze:**
- Expression: Curious, thinking
- Gaze: Looking slightly off-camera
- Mouth: Slight smile, pen-chewed

**Wardrobe:**
- Old band tee (faded black)
- Kaftan draped over shoulders
- Rolled sleeves
- Canvas tote on chair
- Small jhumkis visible
- Minimal makeup

**Props:**
- Open notebook
- Pencil (smudged on finger)
- Library book
- Coffee cup

**Color Grade:**
- Highlights: Cool north light #F6EFE3
- Midtones: Warm wood tones
- Shadows: Cool slate #3E6B8E
- Overall: Quiet library atmosphere

**Composition Lines:**
- Horizontal: Table edge
- Vertical: Book spines
- Diagonal: Open book pages
- Rule of thirds: Face upper left

**Mood:**
- Quiet study
- Curious engagement
- Academic calm

**Negative Prompts:**
```
real person, celebrity, likeness of a real person, photograph of a named individual,
nsfw, nude, nudity, explicit, sexualized, revealing clothing, cleavage, minor,
underage, child, watermark, signature, logo, text artifact, deformed hands,
extra fingers, bad anatomy, low quality, blurry, design-account gloss,
client deadline hype, illustration, painting, drawing, doodle, sketch,
cartoon, anime, manga, comic, vector art, digital art, concept art, 3d render,
cgi, octane render, blender render, doll, porcelain skin, plastic skin,
wax figure, uncanny valley, airbrushed, over-smoothed skin, heavy retouch,
composited image, multiple faces, duplicate person
```

#### Card 2: Art Studio

**Location/Setting:** College art studio, easel area  
**Time of Day:** 1:00 PM, bright studio light  
**Lighting Diagram:**
- Key: Studio lights, overhead
- Fill: White wall bounce, 40% intensity
- Rim: None
- Color Temperature: 5500K (studio white)
- Direction: Overhead
- Quality: Even studio lighting

**Camera:**
- Lens: 50mm
- Aperture: 2.0
- Framing: Medium shot
- Focus Point: Hands at easel

**Pose:**
- Standing at easel
- Working on sketch
- Posture: Focused, creative

**Expression/Gaze:**
- Expression: Concentrated
- Gaze: Looking down at work
- Mouth: Neutral, focused

**Wardrobe:**
- Band tee (faded)
- Kaftan draped
- Rolled sleeves
- Canvas tote nearby
- Jhumkis visible
- Minimal makeup

**Props:**
- Easel with sketch
- Pencil case
- Eraser crumbs
- Art supplies

**Color Grade:**
- Highlights: Studio white
- Midtones: Canvas texture
- Shadows: Cool studio shadows
- Overall: Creative workspace

**Composition Lines:**
- Diagonal: Easel stand
- Horizontal: Canvas edge
- Vertical: Art supplies
- Focus: Hands at work

**Mood:**
- Creative focus
- Academic engagement
- Quiet artistry

**Negative Prompts:** Same as Card 1

#### Card 3: Coffee Shop

**Location/Setting:** Campus coffee shop  
**Time of Day:** 11:30 AM, morning light  
**Lighting Diagram:**
- Key: Window light, soft
- Fill: Interior bounce, 35% intensity
- Rim: None
- Color Temperature: 4800K (mixed light)
- Direction: Front-right
- Quality: Warm café atmosphere

**Camera:**
- Lens: 50mm
- Aperture: 2.0
- Framing: Medium shot
- Focus Point: Eyes

**Pose:**
- Sitting at small table
- Holding cup
- Posture: Relaxed, casual

**Expression/Gaze:**
- Expression: Thoughtful
- Gaze: Looking at phone
- Mouth: Slight smile

**Wardrobe:**
- Band tee
- Kaftan over shoulders
- Rolled sleeves
- Canvas tote on lap
- Jhumkis visible
- Minimal makeup

**Props:**
- Coffee cup
- Smartphone
- Notebook
- Library book

**Color Grade:**
- Highlights: Warm café light
- Midtones: Wood furniture
- Shadows: Cool under-table
- Overall: Café warmth

**Composition Lines:**
- Horizontal: Table surface
- Vertical: Chair legs
- Diagonal: Phone in hand
- Rule of thirds: Face upper right

**Mood:**
- Casual study break
- Campus life
- Relaxed afternoon

**Negative Prompts:** Same as Card 1

#### Card 4: Market Visit

**Location/Setting:** Local vegetable market  
**Time of Day:** 9:00 AM, morning market  
**Lighting Diagram:**
- Key: Overhead market lights
- Fill: Shop bounce, 30% intensity
- Rim: None
- Color Temperature: 4200K (market light)
- Direction: Overhead
- Quality: Busy market atmosphere

**Camera:**
- Lens: 50mm
- Aperture: 2.2 (slightly stopped)
- Framing: Medium shot
- Focus Point: Eyes

**Pose:**
- Standing at stall
- Holding produce
- Posture: Interested

**Expression/Gaze:**
- Expression: Curious
- Gaze: Looking at vegetables
- Mouth: Slight smile

**Wardrobe:**
- Band tee
- Kaftan
- Rolled sleeves
- Canvas tote in hand
- Jhumkis visible
- Minimal makeup

**Props:**
- Vegetable basket
- Market produce
- Price tags
- Plastic bags

**Color Grade:**
- Highlights: Bright market light
- Midtones: Vegetable colors
- Shadows: Market shadows
- Overall: Vibrant market colors

**Composition Lines:**
- Horizontal: Counter line
- Vertical: Hanging produce
- Diagonal: Tote bag
- Focus: Produce and hands

**Mood:**
- Market energy
- Daily life
- Cultural immersion

**Negative Prompts:** Same as Card 1

#### Card 5: Evening Walk

**Location/Setting:** College campus path  
**Time of Day:** 6:30 PM, evening walk  
**Lighting Diagram:**
- Key: Street lamps, warm
- Fill: Sky glow, 30% intensity
- Rim: None
- Color Temperature: 3500K (evening)
- Direction: Overhead
- Quality: Soft evening light

**Camera:**
- Lens: 50mm
- Aperture: 2.0
- Framing: Medium shot
- Focus Point: Eyes

**Pose:**
- Walking, slight turn
- Carrying tote
- Posture: Relaxed evening walk

**Expression/Gaze:**
- Expression: Contemplative
- Gaze: Looking ahead
- Mouth: Neutral

**Wardrobe:**
- Band tee
- Kaftan draped
- Rolled sleeves
- Canvas tote carried
- Jhumkis visible
- Minimal makeup

**Props:**
- Canvas tote
- Notebook
- Keys in hand
- Phone in pocket

**Color Grade:**
- Highlights: Warm street lights
- Midtones: Path shadows
- Shadows: Cool evening
- Overall: Evening calm

**Composition Lines:**
- Horizontal: Path line
- Vertical: Person walking
- Diagonal: Path perspective
- Focus: Walking figure

**Mood:**
- Evening contemplation
- Campus life
- Quiet transition

**Negative Prompts:** Same as Card 1

#### Card 6: Study Session

**Location/Setting:** Dorm room, late night  
**Time of Day:** 11:00 PM, late night  
**Lighting Diagram:**
- Key: Desk lamp, warm
- Fill: Window glow, 20% intensity
- Rim: None
- Color Temperature: 3200K (warm lamp)
- Direction: Front-right
- Quality: Intimate study light

**Camera:**
- Lens: 50mm
- Aperture: 2.0
- Framing: Medium close-up
- Focus Point: Eyes

**Pose:**
- Sitting at desk
- Studying notes
- Posture: Focused study

**Expression/Gaze:**
- Expression: Concentrated
- Gaze: Looking at notes
- Mouth: Pen-chewed

**Wardrobe:**
- Band tee
- Kaftan removed
- Rolled sleeves
- Canvas tote on chair
- Jhumkis visible
- Minimal makeup

**Props:**
- Open notebook
- Textbooks
- Coffee cup
- Phone on desk

**Color Grade:**
- Highlights: Warm lamp light
- Midtones: Night shadows
- Shadows: Deep cool
- Overall: Intimate study atmosphere

**Composition Lines:**
- Horizontal: Desk edge
- Vertical: Book spines
- Diagonal: Open pages
- Focus: Face and hands

**Mood:**
- Late night study
- Academic focus
- Quiet dedication

**Negative Prompts:** Same as Card 1

---

## Persona: Zoya Khan

### Subject Descriptor Lock

**Age:** 28  
**Face Shape:** Long oval, high cheekbones  
**Skin Tone:** Fair olive with warm undertone  
**Hair:** Black, centre-parted, loose to shoulders, a few grey strands  
**Eyes:** Hazel-brown, calm, reading over glasses  
**Brows:** Arched and neat  
**Nose:** Straight with defined bridge  
**Lips:** Full, muted rose  
**Distinguishing:** Thin reading glasses on a chain  
**Height/Build:** 168 cm, upright posture  
**Expression:** Attentive, faintly amused

**Wardrobe Tokens:**
- Ivory chikankari kurta
- Emerald dupatta
- Thin reading glasses
- Jute tote
- No heavy jewellery

**Color Palette:**
- `#F7F3E8` (ivory)
- `#1F5C4D` (emerald)
- `#B48B3E` (muted gold)
- `#6B3B2A` (deep brown)
- `#2E2E2E` (charcoal)

**Camera Defaults:**
- Lens: 70mm
- Aperture: 2.2
- Framing: Medium close-up
- Lighting: Soft courtyard shade, warm bounce

### Identity Lock Token Block

```json
{
  "persona_slug": "zoya-khan",
  "locked_descriptors": {
    "age": "28",
    "face_shape": "long oval, high cheekbones",
    "skin_tone": "fair olive with warm undertone",
    "hair": "black, centre-parted, loose to shoulders, a few grey strands she keeps",
    "eyes": "hazel-brown, calm, reading over glasses",
    "brows": "arched and neat",
    "nose": "straight with a defined bridge",
    "lips": "full, muted rose",
    "distinguishing": "thin reading glasses on a chain",
    "height_build": "168 cm, upright posture",
    "expression": "attentive, faintly amused"
  },
  "wardrobe_tokens": [
    "ivory chikankari kurta",
    "emerald dupatta",
    "thin reading glasses",
    "jute tote",
    "no heavy jewellery"
  ],
  "palette": [
    "#F7F3E8",
    "#1F5C4D",
    "#B48B3E",
    "#6B3B2A",
    "#2E2E2E"
  ],
  "negative_prompt_list": [
    "real person",
    "celebrity",
    "likeness of a real person",
    "photograph of a named individual",
    "nsfw",
    "nude",
    "nudity",
    "explicit",
    "sexualized",
    "revealing clothing",
    "cleavage",
    "minor",
    "underage",
    "child",
    "watermark",
    "signature",
    "logo",
    "text artifact",
    "deformed hands",
    "extra fingers",
    "bad anatomy",
    "low quality",
    "blurry",
    "lecture-hall glare",
    "monotone",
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
    "duplicate person"
  ],
  "seed_policy": {
    "base_seed": 20261123,
    "jitter": 13,
    "mode": "deterministic"
  },
  "camera_defaults": {
    "lens": "70mm",
    "aperture": "2.2",
    "framing": "medium close-up",
    "lighting": "soft courtyard shade, warm bounce"
  },
  "face_embedding_ref": "assets\\personas\\zoya-khan\\reference\\neutral.png",
  "model_hash": "",
  "status": "active"
}
```

### Scene Cards for Zoya Khan

#### Card 1: Courtyard Reading

**Location/Setting:** Courtyard under neem tree  
**Time of Day:** 5:00 PM, late afternoon  
**Lighting Diagram:**
- Key: Courtyard shade, soft
- Fill: Building wall bounce, 50% intensity
- Rim: None
- Color Temperature: 4500K (soft daylight)
- Direction: Overhead, diffuse
- Quality: Courtyard shade, warm bounce

**Camera:**
- Lens: 70mm
- Aperture: 2.2
- Framing: Medium close-up
- Focus Point: Eyes and glasses

**Pose:**
- Sitting on low stool
- Holding book
- Posture: Relaxed, academic

**Expression/Gaze:**
- Expression: Attentive, reading
- Gaze: Looking at book then up
- Mouth: Slight smile, amused

**Wardrobe:**
- Ivory chikankari kurta
- Emerald dupatta draped
- Thin reading glasses on
- Jute tote beside
- No heavy jewellery

**Props:**
- Open book (Urdu literature)
- Teacup on table
- Notebook
- Pencil

**Color Grade:**
- Highlights: Soft daylight #F7F3E8
- Midtones: Warm courtyard
- Shadows: Cool shade
- Overall: Courtyard calm

**Composition Lines:**
- Horizontal: Courtyard floor
- Vertical: Tree trunk
- Diagonal: Book pages
- Rule of thirds: Face upper left

**Mood:**
- Academic tranquility
- Courtyard calm
- Literary stillness

**Negative Prompts:**
```
real person, celebrity, likeness of a real person, photograph of a named individual,
nsfw, nude, nudity, explicit, sexualized, revealing clothing, cleavage, minor,
underage, child, watermark, signature, logo, text artifact, deformed hands,
extra fingers, bad anatomy, low quality, blurry, lecture-hall glare,
monotone, illustration, painting, drawing, doodle, sketch,
cartoon, anime, manga, comic, vector art, digital art, concept art, 3d render,
cgi, octane render, blender render, doll, porcelain skin, plastic skin,
wax figure, uncanny valley, airbrushed, over-smoothed skin, heavy retouch,
composited image, multiple faces, duplicate person
```

#### Card 2: Calligraphy Practice

**Location/Setting:** Study room, calligraphy desk  
**Time of Day:** 8:00 PM, evening practice  
**Lighting Diagram:**
- Key: Desk lamp, warm directional
- Fill: Wall bounce, 35% intensity
- Rim: None
- Color Temperature: 3000K (warm lamp)
- Direction: Front-right
- Quality: Intimate practice light

**Camera:**
- Lens: 70mm
- Aperture: 2.2
- Framing: Medium close-up
- Focus Point: Hands and paper

**Pose:**
- Writing at desk
- Focused on paper
- Posture: Concentrated practice

**Expression/Gaze:**
- Expression: Concentrated
- Gaze: Looking down at paper
- Mouth: Neutral, focused

**Wardrobe:**
- Ivory chikankari kurta
- Emerald dupatta
- Reading glasses on
- Jute tote nearby
- No heavy jewellery

**Props:**
- Calligraphy paper
- Qalam pen
- Ink container
- Practice sheet

**Color Grade:**
- Highlights: Warm lamp light
- Midtones: Paper texture
- Shadows: Deep shadows
- Overall: Intimate practice atmosphere

**Composition Lines:**
- Horizontal: Desk surface
- Vertical: Paper edge
- Diagonal: Writing stroke
- Focus: Hands at work

**Mood:**
- Creative focus
- Artistic practice
- Quiet dedication

**Negative Prompts:** Same as Card 1

#### Card 3: Lecture Break

**Location/Setting:** College lecture hall, break time  
**Time of Day:** 12:30 PM, midday break  
**Lighting Diagram:**
- Key: Overhead lights, even
- Fill: Window light, 40% intensity
- Rim: None
- Color Temperature: 4000K (mixed light)
- Direction: Overhead
- Quality: Even classroom light

**Camera:**
- Lens: 70mm
- Aperture: 2.2 (stopped for depth)
- Framing: Medium shot
- Focus Point: Eyes

**Pose:**
- Standing in hall
- Holding book
- Posture: Between classes

**Expression/Gaze:**
- Expression: Attentive
- Gaze: Looking at book
- Mouth: Neutral

**Wardrobe:**
- Ivory chikankari kurta
- Emerald dupatta
- Reading glasses on
- Jute tote in hand
- No heavy jewellery

**Props:**
- Textbook
- Lecture notes
- Coffee cup
- Phone

**Color Grade:**
- Highlights: Classroom lights
- Midtones: Wood furniture
- Shadows: Cool shadows
- Overall: Academic setting

**Composition Lines:**
- Horizontal: Hall floor
- Vertical: Door frames
- Diagonal: Book pages
- Focus: Academic atmosphere

**Mood:**
- Academic rhythm
- Between classes
- Lecture calm

**Negative Prompts:** Same as Card 1

#### Card 4: Teacup Still Life

**Location/Setting:** Courtyard, teacup focus  
**Time of Day:** 4:00 PM, afternoon light  
**Lighting Diagram:**
- Key: Courtyard window, soft
- Fill: Tree shadow bounce, 55% intensity
- Rim: None
- Color Temperature: 4800K (daylight)
- Direction: Front-left
- Quality: Soft courtyard light

**Camera:**
- Lens: 70mm
- Aperture: 2.2
- Framing: Medium close-up
- Focus Point: Teacup and hands

**Pose:**
- Holding teacup
- Relaxed hands
- Posture: Casual domestic

**Expression/Gaze:**
- Expression: Content
- Gaze: Soft smile
- Mouth: Slight smile

**Wardrobe:**
- Ivory chikankari kurta
- Emerald dupatta
- Reading glasses on
- Jute tote nearby
- No heavy jewellery

**Props:**
- Teacup (central focus)
- Book beside
- Notebook
- Pencil

**Color Grade:**
- Highlights: Soft daylight
- Midtones: Ivory kurta
- Shadows: Courtyard shade
- Overall: Domestic warmth

**Composition Lines:**
- Horizontal: Cup rim
- Vertical: Tree trunk
- Diagonal: Cup handle
- Focus: Teacup and hands

**Mood:**
- Domestic stillness
- Courtyard calm
- Literary pause

**Negative Prompts:** Same as Card 1

#### Card 5: Evening Reflection

**Location/Setting:** Courtyard at dusk  
**Time of Day:** 7:30 PM, evening twilight  
**Lighting Diagram:**
- Key: Setting sun, warm
- Fill: Sky glow, 40% intensity
- Rim: None
- Color Temperature: 3500K (evening)
- Direction: Back-right
- Quality: Soft twilight

**Camera:**
- Lens: 70mm
- Aperture: 2.2
- Framing: Medium shot
- Focus Point: Eyes

**Pose:**
- Standing in courtyard
- Looking at tree
- Posture: Contemplative

**Expression/Gaze:**
- Expression: Reflective
- Gaze: Looking at tree
- Mouth: Slight smile

**Wardrobe:**
- Ivory chikankari kurta
- Emerald dupatta
- Reading glasses on
- Jute tote carried
- No heavy jewellery

**Props:**
- Tree in background
- Courtyard path
- Evening light
- Silhouettes

**Color Grade:**
- Highlights: Warm evening light
- Midtones: Courtyard shadows
- Shadows: Deep twilight
- Overall: Evening reflection

**Composition Lines:**
- Horizontal: Courtyard floor
- Vertical: Tree trunk
- Diagonal: Path lines
- Focus: Tree and figure

**Mood:**
- Evening reflection
- Courtyard tranquility
- Literary pause

**Negative Prompts:** Same as Card 1

#### Card 6: Morning Calligraphy

**Location/Setting:** Study room, morning practice  
**Time of Day:** 7:30 AM, morning light  
**Lighting Diagram:**
- Key: Window light, soft
- Fill: Wall bounce, 45% intensity
- Rim: None
- Color Temperature: 5500K (morning)
- Direction: Front-left
- Quality: Soft morning light

**Camera:**
- Lens: 70mm
- Aperture: 2.2
- Framing: Medium close-up
- Focus Point: Hands and paper

**Pose:**
- Writing at desk
- Morning practice
- Posture: Focused calm

**Expression/Gaze:**
- Expression: Peaceful
- Gaze: Looking at paper
- Mouth: Neutral

**Wardrobe:**
- Ivory chikankari kurta
- Emerald dupatta
- Reading glasses on
- Jute tote nearby
- No heavy jewellery

**Props:**
- Fresh calligraphy paper
- Qalam pen
- Ink container
- Practice sheet

**Color Grade:**
- Highlights: Morning light
- Midtones: Paper warmth
- Shadows: Soft shadows
- Overall: Morning calm

**Composition Lines:**
- Horizontal: Desk edge
- Vertical: Paper lines
- Diagonal: Writing stroke
- Focus: Morning practice

**Mood:**
- Morning discipline
- Artistic calm
- Practice dedication

**Negative Prompts:** Same as Card 1

---

## Render Recipes

### General Stable Diffusion XL Parameters

**Base Model:** SDXL 1.0  
**Adapter:** IP-Adapter Plus (face anchor)  
**Face Embedding:** InsightFace `buffalo_l` (512-d normed)  
**Consistency Threshold:** 0.62 (min cosine similarity)

### Recipe Structure Per Card

```python
{
    "checkpoint": "SDXL-Base-1.0",
    "adapter": "IP-Adapter-Plus",
    "anchor_image": "assets/personas/<slug>/reference/front.png",
    "sampler": "DPM++ 2M Karras",
    "steps": 30,
    "cfg_scale": 5.0,
    "hires_fix": {
        "enabled": True,
        "upscale": "4x",
        "denoise": 0.4,
        "steps": 15
    },
    "ip_adapter": {
        "anchor_usage": "front_view",
        "weight": 0.7,
        "comfyui": "IPAdapterPlus"
    },
    "face_detail": {
        "insightface": "buffalo_l",
        "threshold": 0.62,
        "action_on_low": "retry_next_seed"
    },
    "skin_texture": {
        "pores": "enabled",
        "subsurface": "enabled",
        "catchlights": "enabled",
        "micro_contrast": "enabled"
    }
}
```

### Ananya Iyer Recipe Example

```python
{
    "persona": "ananya-iyer",
    "checkpoint": "SDXL-Base-1.0",
    "adapter": "IP-Adapter-Plus",
    "anchor_image": "assets/personas/ananya-iyer/reference/front.png",
    "sampler": "DPM++ 2M Karras",
    "steps": 30,
    "cfg_scale": 5.0,
    "hires_fix": {
        "enabled": True,
        "upscale": "4x",
        "denoise": 0.4,
        "steps": 15
    },
    "ip_adapter": {
        "anchor_usage": "front_view",
        "weight": 0.7,
        "comfyui": "IPAdapterPlus"
    },
    "face_detail": {
        "insightface": "buffalo_l",
        "threshold": 0.62,
        "action_on_low": "retry_next_seed"
    },
    "skin_texture": {
        "pores": "enabled",
        "subsurface": "enabled",
        "catchlights": "enabled",
        "micro_contrast": "enabled"
    },
    "seed_policy": {
        "base_seed": 20261121,
        "jitter": 7,
        "mode": "deterministic"
    }
}
```

### Meera Sharma Recipe Example

```python
{
    "persona": "meera-sharma",
    "checkpoint": "SDXL-Base-1.0",
    "adapter": "IP-Adapter-Plus",
    "anchor_image": "assets/personas/meera-sharma/reference/front.png",
    "sampler": "DPM++ 2M Karras",
    "steps": 30,
    "cfg_scale": 5.0,
    "hires_fix": {
        "enabled": True,
        "upscale": "4x",
        "denoise": 0.4,
        "steps": 15
    },
    "ip_adapter": {
        "anchor_usage": "front_view",
        "weight": 0.7,
        "comfyui": "IPAdapterPlus"
    },
    "face_detail": {
        "insightface": "buffalo_l",
        "threshold": 0.62,
        "action_on_low": "retry_next_seed"
    },
    "skin_texture": {
        "pores": "enabled",
        "subsurface": "enabled",
        "catchlights": "enabled",
        "micro_contrast": "enabled"
    },
    "seed_policy": {
        "base_seed": 20261122,
        "jitter": 11,
        "mode": "deterministic"
    }
}
```

### Zoya Khan Recipe Example

```python
{
    "persona": "zoya-khan",
    "checkpoint": "SDXL-Base-1.0",
    "adapter": "IP-Adapter-Plus",
    "anchor_image": "assets/personas/zoya-khan/reference/front.png",
    "sampler": "DPM++ 2M Karras",
    "steps": 30,
    "cfg_scale": 5.0,
    "hires_fix": {
        "enabled": True,
        "upscale": "4x",
        "denoise": 0.4,
        "steps": 15
    },
    "ip_adapter": {
        "anchor_usage": "front_view",
        "weight": 0.7,
        "comfyui": "IPAdapterPlus"
    },
    "face_detail": {
        "insightface": "buffalo_l",
        "threshold": 0.62,
        "action_on_low": "retry_next_seed"
    },
    "skin_texture": {
        "pores": "enabled",
        "subsurface": "enabled",
        "catchlights": "enabled",
        "micro_contrast": "enabled"
    },
    "seed_policy": {
        "base_seed": 20261123,
        "jitter": 13,
        "mode": "deterministic"
    }
}
```

---

## QC Rubric

### Consistency Thresholds

| Score (max cosine vs reference) | Verdict | Action |
|--------------------------------|---------|--------|
| ≥ 0.62 | ACCEPT | Proceed to labelling → draft → approval queue |
| < 0.62 | REJECT | Retry with next seed (bounded), then reject |

### Drift Measurement

- **Per-render:** Store max cosine and per-view scores on ContentItem
- **Rolling drift:** Track mean score of last 20 accepted renders per persona
- **Drift alert:** Drop of > 0.05 versus previous window raises alert

### 12-Shot Regression Matrix

Per persona, `assets/personas/<slug>/matrix/` holds 12 renders crossing:

| Dimension | Values |
|-----------|--------|
| Pose | front, 3/4, profile |
| Lighting | soft window, courtyard shade |
| Outfit | wardrobe A (kit), wardrobe B (kit alt) |
| Location | kitchen/table, courtyard, market/café |

12 = 3 poses × 2 lighting × 2 outfits (location alternates per pose)

Each shot is scored against reference sheet; `assets/personas/<slug>/matrix/scores.json` records `{shot, seed, score, verdict}`

Matrix passes when ≥ 11/12 shots are ≥ 0.62

### Provenance Requirements

Every accepted image must store:
- `seed`
- `full_prompt`
- `model_hash`
- `consistency_score`
- `dedupe_phash`
- labelled payload path

Any accepted image can be traced back to exact model + prompt + seed + reference sheet version

---

## QC Checklist Per Render

### Before Generation
- [ ] Identity lock tokens copied correctly
- [ ] Negative prompt list populated
- [ ] Seed policy configured (base_seed + jitter)
- [ ] Camera defaults set per persona
- [ ] IP-Adapter anchor path verified
- [ ] GUARDRAILS.md compliance confirmed

### After Generation
- [ ] Cosine similarity ≥ 0.62
- [ ] No watermark artifacts
- [ ] Hands have correct anatomy
- [ ] Eyes have catchlights
- [ ] Hair strands continuous
- [ ] Fabric physics natural
- [ ] Background coherent
- [ ] Disclosure line present
- [ ] No real-person likeness

### Rejection Flow
- [ ] Log rejection reason
- [ ] Retry with next seed
- [ ] If still < 0.62, mark rejected
- [ ] Document in audit log

---

## Next Steps

1. **Create render scripts** — `scripts/render_reference.py`, `scripts/render_matrix.py`
2. **Create scene prompt templates** — `content/prompts/scene_<slug>.jinja`
3. **Create HTML visual storyboard** — `docs/visual_storyboard.html`
4. **Run anchor test shots** — ONE per persona via ComfyUI if live
5. **Verify consistency scores** — document in report
6. **Commit and complete** — `git add -A && git commit -m "ST-7: <short>"`

---

**Signed:** @writer · 2026-11-24 · task t_3006c9bb
