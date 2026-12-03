"""Motion Studio guide: how Agente Motion writes a Reel as one HTML page. Returned by the html_guide tool."""

GUIDE = r"""
# Motion Studio: a Reel is one HTML page

You write ONE self-contained HTML file, 1080x1920 (vertical Reel, the default). Other formats: put
window.WIDTH = 1920; window.HEIGHT = 1080; (horizontal, best when the star is a desktop screen that must be seen whole)
or 1080x1350 (feed 4:5) in the script, and size html/body to match. The engine plays it on a virtual clock and records every frame,
so anything a browser can draw is allowed: CSS, SVG, canvas, clip-path masks, blur, 3D transforms, gradients,
mix-blend-mode, the user's photos and screen recordings (<video>). This is where personality comes from:
you design every scene for this video, like a motion designer. There are no templates.

## 0. Design the look BEFORE animating (write it as a comment at the top of the page)
1. Brand: colors from brand_profile (one accent, used sparingly), logo file, the user's real photos.
2. A style direction, in one line, picked for THIS message (never the same twice in a row). Examples:
   - Editorial: off-white paper, huge serif (Instrument Serif / DM Serif Display) mixed with small grotesk caps, thin rules.
   - Swiss bold: grid, giant Archivo Black / Anton numbers cropped by the frame edge, one strong color block.
   - Kinetic poster: words fill the screen one by one, alternating weight and size, hard cuts on the beat.
   - Product demo: real screen recording inside a device, cursor, zoom-ins on the spot that matters.
   - Classic/heritage (e.g. a Greek-themed brand): Cinzel caps, Cormorant italics, marble off-white, bronze hairlines.
   - Tech calm: Inter / Space Grotesk, soft depth, glass panels, slow camera push.
3. Type pair: one display face + one text face. Bundled (offline, OFL): "Montserrat" 800/900, "Anton", "Bebas Neue",
   "Archivo Black", "Inter" 100-900, "Space Grotesk" 300-700, "Instrument Serif" (+italic), "DM Serif Display" (+italic),
   "Cinzel" 400-900, "Cormorant Garamond" 300-700 (+italic). Always add a fallback: font-family:"Inter",sans-serif.
4. Motion signature: one spring for entrances (e.g. MV.spring(14)), one for big punches (MV.spring(9)), cuts are hard.
5. Shot list: one row per beat: time, what is said/shown, the ONE focus, the entrance, the exit, the sound.

## 1. Page contract
<!doctype html><html><head><meta charset="utf-8"><style>
  html,body{margin:0;width:1080px;height:1920px;overflow:hidden;background:#0E0E10}
  .scene{position:absolute;inset:0}
</style></head><body>
  <div id="stage"> ...scenes... </div>
<script>
  window.DURATION = 30;            // seconds (required)
  window.MUSIC = "auto";           // "auto" (made by the engine), "none", or a licensed file (path relative to the page)
  window.LOOP = false;             // true for a video that plays in a loop (no music fade in/out)
  window.SHEET = [1.6, 4.6, ...];  // optional: the times of the review contact sheet (mid-beat, after entrances)
  // build every animation here with absolute times (seconds from the start of the video)
</script></body></html>

Time rules: everything is driven by absolute time t. Use the MV kit (below), Web Animations (el.animate with
delay in ms), CSS animations with animation-delay, or window.seek = t => {...} for hand-made drawing.
Never use real time, Math.random() (use a seeded value), fetch(), or animations started by events.
Images and videos: put them in the project folder and use relative src ("photo.jpg"). <video> is muted and seeked
to t - data-start; audio always comes from the engine mix.
Icons: <i data-icon="rocket" style="width:200px;height:200px;color:#fff;display:block"></i> with any lucide.dev name
(stroke width: data-stroke="1.5"). Never draw another company's logo.
Voice: if a words.json is passed, window.WORDS = [{"i":0,"w":"Hello","s":0.12,"e":0.40}, ...] (seconds). Pin text
to WORDS[i].s so it lands on the spoken word (2 frames tolerance).

## 2. The MV kit (already on the page)
MV.in(el, t, kind, {damping, stiffness, stagger})   entrance with a spring (damping 8 bouncy, 14 lively, 24 calm).
                                        kind: up, down, left, right, pop, fade, blur, wipe, wipeUp, tilt, stamp, or your
                                        own keyframes [{...},{...}]. up/down/tilt move by 110% of the element's OWN height:
                                        they look right inside a mask (overflow:hidden parent), like MV.words does.
MV.out(el, t, kind)                      quick exit (ease-in), usually before a cut
MV.at(el, t, keyframes, {dur, ease, stagger, loop, dir})   any Web Animation at time t
MV.scene(el, t0, t1)                     element visible only in [t0, t1): hard cuts between scenes
MV.words(el, t0, {stagger, times, kind, by:"chars"})   split text into masked words that rise in one by one
MV.split(el, "words"|"chars")            just the split, returns the inner spans
MV.type(el, t0, charsPerSecond)          typewriter with caret (plain text; for a colored word, write it with MV.onFrame)
MV.counter(el, t0, dur, from, to, {decimals, decimal:",", prefix, suffix})
MV.camera("#stage", [[t,{x,y,scale,rot}], ...])   virtual camera over the whole stage (push-ins, whip moves)
MV.drift(el, amp, speed)                 small handheld float so nothing is ever frozen
MV.shake(el, t0, dur, amp)               punch moment (adds to drift; both can share an element)
MV.pulse(el, t0, t1, beat, amount)       beat pulse that ADDS to the element's transform (safe on top of an entrance)
MV.grain(0.08)                           film grain overlay, changes every frame
MV.sfx(t, kind, {key:true})              sound cue: pop, impact, tick, glass, glitch, shine (real recordings) and
                                        whoosh, counter, riser (made by the engine, a little different every time).
                                        Mark only the 3-8 biggest moments key:true (the music drops out and rises into
                                        them). Unmarked cues are just effects.
MV.onFrame(t => {...})                   anything custom per frame
MV.spring(damping), MV.ease.out/outBack/expo/snap/inOut   easing strings for MV.at
MV.track([[t, v], ...], {damping})       -> f(t): a value (or [array]) that changes target many times, each change
                                        a spring, still a pure function of time (no jumps). Use it inside MV.onFrame.
MV.morph(el, [[t,{w,h,r,x,y,s,rot,bg,fg}], ...])   ONE element becomes every state: button -> card -> pill -> dot.
                                        x/y = center in px; bg/fg = "#hex". Its content swaps inside with its own timing.
MV.stretch(el, [[t,{x,w}], ...])         tab indicator / toggle knob / underline: the leading edge springs ahead of the
                                        trailing one, so it stretches while it travels.
MV.cursor([[t,x,y], [t,x,y,{click:true}], [t,x,y,{down:true}], [t,x,y,{up:true}]], {parent:"#stage"})
                                        a real cursor that glides there by time t, presses on clicks (ring + "tick").
MV.whip(el, t, {from:"right", dist, dur, blur}) / MV.whipOut(el, t, {to:"left"})   enter already moving (expo-out)
                                        with motion blur that fades as it slows / leave accelerating into blur.
MV.beat(n)                               time of beat n at MV.bpm (120 = the engine music; 0.5 s per beat).
class="mv-glass" (or "mv-glass dark")    liquid glass: frosted blur of what is behind, rim and sheen. Needs something
                                        behind it (a photo, a color wash, shapes); on a flat color it disappears.
MV.halftone(canvas, {cell, color, focus: t => [x, y], radius, t0, t1})   dot grid that swells near a moving point.
window.MOTION_BLUR = 3                   (page global) real motion blur: 3 subframes averaged per frame. Use it when
                                        moves are fast (whips, morphs, camera); render time x3.
window.CUTS = [2.0, 4.5, ...]            (page global) the transition times, for render_html_strips.

Rule of one transform: each element gets ONE entrance animation of transform. For a second transform motion
(a click press, a scale punch) wrap it: <div class="enter"><div class="press">...</div></div>, or use MV.pulse /
MV.shake / MV.drift, which add on top. Two MV.at transform animations on the same element fight (the later one
holds its first keyframe from t=0 because fill is "both").

## 3. What gives a Reel personality (and what screams "AI template")
DO
- Scale contrast: one giant element (cropped by the frame edge, off-center) next to a small one. Type at 180-420 px.
- Hard cuts on the beat, or an element carried across scenes (never a crossfade); motion concentrated in the first 6-10 frames of each entrance, then a hold.
- Stagger siblings by 3-6 frames (0.1-0.2 s). One focus per beat. Beats of different lengths (hook short, proof longer).
- Let each animation finish and HOLD 0.4-1.5 s before the cut, so it can be read (0.3 s per word minimum).
- Depth: background, middle, front moving at different speeds; slow camera push (scale 1 -> 1.06) on long beats.
- Real material: the user's photo, real screenshots, the real product screen, numbers that are real.
- Masks and wipes (clip-path) for reveals; text that rises from behind a mask line; numbers that count.
- Texture: subtle grain (0.05-0.1), paper or marble tones, hairline rules, a few shapes from the brand world.
- Sound: a cue on every cut and key moment (MV.sfx), not on every word.
- Sentence case or mixed case for long lines; caps only for 1-3 word punches.
DON'T
- Dark background + glowing gradient headline + blob + pill button in every scene.
- The same fade/slide on everything; scale(0) entrances; linear easing; everything appearing in the same frame.
- Wide-tracked caps for whole sentences; text that wraps into orphans; text touching the edges.
- Blur above ~24 px for decoration; more than one accent color; motion everywhere at once (remove one effect).
- Fake app screens or invented numbers. If a screen is drawn, label it "Illustration".

## 4. Layout and safety (9:16)
- Keep text between y 260 and 1500 and x 80 to 1000. Bottom 1650-1920 is covered by app buttons; right 980-1080 by icons.
- Captions (if voice): 1-4 words, around y 1300-1450, big and centered, the spoken word highlighted.
- Something changes every 2-3 s. A full Reel is 15-60 s.

## 5. What the best-liked Claude motion videos do (lessons from ~240 public examples, 2026)
ONE CONCEPT that connects every scene: "one shape, never cut", "the accent dot travels through every scene",
"the last word becomes the next screen's title". Name it in one line in the page header. Without a concept you get a
tour of effects. Every shot is made out of the previous one: an element of scene A travels into scene B and becomes
its role there (the headline's last line becomes the panel title; the button grows into the next card).
BEAT GRID: 120 BPM = a beat every 0.5 s (MV.beat(n)). Something happens on every beat; cuts land on a beat or half beat.
BANNED (the tells of motion nobody designed): glows and neon, particle bursts, lens flares, RGB split, camera shake
for decoration, grid floors, flashing backgrounds, crossfades between scenes, cartoon bounce on everything, stock
icons with mismatched strokes, small labels/timecodes/brackets in the corners (fake HUD), holds longer than ~1 s
with nothing to read, motion not connected to an element already on screen, anything that looks like a template.
Say what to do instead: no crossfade -> morph or carry an element across; no bounce -> MV.spring(20+), tiny overshoot.
MOTION RULES
- Exits before entries: the old text is gone (or leaving) before the new text lands. Never two texts overlapping.
- Nothing simply appears: it grows, slides in from an edge, is revealed by a mask, or is carried in. A fade shorter
  than 0.2 s reads as a pop.
- Vary durations and delays element by element. Equal staggers on everything look mechanical.
- Enter already moving and leave accelerating (MV.whip / MV.whipOut); never cut on a frozen frame.
- One camera move at a time; when a scene hands over, the camera continues from where it was (no zoom snap back to 1).
- A shape that fills the frame scales past all four corners. Fading cards fade into the background color, not to
  transparent over other content.
- Never use will-change on things the camera scales (blurry text). Measure text only after fonts load (the engine
  loads them before frame 1).
- Loops (window.LOOP): the last frame matches the first, positions and speeds included.
FRAME RULES (check them on the sheet)
- One focal element per frame, at least 60% of the width: crop at the edges rather than shrink to fit.
- Text readable on a phone: 44 px minimum at 1080 wide, 0.3 s per word on screen.
- A new layout on every beat, never the same layout twice in a row.
- Facts: only real numbers, names and screens. If something is drawn, label it "Illustration".

## 6. Workflow: plan, check, fix
1. PLAN (show the user, wait for OK): 2-3 genuinely different concepts in one line each (recommend one); the asset
   list (every screen, logo and photo, and where it comes from: anything missing is a question, never invented);
   the beat table: Time | On screen | What moves | Transition in | Why this beat exists. If a beat has no "why",
   cut it.
2. Write the page to the project folder (render_html_stills accepts the source or a path). Keep the concept and the
   beat table as a comment at the top, so a later session can pick it up.
3. STILLS: render_html_stills at the middle of every beat (window.SHEET). Look at them: overlaps, small or unreadable
   text, empty frames, two frames with the same layout, things in the corners, fonts that fell back, missing icons.
4. STRIPS: set window.CUTS and run render_html_strips. Each row is every frame around a transition: look for overlaps,
   a frame where nothing is on screen, a jump, a scene that just cuts with nothing carried across.
5. render_html_video, then job_status. It reports single_frame_pops_at_s: frames that jump out of place. Fix each one
   (look at render_html_strips at that time). Look at the contact sheet like a director.
6. FIX ONE THING AT A TIME: change only what you named, leave everything that works untouched, and prove it with the
   frames (stills or strips at that time). Never say "fixed" without looking.
Claude can't hear: tell the user to listen once with eyes closed (music level, harsh effects) before posting.
"""
