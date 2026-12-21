<h1 align="center"><img src="docs/cutline.svg" width="100%" alt="Cutline Clipping Studio — Long stream. Short highlights."></h1>

<p align="center">
  <strong>Turn YouTube, Kick and Twitch broadcasts into vertical highlights on your PC.</strong><br>
  Paste a podcast, catch a replay or follow a channel. Cutline finds the moments, frames the action and adds captions.
</p>

<p align="center">
  <a href="https://github.com/DvCud/Cutline-clipping-studio/archive/refs/heads/main.zip"><strong>↓ Download for Windows</strong></a>
  &nbsp; · &nbsp; <a href="#see-cutline-in-action">Demo</a>
  &nbsp; · &nbsp; <a href="#quick-start">Quick start</a>
  &nbsp; · &nbsp; <a href="#streamer-voice">Streamer voice</a>
  &nbsp; · &nbsp; <a href="docs/guide.md">Field guide</a>
</p>

## See Cutline in action

<p align="center">
  <a href="docs/demo.gif"><img src="docs/demo.gif" width="680" alt="Cutline dashboard demo showing a sample link, one clip with subtitles off, processing progress, the clip library and a trim from 24 to 16.8 seconds."></a>
</p>

**From link to edited copy.** Watch a clip land in the library, then see how to shorten it without changing the original. This recording uses the real dashboard with sample footage and simulated processing progress. The trim and export run in Cutline.

## Light and dark mode

Select the **moon** in the top-right corner for dark mode or the **sun** to return to light mode. The change applies immediately across the dashboard, clip library, editor and dialogs.

