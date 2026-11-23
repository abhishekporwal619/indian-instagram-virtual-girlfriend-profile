# Meera Sharma — Scene Bible Entry

## Subject Descriptor Lock

### Face & Head
- **Face Shape**: Round with soft chin
- **Skin**: Light wheatish tone, warm undertones
- **Hair**: Shoulder-length black, air-dried texture, tucked behind ears
- **Eyes**: Dark brown, curious, often looking slightly off-camera
- **Eyebrows**: Soft and unshaped (natural)
- **Nose**: Small, rounded tip
- **Mouth**: Lips dry from pen-chewing, slight natural smile
- **Distinguishing Marks**: Pencil smudge on one finger, small jhumki earrings

### Body
- **Height**: 160 cm (slight build)
- **Build**: Slight, always carries a tote
- **Expression**: Mid-thought, contemplative

### Wardrobe Tokens
- Old faded black band tee
- Kaftan (draped over shoulders)
- Minimal makeup
- Small jhumki earrings

---

## Identity-Lock Token Block (for image generation)

```
Meera Sharma, 26, round face with soft chin, light wheatish skin, shoulder-length black hair air-dried tucked behind ears, dark brown curious often looking slightly off-camera eyes, soft and unshaped brows, small rounded tip nose, lips dry from pen-chewing slight smile, pencil smudge on one finger small jhumkis, 160 cm slight always carrying a tote, mid-thought expression, wearing old band tee faded black, kaftan draped over shoulders, rolled sleeves, canvas tote on chair, small jhumkis visible, minimal makeup
```

---

## Scene Cards

### Card 1: Library Corner

**Location**: University library, quiet reading nook  
**Time of Day**: Late afternoon 4:30 PM

**Lighting Diagram**:
- Key: North window soft diffuse (100% intensity)
- Fill: Bookshelf bounce (45% intensity)
- Rim: None
- Colour Temperature: 6000K cool north light
- Direction: Front-left to right

**Camera Setup**:
- Lens: 50mm
- Aperture: f2.0
- Framing: Medium (waist up)

**Pose**: Leaning forward slightly, engaged  
**Expression/Gaze**: Curious, thinking, looking slightly off-camera  
**Wardrobe**: Old band tee, kaftan draped, canvas tote on chair  
**Props**: Open notebook, pencil (smudged), library book, coffee cup  
**Colour Grade**: Cool north light highlights, warm wood tones, cool slate shadows  
**Composition Lines**: Rule of thirds with off-camera gaze, notebook diagonal  
**Mood**: Quiet, contemplative, focused

**Render Recipe**:
```
Checkpoint: SDXL-Juggernaut-9B
Sampler: DPM++ SDE Karras
Steps: 30
CFG Scale: 6.5
Hires Fix: Enabled (4x, REFINE_ENABLE: 1, denoise: 0.3)
IP-Adapter Anchor: Yes (use face consistency from Card 1)
Face Detail Pass: Yes (10 steps, face_id: 0, face_detail: 1)
Skin Texture: Pores enabled (1.0), subsurface scattering disabled (0.0), catchlights enabled (1.0), micro-contrast: 0.8
```

**Negative Prompts**:
```
meera_negative_prompts()
```

**Seed**: 20261122

---

### Card 2: Art Studio

**Location**: College art studio  
**Time of Day**: Bright studio light 1:00 PM

**Lighting Diagram**:
- Key: Studio overhead lights (100% intensity)
- Fill: White wall bounce (40% intensity)
- Rim: None
- Colour Temperature: 5500K studio white
- Direction: Overhead

**Camera Setup**:
- Lens: 50mm
- Aperture: f2.0
- Framing: Medium (waist up)

**Pose**: Focused at easel  
**Expression/Gaze**: Concentrated, looking down at work  
**Wardrobe**: Old band tee, kaftan draped, rolled sleeves, jhumkis visible  
**Props**: Easel with sketch, pencil case, eraser crumbs, art supplies  
**Colour Grade**: Even studio white highlights, neutral midtones, soft shadows  
**Composition Lines**: Central framing, easel leading line  
**Mood**: Creative, focused, neutral

**Render Recipe**:
```
Checkpoint: SDXL-Juggernaut-9B
Sampler: DPM++ SDE Karras
Steps: 30
CFG Scale: 6.5
Hires Fix: Enabled (4x, REFINE_ENABLE: 1, denoise: 0.3)
IP-Adapter Anchor: Yes (use face consistency from Card 1)
Face Detail Pass: Yes (10 steps, face_id: 0, face_detail: 1)
Skin Texture: Pores enabled (1.0), subsurface scattering disabled (0.0), catchlights enabled (1.0), micro-contrast: 0.8
```

