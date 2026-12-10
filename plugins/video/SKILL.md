---
title: Teaching or talk video from a paper or a lecture
description: Turn a paper, a set of results or a lecture outline into a narrated MP4 video with subtitles (a teaching video, a journal club or a group-meeting talk)
category: Office
when_to_use: The user asks for a video, a recorded talk, a teaching clip, a narrated walk through a paper, or a video version of a slide deck
avoid: For slides the user will edit in PowerPoint, use make_deck; for a written handout, use make_docx. A video is one file that plays by itself; the narration is read by a computer voice (the Windows voice, or Doubao when the user has chosen it in Settings), so say that it is not a human voice
uses: make_video (the video plugin), biomni_ui.lit, biomni_ui.paper_figures, biomni_ui.report.make_chart
chain: The video can be followed by a deck (make_deck) with the same scenes, or a written summary (build_report)
---
## Steps
1. Settle the outline first, with the user if they did not give one: the question, the 4 to 8 points, and the length (a 10-minute talk is about 8 to 12 scenes). Keep the source of every number in the scene caption.
2. Get the pictures. The paper's own figures come from `paper_figures` (open-access papers only; never draw a substitute figure). New figures come from `make_chart`. Check each picture with `look_at_image` before it goes in.
3. Write each scene as a short heading, 2 to 5 bullets, a caption for the picture, and a **narration** sentence or two that says the same thing in spoken language. The narration is what the voice reads, so write it in full sentences; the bullets stay short.
4. Call `make_video` once with all the scenes:
```python
make_video(
    title="Journal club: transport across the blood-brain barrier",
    scenes=[
        {"heading": "Background", "bullets": ["The barrier blocks most large proteins", "This paper finds proteins that cross it"],
         "narration": "The blood-brain barrier blocks most large proteins from the brain. This paper reports proteins that cross it."},
        {"heading": "Main result", "bullets": ["Transport is saturable", "Disease weakens the pathway"],
         "image": "fig2.png", "caption": "Figure 2 of the paper (open access).",
         "narration": "Transport saturates at high doses, and disease weakens the pathway. Figure two shows both points."},
    ],
    filename="journal_club",
    voice="auto",          # Chinese text uses a Chinese voice, English text an English voice; 'none' makes it silent
)
```
5. Read the reply. It names the MP4 and the subtitle file, the narration engine that was used, the drawing style, and whether the narration was made. If a picture was not found, or the voice is missing, or the online voice was refused, the reply says so: fix that scene and make the video again, or tell the user what is missing.
6. Check the result: the length is about what the narration needs, and the subtitles match the spoken text. A long talk takes a few minutes; do not make it again for small changes unless a scene is wrong.

## Settings the user controls
The user sets these in Settings → Connections → Video. Do not change them yourself, and do not pass them in a call; `make_video` uses the saved values when the call does not give them.
- `voice_engine`: `windows` (the default, offline) or `doubao` (online, Chinese narration only). With `doubao`, the Chinese narration text is sent to Volcengine; English narration still uses the Windows voice. Never switch it on for the user, and never ask the user to paste the key into the chat. The key is entered in the settings, where it is kept encrypted on the computer and never shown again.
- `style`: `classic` (the default) or `lineart` (a hand-drawn paper look, still drawn by code: no people, no formulas).
- If Doubao is chosen but no key is saved, or the service refuses (for example the model is not activated in the Volcengine console), the Windows voice is used and the reply says so.

## Quality bar
- A video must not carry a claim the paper does not make. Every number on screen comes from the paper or the tool output, and the caption says where it comes from.
- Do not put more than 6 bullets or more than about 40 words in one scene; the picture then stays readable at 1080p.
- Say in the reply which voice read the narration (the Windows voice, or Doubao if the user chose it) and that the narration is only a draft to check before it is shown to others.
- The video is not reviewed by a human. Tell the user to watch it once before presenting.