Cutline follows your device theme until you choose one. Your browser [remembers your preference locally](docs/guide.md#light-and-dark-mode) when storage is available.

## What's new in Phases 22–24

| Phase | What changes in your clips |
| --- | --- |
| **22 &nbsp; Clearer dialogue** | For Hindi speech with long gaps, Cutline reduces steady background noise during transcription and retries uncertain passages. The exported audio stays intact. |
| **23 &nbsp; Tighter highlights** | Cutline can skip a long wait before a conversation, favor reactions with complete endings and protect words that cross a proposed cut. |
| **24 &nbsp; Faster processing** | Cutline reuses speech timings. In Auto mode, it checks available GPU memory before analyzing the next section during export. |

[Explore live dialogue settings and limits](docs/guide.md#live-dialogue-in-noisy-streams)

<details>
<summary><strong>Benchmark &nbsp; | &nbsp; Two HODGamer clips with overlapping Hinglish dialogue</strong></summary>

| Metric | Phases 19–21 | Phases 22–24 |
| --- | ---: | ---: |
| Clips with automatic subtitles | 1 of 2 | **2 of 2** |
| Processing after capture | 89.83 s | **66.85 s** |
| Word errors against 88 reference words | 92 | **49** |
| Highlight scores out of 100 | 44 / 71 | 42 / 77 |

Both runs used the same two recorded 42-second windows. Processing took **25.6% less time** in the second run. The cuts changed and the second clip was shorter. The approximate reference follows the main speaker in the earlier cuts. Extra words count as errors, so the error count can exceed the reference length. The second clip used estimated speaker attribution and needs review.

</details>

<details>
<summary><strong>Earlier updates &nbsp; | &nbsp; Phases 19–21</strong></summary>

| When this happens | What Cutline does |
| --- | --- |
| **19** &nbsp; A streamer switches between Hindi and English | [Auto language detection](docs/guide.md#speech-separation-and-mixed-languages) listens again near natural pauses in longer conversations. |
| **20** &nbsp; The same play appears twice | The shortlist drops repeated passages and looks for a distinct moment to fill the slot. Expand **Highlight score** to see [share potential](docs/guide.md#share-potential) and the cues behind it. |
| **21** &nbsp; A Windows dependency update fails | [Runtime recovery](docs/guide.md#windows-distribution-and-recovery) keeps the previous Python packages available while the replacement is tested. |

</details>

## What are you clipping?

| Start with | Try this | What happens |
| :--- | :--- | :--- |
| 🎙️ **A two-hour podcast** | Ask for `5` clips | Cutline compares moments across the episode and picks up to five, avoiding repeated topics. |
| 🎮 **A stream replay** | Leave the count blank | Get as many non-overlapping highlights as possible. Supported Kick replays use a lower-bandwidth first pass. |
| 🔴 **A creator who goes live** | Add a channel once | Cutline checks about once a minute while running. It starts capturing when it detects a broadcast and stops at your clip limit. |

> [!TIP]
> Want the best three moments from the **whole** stream? Enter `3` on the replay. During a live broadcast, Cutline can only rank what it has captured so far.

## Quick start

**Windows** · Python 3.13 and Node.js 22 on PATH · Optional NVIDIA GPU

1. **[Download the ZIP](https://github.com/DvCud/Cutline-clipping-studio/archive/refs/heads/main.zip)** and extract it. Double-click **Start Clipping.cmd**. Keep the console open while Cutline runs.
2. **[Open the studio](http://127.0.0.1:8741/)** and paste a public HTTPS link. For your first run, enter `2`, leave **Smart** selected and choose **Subtitles** on or off.
3. **Select Make clips.** Follow the timer beside the link, then preview your MP4s under **Your clips**. Each stream gets a dated folder with timestamps and a clip count.

<details>
<summary><strong>Prefer PowerShell? Clone and launch</strong></summary>

```powershell
git clone https://github.com/DvCud/Cutline-clipping-studio.git
cd Cutline-clipping-studio
& ".\Start Clipping.cmd"
```

</details>

The launcher installs dependencies and face-tracking assets. The first transcription may download a speech model. Local clipping needs no paid AI key or Postiz account. Use media you have permission to process.

<details>
<summary><strong>Windows repair, rollback and packaging</strong></summary>

Close Cutline before running either recovery command.

- **Repair Cutline.cmd** stages fresh Python packages and checks imports and FFmpeg before switching.
- **Restore Runtime.cmd** swaps back to the previous Python runtime when available. If a switch was interrupted and the runtime folder is missing, the launcher attempts recovery automatically.

Rollback covers Python dependencies only. Keep separate backups of clips, models and settings.

To distribute a source copy, run `python build_release.py`. It creates `dist/Cutline-Windows.zip` and a SHA-256 checksum. The ZIP excludes recordings, credentials and model caches. Recipients still need Python, Node.js and internet access for initial setup.

</details>

### Inside the dashboard

[![Cutline home screen with the link field, clip count, subtitle switch, layout picker and automatic channel monitoring](docs/dashboard.png)](docs/dashboard.png)

## How it works

### 01　Find the moment

Cutline looks for changes in speech, pacing, topics and scenes. A facecam reaction can pull in the setup that made it funny. YouTube chat bursts and replay heatmaps add audience signals when available.

**Choose what matters.** Prioritize clutch plays, funny moments, podcast insights or debates. Cutline looks for a short setup before a reply, favors complete endings and checks for repeated passages across broadcasts. Expand **Highlight score** to see the [seven scoring categories](docs/guide.md#creator-preferences-and-highlight-scores) and which signals were available.

**Why did this clip stand out?** A strong opening, a resolved payoff, a visible reaction or an audience peak can raise the share-potential rating. Use it to choose what to preview first. It does not predict view counts. If too few distinct moments qualify, Cutline may return fewer clips than requested.

**Make the next batch better.** Choose **Keep**, **Skip** or **★ Favorite** to influence future picks for that creator. Open **Creator preferences** to adjust length, language, framing and highlight focus. You can undo ratings at any time.

### 02　Frame the story

![Illustrated Cutline layouts. Gaming stacks the facecam above gameplay, podcast mode follows the speaker, and full frame preserves the wide shot.](docs/layouts.svg)

**Smart** chooses a layout for the footage. Set a fixed camera corner for unusual overlays, or choose **Full frame** to preserve a scoreboard, slide or group shot. [Explore framing controls →](docs/guide.md#smart-layouts-and-speaker-tracking)

### 03　Caption the way people speak

| Spoken Hindi | On screen in Hinglish |
| :---: | :---: |
| अगर मैं आया तो 930 | **Agar main aaya to 930** |

Cutline writes Hindi in Latin letters alongside English and recognizes gaming terms. Captioned clips include an SRT file. When Hindi translation succeeds, the player’s **CC** menu offers a separate English track.

**Prefer a clean export?** Turn **Subtitles** off beside the link. Highlight analysis still runs. The browser remembers your choice, and saved channels have their own switches.

## Streamer voice

**Keep team chat in the audio and focus captions on the streamer.** With the optional models installed, Cutline compares speech timing with lip movement when it detects multiple voices. It checks small facecams at up to 12 frames per second.

<details>
<summary><strong>Enable local speaker recognition and save a voice profile</strong></summary>

1. After launching once, close Cutline. Run the installer from the project folder with Python 3.13.

   ```powershell
   python setup_dialogue.py
   ```

2. Restart Cutline. Open **Streamer voice** on a saved clip with a known channel. Use **Start at playhead** to mark **7–30 seconds** of clear solo speech you have permission to use.
3. Choose **Save profile**. Future live captions for that channel use voice matching even when Cutline detects only one speaker. Strong consecutive matches can cover a hidden mouth. Weaker matches need visible lip movement.

Cutline stores a speaker vector under `.models/voices-v1/` without saving extra enrollment audio. Deleting the clip leaves the profile in place. Use **Remove profile** to delete it. The installer also enables a second transcription check for English dialogue.

[Read the voice settings guide →](docs/guide.md#streamer-voice)

</details>

> [!NOTE]
> Voice matching is experimental. Overlapping speech and small facecams can cause missed words or false matches. If Cutline cannot verify a speaker, the export may have no captions. Filtered clips skip the separate English translation because it would include other voices.

**No facecam or saved profile?** Cutline can estimate the foreground speaker when one voice is consistently louder across several turns. Look for **Estimated foreground voice** in the dashboard. Check those captions before sharing, especially when a teammate has a louder microphone. Cutline withholds words during detected overlaps in this mode.

**When teammates talk over the streamer** &nbsp; With a saved voice profile and the optional separator, Cutline can isolate up to two ambiguous regions per live analysis window. A word from an overlap must pass voice checks and line up with visible lip movement. **Low power** skips separation.

After setting up speaker recognition, close Cutline and run `python setup_bilingual.py` to install the [optional Hinglish recognizer and separator](docs/guide.md#phase-131-optional-speech-models). Restart the studio and leave the creator's language on **Auto** for mixed-language streams.

## Finish in the studio

| Clip library | Trim and reframe |
| :---: | :---: |
| [![Sample clip folders and vertical previews with scores and editing controls](docs/library.png)](docs/library.png) | [![Cutline editor with the end set to 16.8 seconds, zoom and positioning controls](docs/editor.png)](docs/editor.png) |

Select a screenshot to open it at full size.

| Task | Dashboard controls |
| :--- | :--- |
| **Review** | Play clips, inspect highlight scores and check flagged captions. Save creator spellings in the glossary. Clean masters for caption edits are kept for seven days by default. |
| **Recut** | Trim, split, zoom or reposition a copy. Cutline retimes subtitle files and preserves the original. |
| **Organize** | Filter by source, select multiple clips and move them to Trash. Restore a batch or permanently delete individual clips with confirmation. |
| **Prepare a draft** | Edit suggested titles, captions and hashtags. Schedule locally or send a private draft to a connected Postiz channel. Public posting is disabled. |

## Studio reference

<details>
<summary><strong>Live results · Two clips from one Kick broadcast</strong></summary>

One two-clip run on a live Kick broadcast produced the following results. Both exports used speaker tracking and 720 × 1280 video.

| First clip ready | Both clips ready | Clip lengths | Subtitle cues |
| :--: | :--: | :--: | :--: |
| **79.31 s** | **126.56 s** | 33.63 s · 39.54 s | 26 each |

These are observations from one machine and broadcast. Capture and processing overlap. Both clips ended mid-thought, so preview the cuts before sharing. Overlapping voices, noise and fast camera changes can also affect captions and framing.

</details>

<details>
<summary><strong>Inside a stream folder · Files and timestamps</strong></summary>

```text
Clips/
└── 2026-12-19 19-30-00 - Friday Finals [abc123]/
    ├── Clip index.txt                   Total clips and source timestamps
    ├── 20261219-193120-a1b2c3.mp4       Vertical video, optionally captioned
    ├── 20261219-193120-a1b2c3.srt       Timed captions when enabled
    ├── 20261219-193120-a1b2c3.en.vtt    Optional English track
    └── 20261219-193120-a1b2c3.json      Source, layout and draft details
```

Live timestamps start when capture begins. Keep the JSON files next to the MP4s so the dashboard can reconstruct the library.

</details>

<details>
<summary><strong>Operating notes and troubleshooting</strong></summary>

- **A job was interrupted.** The local SQLite queue stores active jobs and export checkpoints. [Recovery limits and storage settings](docs/guide.md#recovery-and-storage).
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
node tests/theme_controls.cjs
python smoke.py
```

| Area | Start here |
| --- | --- |
| Dashboard and local server | [index.html](index.html) · [app.py](app.py) |
| Capture and monitoring | [monitor.py](monitor.py) · [recording.py](recording.py) · [kick_replay.py](kick_replay.py) |
| Ranking and framing | [highlights.py](highlights.py) · [signals.py](signals.py) · [framing.py](framing.py) |
| Voice matching and lip sync | [voice_profile.py](voice_profile.py) · [dialogue.py](dialogue.py) · [lipsync.py](lipsync.py) · [live_review.py](live_review.py) |
| Speech and captions | [speech_engine.py](speech_engine.py) · [hinglish.py](hinglish.py) · [gaming_speech.py](gaming_speech.py) |
| Library, edits and drafts | [library.py](library.py) · [studio.py](studio.py) · [postiz_link.py](postiz_link.py) |

</details>

---

### Built with

[yt-dlp](https://github.com/yt-dlp/yt-dlp) for media access · [FFmpeg](https://ffmpeg.org/) for processing · [faster-whisper](https://github.com/SYSTRAN/faster-whisper) for speech · [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) for optional speaker recognition and English dialogue checks · [MediaPipe](https://github.com/google-ai-edge/mediapipe) for face landmarks · [Postiz](https://github.com/gitroomhq/postiz-app) for optional social drafts.

The topic boundary algorithm in [topics.py](topics.py) adapts [ClipsAI](https://github.com/ClipsAI/clipsai). Its [MIT license and attribution](ClipsAI-LICENSE.txt) are included.

<p align="center"><a href="#quick-start">Get started</a> &nbsp; · &nbsp; <a href="docs/guide.md">Open the field guide</a></p>
