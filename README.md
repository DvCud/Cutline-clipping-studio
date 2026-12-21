<div align="center">

![Cutline — Long stream. Short highlights. A waveform turns into a captioned vertical video.](docs/cutline.svg)

# Cutline Clipping Studio

**A local video studio for YouTube, Kick and Twitch.**<br>
Follow a creator, clip a live broadcast, or turn a two-hour podcast into a handful of vertical highlights.

[Quick start](#quick-start) · [Streamer voice](#streamer-voice) · [How it works](#how-it-works) · [Live results](#live-results) · [Field guide](docs/guide.md)

</div>

---

## One link, three ways to cut

| What you have | What to do | What Cutline does |
| :-- | :-- | :-- |
| 🎙️ **A long podcast** | Paste the recording and ask for **5** clips. | Scans the recording, compares candidates across the episode and picks up to five moments. |
| 🔴 **A creator who goes live** | Add their channel once under **Auto-clip channels**. | Checks about once a minute while Cutline runs, starts capturing when it detects a broadcast and remembers which broadcasts it has seen. |
| 🎮 **A stream you missed** | Paste the replay URL. Leave the count blank for as many clips as possible. | Exports non-overlapping candidates as it scans. Supported Kick replays use a lower-bandwidth first pass. |

> **Want the strongest three moments from a replay?** Enter `3`. A count gives Cutline a reason to compare distant moments before exporting. On a live broadcast, the same number is a stopping point. Cutline can only judge what it has captured so far.

## Teach Cutline your taste

**Keep** a great opening, **Skip** a slow moment, or **★ Favorite** a clutch play. Cutline uses those ratings on future jobs for that creator. Open **Creator preferences** to set a target length, framing, speech language and highlight focus. Expand a score to see which caption cues contributed. Ratings stay on your PC and can be undone.

## Quick start

Cutline runs on Windows and opens in your browser. The tested setup uses **Python 3.13** and **Node.js 22** on PATH. A compatible NVIDIA GPU is optional.

**1. Get the studio.** [Download the ZIP](https://github.com/DvCud/Cutline-clipping-studio/archive/refs/heads/main.zip) and extract it, or use PowerShell.

```powershell
git clone https://github.com/DvCud/Cutline-clipping-studio.git
cd Cutline-clipping-studio
.\Start Clipping.cmd
```

**2. Launch.** If you downloaded the ZIP, double-click **Start Clipping.cmd**. The launcher installs dependencies and downloads face-tracking assets. The first transcription may also download a speech model. Keep the console open.

**3. Make your first cut.** Open [Cutline on this PC](http://127.0.0.1:8741/), paste a public HTTPS video link, enter `2`, leave **Smart** selected and press **Make clips**. Watch progress beside the source, then play the results under **Your clips**.

No Postiz account or paid AI API key is required to clip locally. Use media you have permission to process.

## Streamer voice

**Keep the whole conversation in the audio. Choose whose words appear on screen.**

| What you want | What to do |
|---|---|
| A clean video | Switch **Subtitles** off beside the link. Cutline still uses speech to find highlights and skips caption files and burned-in text. |
| Captions for a podcast or replay | Leave **Subtitles** on. The browser remembers your choice. Saved auto-clip channels also have individual switches. |
| Fewer teammate captions during a livestream | Install the optional models below. When Cutline detects multiple voices, it compares speech timing with the facecam, checking small mouth movements at up to 12 frames per second. |
| Recognition when the streamer looks away | Save a local voice profile. Strong consecutive voice matches can cover a hidden mouth. Weaker matches need visible lip movement. |

### Set up voice matching

1. After the first launch, close Cutline and run the optional model installer from the project folder with Python 3.13.

   ```powershell
   python setup_dialogue.py
   ```

2. Restart Cutline. Open **Streamer voice** on a saved clip with a known channel. Choose **7–30 seconds** of clean solo speech you have permission to use. **Start at playhead** marks the beginning.
3. Select **Save profile**. Cutline applies it to future live captions for that channel, even when it detects only one speaker. Use the same panel to replace or remove it.

> [!NOTE]
> Voice matching is experimental. A quiet streamer watching a show may produce a clip with no subtitles. Fast exchanges, overlapping speech and a tiny facecam can also hide genuine words. Check clips marked for review. The original audio stays intact.

The profile is a local speaker vector in `.models/voices-v1/`. Cutline saves no extra enrollment audio. Deleting the source clip leaves the profile in place. Use **Remove profile** to delete it. [Read the voice settings guide](docs/guide.md#streamer-voice).

## How it works

### 01 · Find the moment

For live clips, Cutline can include the setup before a visible facecam reaction and use the reaction to help rank the moment. Cutline also looks for speech, pauses, topic changes and scene transitions. Where available, YouTube chat bursts and replay heatmaps add audience signals. For limited recording jobs, the ranking discourages nearby moments and repeated topics.

### 02 · Keep the action in frame

| Smart layout | What you see in the 9:16 export |
| :-- | :-- |
| **Gaming and watch parties** | A detected facecam above the gameplay, with manual corner presets for unusual overlays. |
| **Interviews and podcasts** | Portrait crops that follow likely speakers using face position, mouth movement and speech timing. |
| **Uncertain shots** | The full picture over a blurred background so important context stays visible. |

### 03 · Caption the way people speak

> **Spoken Hindi + English**　अगर मैं आया तो 930
> **On screen**　Agar main aaya to 930

Cutline writes Hindi in Latin letters alongside English, checks for repeated phrases and timing problems, and includes gaming vocabulary for mixed-language conversations. Captioned clips get an SRT file. With the optional dialogue models, Cutline also cross-checks English speech against a second transcription and flags disagreements. When Hindi is detected and translation succeeds, a separate English WebVTT track is available from the player’s **CC** menu. Streamer-filtered clips skip this translation because it would include the other voices again.

### 04 · Finish in the dashboard

- **Fix a word once.** Add creator spellings to the glossary and rebuild captions from a clean master kept for seven days by default.
- **Recover interrupted work.** The local SQLite queue stores active jobs and export checkpoints. [Recovery limits and storage settings](docs/guide.md#recovery-and-storage).


- **Edit a copy.** Trim, split, zoom and reposition the frame. Subtitle files are retimed, and the original stays intact.
- **Keep each stream together.** Filter by source, preview clips, download MP4s or open a dated folder with a timestamp index and clip count.
- **Clean up in batches.** Select clips or all visible results, move them to Trash and undo the batch. Permanent deletion requires a separate confirmation per clip.
- **Prepare a social draft.** Edit locally suggested titles, captions and hashtags. Schedule a local draft or send a private draft to a connected Postiz channel.

## Live results

One two-clip run on a live Kick broadcast produced the following results. Both exports used speaker tracking and 720 × 1280 video.

| First clip ready | Both clips ready | Clip lengths | Subtitle cues |
| :--: | :--: | :--: | :--: |
| **79.31 s** | **126.56 s** | 33.63 s · 39.54 s | 26 each |

These are observations from one machine and broadcast. Capture and processing overlap. Both clips ended mid-thought, so preview the cuts before sharing. Overlapping voices, noise and fast camera changes can also affect captions and framing.

## Inside a stream folder

```text
Clips/
└── 2026-12-19 19-30-00 - Friday Finals [abc123]/
    ├── Clip index.txt                   Total clips and source timestamps
    ├── 20261219-193120-a1b2c3.mp4       Vertical video with burned-in captions
    ├── 20261219-193120-a1b2c3.srt       Timed captions
    ├── 20261219-193120-a1b2c3.en.vtt    Optional English track
    └── 20261219-193120-a1b2c3.json      Source, layout and draft details
```

Live timestamps start when capture begins. Keep the JSON files next to the MP4s so the dashboard can reconstruct the library.

<details>
<summary><strong>Operating notes and troubleshooting</strong></summary>

- **A live clip has not appeared yet.** Cutline checks roughly 42-second windows and waits for recognized speech. The live timer counts down to a scan. Recording timers estimate remaining work.
- **A long video is downloading first.** YouTube recordings of ten minutes or longer can require full temporary tracks. Leave disk space for the recording and exports.
- **The source is unavailable.** Check that the link is public and playable in your region. Platform changes and access restrictions can interrupt downloads.
- **A crop looks wrong.** Try Full frame or a fixed facecam corner. Zooming an existing export can crop its burned-in captions.
- **The dashboard is closed.** Monitoring and scheduling continue while the local server runs. Closing the console stops the server.

See the [field guide](docs/guide.md) for layout settings, recording modes, caption checks and draft scheduling.

</details>

<details>
<summary><strong>Privacy and optional Postiz setup</strong></summary>

Cutline serves the dashboard on loopback. Speech recognition, ranking and rendering run locally. Fetching media, available chat activity, software packages and model files requires network access.

Use **Connect Postiz** to choose a Postiz Cloud channel. For self-hosted servers, run **Connect Postiz.cmd**. Local scheduled drafts become Ready while the app is running. A Postiz draft uploads the video and text to the connected service. **Public posting is disabled.**

The API key is stored in plain text in `postiz.json`. Keep it private. Remove that file to disconnect. Git ignores credentials, the watchlist, media, logs, model caches and temporary captures.

</details>

<details>
<summary><strong>CLI, development and tests</strong></summary>

With the studio running, use another PowerShell window in the project folder.

```powershell
python clip.py
python clip.py -n 2 "https://www.youtube.com/watch?v=VIDEO_ID"
python workflow.py
```

Replace `VIDEO_ID` with a public video ID. Omit `-n 2` for unlimited candidates. The workflow report shows recent processing steps and timings.

After the launcher has installed dependencies, run the checks from the repository root.

```powershell
python -m unittest discover
node tests/bulk_controls.cjs
node tests/creator_controls.cjs
python smoke.py
```

| Area | Start here |
| --- | --- |
| Dashboard and local server | [index.html](index.html) · [app.py](app.py) |
| Capture and monitoring | [monitor.py](monitor.py) · [recording.py](recording.py) · [kick_replay.py](kick_replay.py) |
| Ranking and framing | [highlights.py](highlights.py) · [signals.py](signals.py) · [framing.py](framing.py) |
| Voice matching and lip sync | [voice_profile.py](voice_profile.py) · [dialogue.py](dialogue.py) · [lipsync.py](lipsync.py) |
| Speech and captions | [speech_engine.py](speech_engine.py) · [hinglish.py](hinglish.py) · [gaming_speech.py](gaming_speech.py) |
| Library, edits and drafts | [library.py](library.py) · [studio.py](studio.py) · [postiz_link.py](postiz_link.py) |

</details>

---

### Built with

[yt-dlp](https://github.com/yt-dlp/yt-dlp) for media access · [FFmpeg](https://ffmpeg.org/) for processing · [faster-whisper](https://github.com/SYSTRAN/faster-whisper) for speech · [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) for optional speaker recognition and English dialogue checks · [MediaPipe](https://github.com/google-ai-edge/mediapipe) for face landmarks · [Postiz](https://github.com/gitroomhq/postiz-app) for optional social drafts.

The topic boundary algorithm in [topics.py](topics.py) adapts [ClipsAI](https://github.com/ClipsAI/clipsai). Its [MIT license and attribution](ClipsAI-LICENSE.txt) are included.
