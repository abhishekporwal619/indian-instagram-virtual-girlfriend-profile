# IndicF5 Hindi voice — FINAL

**Status: frozen.** Owner sign-off on 2026-11-30: *"indicf5-uzc-voice-T1.wav this one is still good"* and earlier
*"only t1 sounds good"*. This file is the decision record; changing any value below needs the owner to listen to a
new A/B first.

## The voice

| Item | Value |
|---|---|
| Engine | IndicF5 (`127.0.0.1:8003`, `scripts/indicf5_server.py`), Devanagari only |
| Reference WAV | `models/indicf5/ref/uzc-hi-ref.wav` — 6.95 s, 22 050 Hz mono, −20 dBFS RMS, DC-removed |
| Reference text | `models/indicf5/ref/uzc-hi-ref.txt` — 126 chars, **no trailing newline**, byte-identical to the clip |
| Approved render | `workspace/voice_samples/indicf5-uzc-voice-T1.wav` — 4.587 s, 24 kHz mono pcm_s16le |
| Config | `nfe_step=48, cfg_strength=2.0, speed=0.92, sway=-1.0` |
| Weights | `C:/HERMES/chatterbox-spike/f5/weights/indicf5-orig.safetensors` |
| Source clip | `chatterbox-spike/f5/samples/user_urls/u-zcAQpe3fk.wav` slice 0.15–7.10 s (`workspace/voice_samples/uzc-youtube-source-7s.wav`) |

Meaning: the voice is **reference-conditioned, not fine-tuned**. The timbre comes entirely from that 7-second clip
plus its exact transcript. The weights, the model and the config are the stock IndicF5 set.

## Measured, same reference, same config

| Render | Duration | F0 median | ASR (whisper-large-v3-turbo) |
|---|---|---|---|
| T1 (approved) | 4.59 s | 252 Hz | word-exact |
| Live API (`/api/voice/preview`, text-derived seed) | 4.19 s | 244 Hz | word-exact, same words |
| Source clip | 6.95 s | 236 Hz | word-exact |

Takes land in the 4.2–4.6 s / 240–252 Hz band. The residual difference between two renders of the same line is
**seed**, not settings: IndicF5 draws its initial noise per take, so the pacing and the exact prosody move a little
even when every knob is identical. Nothing in the pipeline is drifting.

## Rules that follow from this

1. **Do not re-tune.** `nfe_step`, `cfg_strength`, `speed`, `sway` were constant through every experiment that
   produced an accepted take. If a line sounds wrong, re-roll the seed — do not reach for the knobs.
2. **Do not swap the reference** to chase a single line. The reference is the only timbre lever and every other
   candidate was rejected by ear.
3. **`ref_text` must stay byte-identical** to what the clip says. A mismatched transcript is what produces babble,
   not the weights. There is no trailing newline; `len(uzc-hi-ref.txt) == 126`.
4. **Judge takes by measurement, then by ear.** ASR for intelligibility (word-exact), `librosa.pyin` for register
   (240–252 Hz), and the owner for timbre. MFCC cosine is not a speaker metric (0.158 on a render that transcribes
   word-exact).
5. **Test through Python, never through this shell's `curl -d`.** git-bash corrupts Devanagari in inline JSON at the
   same character count, which sounds exactly like a broken model (1.83 s of babble vs 4.19 s real). Post with
   `urllib` + `json.dumps`, or `curl --data-binary @file`.
6. **A collapsed take is never cached.** `voice.py` rejects a take whose duration is implausible for the text and
   re-rolls the seed, because the seed is text-derived and would otherwise poison that line forever
   (`test_indicf5_rejects_a_collapsed_take_and_rerolls_the_seed`).

## Rollback

`STUDIO_INDICF5_REF` / `STUDIO_INDICF5_REF_TEXT` override the pair without a code change. The old synthetic
Ananya reference (`models/chatterbox/ref/ananya-hi-ref-v2.wav`, F0 ≈ 218 Hz, shared with Chatterbox) stays on disk
for that purpose only.

## Publishing note

The reference is a real person's voice from a public reel. Rendering it locally for audition is fine; **publishing**
it through the Studio is impersonation and stays out of the publish path without the speaker's permission.