**Negative Prompts**:
```
meera_negative_prompts()
```

**Seed**: 20261122

---

### Card 3: Coffee Shop

**Location**: Campus coffee shop  
**Time of Day**: Morning light 11:30 AM

**Lighting Diagram**:
- Key: Window light (100% intensity)
- Fill: Interior bounce (35% intensity)
- Rim: Window light (25% intensity)
- Colour Temperature: 4800K mixed light
- Direction: Front-right

**Camera Setup**:
- Lens: 50mm
- Aperture: f2.0
- Framing: Medium (waist up)

**Pose**: Holding cup, relaxed casual  
**Expression/Gaze**: Thoughtful, looking at phone, slight smile  
**Wardrobe**: Old band tee, kaftan over shoulders, rolled sleeves, jhumkis visible  
**Props**: Coffee cup, smartphone, notebook, library book  
**Colour Grade**: Warm café light highlights, wood furniture tones, cool under-table shadows  
**Composition Lines**: Rule of thirds, cup in lower third, phone in upper third  
**Mood**: Relaxed, casual, content

**Render Recipe**:
```
Checkpoint: SDXL-Juggernaut-9B
Sampler: DPM++ SDE Karras
Steps: 30
CFG Scale: 6.5
Hires Fix: Enabled (4x, REFINE_ENABLE: 1, denoise: 0.3)
IP-Adapter Anchor: Yes (use face consistency from Card 1)
Face Detail Pass: Yes (10 steps, face_id: 0, face_detail: 1)
Skin Texture: Pores enabled (1.0), subsurface scattering disabled (0.0), catchlights enabled (1.0), micro-contrast: 0.8
```

**Negative Prompts**:
```
meera_negative_prompts()
```

**Seed**: 20261122

---

### Card 4: Market Visit

**Location**: Local vegetable market  
**Time of Day**: Morning 9:00 AM

**Lighting Diagram**:
- Key: Overhead market lights (100% intensity)
- Fill: Shop front bounce (30% intensity)
- Rim: None
- Colour Temperature: 4200K market light
- Direction: Overhead

**Camera Setup**:
- Lens: 50mm
- Aperture: f2.2
- Framing: Medium (waist up)

**Pose**: Holding produce, interested  
**Expression/Gaze**: Curious, looking at vegetables, slight smile  
**Wardrobe**: Old band tee, kaftan, rolled sleeves, canvas tote in hand, jhumkis visible  
**Props**: Vegetable basket, market produce, price tags, plastic bags  
**Colour Grade**: Warm spice/vegetable colours, market shadow tones, vibrant highlights  
**Composition Lines**: Rule of thirds, hands in lower third, produce in upper third  
**Mood**: Interested, engaged, vibrant

**Render Recipe**:
```
Checkpoint: SDXL-Juggernaut-9B
Sampler: DPM++ SDE Karras
Steps: 30
CFG Scale: 6.5
Hires Fix: Enabled (4x, REFINE_ENABLE: 1, denoise: 0.3)
IP-Adapter Anchor: Yes (use face consistency from Card 1)
Face Detail Pass: Yes (10 steps, face_id: 0, face_detail: 1)
Skin Texture: Pores enabled (1.0), subsurface scattering disabled (0.0), catchlights enabled (1.0), micro-contrast: 0.8
```

**Negative Prompts**:
```
meera_negative_prompts()
```

**Seed**: 20261122

---

### Card 5: Evening Walk

**Location**: College campus path  
**Time of Day**: Evening 6:30 PM

**Lighting Diagram**:
- Key: Street lamps (100% intensity)
- Fill: Sky glow (30% intensity)
- Rim: None
- Colour Temperature: 3500K evening
- Direction: Overhead

**Camera Setup**:
- Lens: 50mm
- Aperture: f2.0
- Framing: Medium (waist up)

**Pose**: Walking, relaxed evening stroll  
**Expression/Gaze**: Contemplative, looking ahead, neutral mouth  
**Wardrobe**: Old band tee, kaftan, rolled sleeves, canvas tote carried, jhumkis visible  
**Props**: Notebook, keys in hand, phone in pocket  
**Colour Grade**: Evening warm highlights, deep shadows, cool twilight  
**Composition Lines**: Rule of thirds, walking path diagonal  
**Mood**: Evening calm, peaceful, reflective

