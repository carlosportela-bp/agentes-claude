"""The timeline format Claude writes. Returned by the timeline_guide tool."""

GUIDE = r"""
# Motion Viral quick-mode timeline (JSON)

Canvas 1080x1920, 30 fps. All x/y are the CENTER of the element, in pixels.
Times are seconds, or pinned to a spoken word from words.json:
  {"word": 12}            start of word 12        (best: perfect sync, 0 frames off)
  {"word_end": 15}        end of word 15
  {"word": 12, "offset": -0.05}

## Top level
{
  "brand": {"accent": "<from brand_profile>", "background": "<from brand_profile>", "text": "#FFFFFF",
            "dark": "#161616", "logo": "<logo_path from brand_profile>", "watermark": true},
  // ALWAYS take colors and logo from the user's brand_profile. Never reuse colors from these examples.
  // No profile yet: run Agente Gancho's onboarding first. Engine fallback (no brand at all): accent #FFD84D, background #0E0E10.
  "voice": "voice_final.wav",            // from prepare_voice or make_voice (optional)
  "words": "words.json",                 // from transcribe (captions + sync)
  "captions": {"enabled": true, "y": 1440, "max_words": 3, "uppercase": true},
  "music": "auto" | "none" | "C:/licensed/track.mp3",
  "sfx": "auto" | "none",
  "duration": 31.5,                      // optional; default = end of voice + 0.6 s
  "scenes": [ ... ]
}

## Scene  (a new scene = a new focus; start a new one every 3 s or less)
{"start": {"word": 0}, "end": {"word": 7},
 "bg": {"type": "brand"}
     | {"type": "image", "src": "photo.jpg", "blur": 24, "dim": 0.45, "zoom": [1.0, 1.06], "crop": [x0,y0,x1,y1]}
     | {"type": "color", "color": "#000000"},
 "sfx": "none",            // optional: silence this scene's automatic effect
 "punch": true,            // small camera punch-in at the cut (default true)
 "layers": [ ... ]}

## Layers (draw order = list order). Common fields:
  "at": when it enters (default scene start)   "until": when it leaves (default scene end)
  "enter": "pop" | "up" | "down" | "left" | "right" | "fade" | "zoom" | "type"(text only)
  "key": true      -> the ONE exaggerated moment of the scene (enters 18% bigger, flash, shake, impact sound)
  "sfx": "pop" | "whoosh" | "impact" | "tick" | "counter" | "shine" | "glass" | "none"   (override)
  "x", "y": center (default 540, 960)

  image : {"type":"image","src":"face.jpg","w":760,"h":760,"shape":"rounded"|"circle"|"none",
           "border":true,"crop":[x0,y0,x1,y1],"zoom":[1.0,1.05],"y":700}
  text  : {"type":"text","text":"3 HOOKS THAT WORK","size":104,"color":"text"|"accent"|"#hex",
           "weight":"Black"|"ExtraBold"|"Anton"|"Bebas","y":1100,"max_w":980}         ("\n" for 2 lines)
           Anton / Bebas: tall condensed display fonts for 1 to 3 word punchlines (go ~1.3x bigger); Black for the rest.
  tag   : {"type":"tag","text":"STOP THE SCROLL","size":92,"rot":-2,"y":420}   (accent block; text color picked for contrast)
  counter:{"type":"counter","from":0,"to":120,"suffix":"K","prefix":"","dur":1.2,"size":190,"y":1150,
           "decimals":0,"sep":","}
  label : {"type":"label","text":"Source: @account on Instagram","y":1340}   (small, for credits)
  card  : {"type":"card","title":"<Name>","subtitle":"<what they do>","y":1000,"w":880}

  icon  : {"type":"icon","name":"check|x|arrow|arrow_down|star|pin|bolt|cap|percent|play|heart|search|clock|money|real",
           or ANY of ~2,100 Lucide icon names (lucide.dev): rocket, camera, mic, phone, mail, calendar, gift, trophy,
           target, brain, sparkles, flame, users, shopping-cart, wallet, chart-line, trending-up, lightbulb, lock, ...
           Pick the icon that shows the spoken idea literally. Unknown names draw a dot, so check render_stills.
           "size":200,"color":"accent","bg":"#hex (optional circle)","x":540,"y":700}
  badge : {"type":"badge","text":"-50%","size":300,"x":820,"y":520}            (round seal that wobbles; great for offers)
  words : {"type":"words","from":{"word":5},"to":{"word":12},"y":900,"size":132}
           kinetic type: each spoken word lands big on screen when it is said (bottom captions hide meanwhile)
  screen: {"type":"screen","src":"<page_path from capture_page>","w":640,"y":900,"frame":"phone"|"browser"|"none",
           "scroll":[{"at":{"word":3},"y":0},{"at":{"word":9},"y":2400}],          // page pixels, eased between keys
           "marks":[{"at":{"word":7},"until":{"word":11},"type":"circle|box|underline|highlight","rect":[x,y,w,h]}],
           "taps":[{"at":{"word":10},"x":540,"y":1620}]}                              // finger travels on an arc and taps
           A REAL page scrolling inside a phone, with draw-on marks and taps. Coordinates are page pixels (capture_page ruler).

## Style (top level): "style": "studio" (default, the approved house look)
  Scene background modes: "bg": "dark" | "light" | "accent" (alternate them between neighbors; text and tag colors adapt).
  Every cut: diagonal slash + punch-in. Captions: the spoken word sits in a pill. "chip": "STEP 1" on a scene shows a step chip.
  "key": true on a layer -> punch, shake, flash, sparkles + impact/shine sounds. "confetti": {"word": i} on a scene.
  Every entrance and action gets its own sound effect automatically. Brand also takes "light" and "ink" (dark text) colors.

## Action layers (studio)
  cursor : {"type":"cursor","path":[{"at":{"word":3},"x":860,"y":1100},{"at":{"word":4},"x":600,"y":720}],
            "clicks":[{"at":{"word":4},"double":true}]}
  window : {"type":"window","w":860,"h":560,"y":600,"zone":true,"drop_at":{"word":12},"src":"optional screenshot inside"}
  drag   : {"type":"drag","src":"file.png","w":190,"from":[205,1010],"to":[540,665],"at":{"word":9},"drop":{"word":12}}
  ring   : {"type":"ring","radius":200,"y":520,"at":{"word":5},"full_at":{"word":13},"icon":"bolt","checks":[{"word":8},{"word":10},{"word":13}]}
  clock  : {"type":"clock","size":380,"y":560}
  bubble : {"type":"bubble","text":"NAME","side":"left"|"right","y":590,"swatches":true}
  cards  : {"type":"cards","items":["Hook 1","Hook 2","Hook 3"],"ys":[380,550,720],"script_at":{"word":20},"pick":{"index":1,"at":{"word":22}}}
  header : {"type":"header","text":"Agente Gancho","icon":"star","y":330}
  or     : {"type":"or","y":1185}
  wave   : {"type":"wave","w":820,"y":760}             (bars follow the voice)
  any icon/tag/text: "rings": true draws pulsing rings behind it.

## Older look: "style": "live" + "energy": "high" (moving blobs, beat pulse, glitch/whip cuts). Use only if asked.

## Layout zones (vertical video)
  0-260     top: watermark + app UI. Keep text below 260.
  300-1300  main stage: images, tags, counters.
  1400-1560 captions (word by word). Do not put other text here.
  1650-1920 bottom: Instagram/TikTok buttons cover it. Nothing important here.

## Motion rules the engine already applies (you choose WHAT and WHEN)
- Every enter eases in from rest and settles (no linear, no hard stop). Small things 0.17 s, cards/images 0.32 s, full screen 0.5 s.
- Layers that share the same un-pinned "at" are staggered 45 ms (children after parent).
- Mid-scene exits ("until") get a small anticipation, then ease out.

## Your job when writing the timeline
1. Pin every text/tag/counter to the spoken word it shows: "at": {"word": i}. Remove it when the phrase ends.
2. Highlight text = 1 to 4 words. It must be said in the voice (or be in the approved script). Give it at least 0.3 s per word.
3. Change focus at least every 3 s: new scene, new image, new tag or counter.
4. Real images only (photos/screenshots the user gave you). Credit third-party posts with a label.
5. Before the full render, call render_stills and look at the frames. Fix overlaps, then render_video.

## Example (two scenes)
{"brand":{"accent":"#E4572E","background":"#111014","logo":"logo.png"},   // example values only
 "voice":"voice_final.wav","words":"words.json","music":"auto","sfx":"auto",
 "scenes":[
  {"start":0,"end":{"word":6},"bg":{"type":"brand"},"layers":[
    {"type":"image","src":"face.jpg","w":720,"h":720,"y":640,"enter":"zoom"},
    {"type":"counter","to":120,"suffix":"K","y":1180,"key":true,"at":{"word":0}},
    {"type":"tag","text":"LIKES","y":1010,"at":{"word":3}}]},
  {"start":{"word":6},"end":{"word":14},"bg":{"type":"image","src":"post.png","blur":20,"dim":0.5},"layers":[
    {"type":"image","src":"post.png","w":820,"y":760,"enter":"up"},
    {"type":"label","text":"Source: @account on Instagram","y":1330,"at":{"word":7}}]}
 ]}
## Approved example (studio): scenes from the install tutorial (file names are the user's images)
{"style":"studio","brand":{"accent":"<accent>","background":"<dark>","light":"<light>","ink":"<ink>","logo":"<logo>"},
 "voice":"voice_final.wav","words":"words.json","music":"auto","sfx":"auto",
 "scenes":[{"start": 0, "end": {"word": 9}, "bg": "accent", "layers": [{"type": "icon", "name": "play", "size": 300, "y": 560, "rings": true}, {"type": "tag", "text": "MAKE IT TODAY", "size": 130, "y": 1080, "at": {"word": 6}, "key": true}]},
  {"start": {"word": 16}, "end": {"word": 25}, "bg": "light", "chip": "STEP 2", "layers": [{"type": "icon", "name": "arrow_down", "size": 150, "y": 300, "at": {"word": 16}}, {"type": "image", "src": "file.png", "w": 420, "y": 650, "shape": "none", "border": false, "at": {"word": 16}, "enter": "pop"}, {"type": "tag", "text": "ONE FILE", "size": 120, "y": 1020, "at": {"word": 17}, "key": true}, {"type": "tag", "text": "MAC", "size": 76, "x": 300, "y": 1210, "rot": -3, "at": {"word": 22}}, {"type": "tag", "text": "WINDOWS", "size": 76, "x": 740, "y": 1210, "rot": 3, "at": {"word": 24}}]},
  {"start": {"word": 25}, "end": {"word": 35}, "bg": "dark", "chip": "STEP 3", "layers": [{"type": "image", "src": "file.png", "w": 400, "y": 640, "shape": "none", "border": false, "at": {"word": 25}, "until": {"word": 29}, "enter": "zoom"}, {"type": "cursor", "at": {"word": 25}, "until": {"word": 29}, "path": [{"at": {"word": 25}, "x": 860, "y": 1100}, {"at": {"word": 26, "offset": -0.1}, "x": 600, "y": 720}], "clicks": [{"at": {"word": 26}, "double": true}]}, {"type": "tag", "text": "DOUBLE-CLICK", "size": 120, "y": 1100, "at": {"word": 25}, "until": {"word": 29}}, {"type": "image", "src": "install.png", "w": 900, "y": 720, "shape": "none", "border": false, "at": {"word": 29}, "enter": "up"}, {"type": "label", "text": "Illustration", "y": 1110, "at": {"word": 30}}, {"type": "tag", "text": "INSTALL SCREEN", "size": 100, "y": 330, "at": {"word": 33}}]},
  {"start": {"word": 37}, "end": {"word": 45}, "bg": "light", "chip": "STEP 4", "layers": [{"type": "window", "w": 860, "h": 560, "zone": true, "y": 600, "at": {"word": 37}, "drop_at": {"word": 44, "offset": -0.15}}, {"type": "drag", "src": "file.png", "w": 190, "from": [205, 1010], "to": [540, 665], "at": {"word": 38}, "drop": {"word": 44, "offset": -0.15}}, {"type": "or", "y": 1185, "at": {"word": 37}}, {"type": "label", "text": "Illustration", "y": 300, "at": {"word": 37}}]},
  {"start": {"word": 45}, "end": {"word": 54}, "bg": "dark", "layers": [{"type": "ring", "radius": 200, "y": 520, "at": {"word": 45}, "full_at": {"word": 53}, "icon": "bolt", "checks": [{"word": 48}, {"word": 50}, {"word": 53}]}, {"type": "tag", "text": "SETS EVERYTHING UP", "size": 110, "y": 1230, "at": {"word": 49}}]},
  {"start": {"word": 78}, "end": {"word": 87}, "bg": "light", "chip": "AGENT HOOK", "layers": [{"type": "header", "text": "Agente Gancho", "icon": "star", "y": 330, "at": {"word": 78}}, {"type": "bubble", "text": "NAME", "side": "left", "y": 590, "at": {"word": 83}}, {"type": "bubble", "text": "OFFER", "side": "right", "y": 790, "at": {"word": 84}}, {"type": "bubble", "text": "COLORS", "side": "left", "y": 990, "at": {"word": 86}, "swatches": true}]},
  {"start": {"word": 87}, "end": {"word": 102, "offset": -0.35}, "bg": "dark", "chip": "AGENT HOOK", "layers": [{"type": "cards", "items": ["Hook 1", "Hook 2", "Hook 3"], "ys": [380, 550, 720], "at": {"word": 89}, "script_at": {"word": 94}, "pick": {"index": 1, "at": {"word": 96}}}, {"type": "tag", "text": "HOOKS + SCRIPT", "size": 110, "y": 1250, "at": {"word": 90}, "until": {"word": 96}}, {"type": "tag", "text": "APPROVE IT", "size": 140, "y": 1250, "at": {"word": 96}, "key": true}]},
  {"start": {"word": 118}, "end": {"word": 127}, "bg": "dark", "layers": [{"type": "text", "text": "NO VOICE NOTES?", "size": 100, "y": 400, "at": {"word": 118}}, {"type": "wave", "w": 820, "y": 760, "at": {"word": 121}}, {"type": "tag", "text": "BUILT-IN NARRATOR", "size": 110, "y": 1120, "at": {"word": 122}, "key": true}]}]}
"""
