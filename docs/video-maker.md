# Video Maker

`/videos` (menu: Build, Video Maker) turns a concept into an animated video with music.

## How a video is made

1. The person describes the concept and picks a shape (wide, tall, square) and a length (15, 30 or 60 seconds).
2. The organization's AI model writes a **storyboard** as JSON (`services/core/videos.py`): the kind of each scene, the place, the
   pictures that act in it and the words. It counts as one of the organization's daily AI requests and runs in the background.
3. The server checks the storyboard: only known scenes, places and pictures, limited text, and **no figure that the person did not write**
   (counts up to 10 are allowed).
4. The browser draws and scores the video from the storyboard and saves the file. The server never renders, so it needs no graphics
   card, no video service and no extra setting.

When no AI model answers, the person gets a simple version made from their own sentences, and the page says so.

## Files

| File | Purpose |
|---|---|
| `services/core/videos.py` | Table `videos`, the model's instructions, the checks, the simple version |
| `apps/workspace/videos.jsx` | The page: form, player, changes, download |
| `apps/workspace/video-engine.jsx` | Timeline, cuts between scenes; built as `workspace-video.js` and loaded only on this page |
| `apps/workspace/video-scenes.jsx`, `video-places.jsx` | The 10 kinds of scenes; the 15 places and 6 colour styles |
| `apps/workspace/video-music.jsx` | Six kinds of music, composed note by note in the browser |
| `apps/workspace/video-export.jsx` | Saves H.264 MP4 where the browser can, else WebM; records in real time in browsers without WebCodecs |
| `apps/workspace/public/video-pictures.json` | 520 drawings, made by `scripts/build_video_pictures.mjs` |

## Rights

The drawings are Microsoft Fluent Emoji (MIT), the lettering is Baloo 2 (SIL Open Font License) and the music is generated, so the
videos may be used commercially. The file writer is Mediabunny (MPL 2.0), used unchanged.

## Limits

- 200 videos per organization, three being written at a time. Only storyboards are stored; the file is made on the person's device.
- Videos are illustrated animation, not filmed or photo-realistic footage, and have no spoken voice.
- Firefox and Chrome on Linux have no AAC encoder: their files carry Opus sound, which some phone apps do not play.