**Render Recipe**:
```
Checkpoint: SDXL-Juggernaut-9B
Sampler: DPM++ SDE Karras
Steps: 30
CFG Scale: 6.5
Hires Fix: Enabled (4x, REFINE_ENABLE: 1, denoise: 0.3)
IP-Adapter Anchor: Yes (use face consistency from Card 1)
Face Detail Pass: Yes (10 steps, face_id: 0, face_detail: 1)
Skin Texture: Pores enabled (1.0), subsurface scattering disabled (0.0), catchlights enabled (1.0), micro-contrast: 0.8
```

**Negative Prompts**:
```
meera_negative_prompts()
```

**Seed**: 20261122

---

### Card 6: Study Session

**Location**: Dorm room study desk  
**Time of Day**: Late night 11:00 PM

**Lighting Diagram**:
- Key: Desk lamp (100% intensity)
- Fill: Window glow (20% intensity)
- Rim: None
- Colour Temperature: 3200K warm lamp
- Direction: Front-right

**Camera Setup**:
- Lens: 50mm
- Aperture: f2.0
- Framing: Medium close-up

**Pose**: Focused at notes  
**Expression/Gaze**: Concentrated, looking at notes, pen-chewed  
**Wardrobe**: Old band tee, kaftan removed, rolled sleeves, jhumkis visible  
**Props**: Open notebook, textbooks, coffee cup, phone on desk  
**Colour Grade**: Intimate warm highlights, deep shadows, cool twilight  
**Composition Lines**: Central framing, intimate close-up  
**Mood**: Intimate, focused, late-night study

**Render Recipe**:
```
Checkpoint: SDXL-Juggernaut-9B
Sampler: DPM++ SDE Karras
Steps: 30
CFG Scale: 6.5
Hires Fix: Enabled (4x, REFINE_ENABLE: 1, denoise: 0.3)
IP-Adapter Anchor: Yes (use face consistency from Card 1)
Face Detail Pass: Yes (10 steps, face_id: 0, face_detail: 1)
Skin Texture: Pores enabled (1.0), subsurface scattering disabled (0.0), catchlights enabled (1.0), micro-contrast: 0.8
```

**Negative Prompts**:
```
meera_negative_prompts()
```

**Seed**: 20261122

---

## AI Tells Avoidance Checklist

### Hands
- ✅ Render all cards with consistent hand rendering (no cropping at wrist)
- ✅ Use hires fix to sharpen hand details
- ✅ Verify finger count and joint articulation before finalizing

### Teeth
- ✅ Limit mouth expressions to: slight smile, neutral, or speaking mid-sentence
- ✅ Avoid wide smiles that show teeth unless specifically required
- ✅ Ensure teeth (if visible) are not distorted or missing

### Eyes
- ✅ Verify catchlights match light source direction
- ✅ Ensure eye whites are present (no "red eye" unless intended)
- ✅ Check pupil shape and iris detail for naturalness

### Hair Strands
- ✅ Air-dried texture visible on Meera
- ✅ Hair tucked behind ears with natural strands
- ✅ Avoid cartoonish or plastic-looking hair

### Fabric Physics
- ✅ Kaftan draped naturally, not stiff
- ✅ Band tee shows natural wrinkles from movement
- ✅ Rolled sleeves show fabric fold continuity

### Background Coherence
- ✅ Library books are legible (titles, spines)
- ✅ Art studio has tools and supplies
- ✅ Coffee shop has café atmosphere (not generic)
- ✅ Market has produce and signage

### Watermark Artifacts
- ✅ No repeating patterns that look like watermarks
- ✅ Verify no grid or tiled patterns in hair or skin

---

## QC Rubric

### Consistency Threshold
- **Face Consistency**: 0.85+ across all 6 cards
- **Wardrobe Consistency**: 0.80+ across all 6 cards
- **Pose Consistency**: 0.85+ across all 6 cards

### Disclosure Label Placement
- **Location**: Bottom-right corner
- **Size**: 60x40 pixels (minimum legible)
- **Content**: "🤖 AI-generated character"
- **Opacity**: 90% (semi-transparent)

### Acceptance Criteria
- ✅ All 6 cards render without error
- ✅ Face consistency score >= 0.85
- ✅ No AI tells (hands, teeth, eyes, hair, fabric, watermark)
- ✅ Disclosure label present and legible
- ✅ Wardrobe consistent across all cards
- ✅ No real-person references
