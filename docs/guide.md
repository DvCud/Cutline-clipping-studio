# Cutline field guide

[Back to Cutline](../README.md)

## Hindi and English
New clips use multilingual speech recognition. Hindi is written in Latin letters alongside English in the video. When Hindi script is detected, Cutline also runs an English translation pass on that clip. Select English from the video player's CC menu or download the .en.vtt file alongside the MP4. The English track is separate from the MP4. Existing exports stay unchanged. Accuracy varies with noise, dialect and speakers talking over one another. Cutline uses the cached multilingual Whisper Large V3 model on a supported NVIDIA GPU, with Turbo or Small as fallbacks. It uses Small or Base on CPU. New captioned exports include SRT timing files. The English translation runs separately. A fresh installation uses Base unless the optional models are present.

## Stream folders
Click a stream card to filter the library. Click again to see all clips. Open stream folder takes you to the videos, subtitles and Clip index.txt. Each index lists the total and source time ranges. Live offsets start at capture. Folder dates use local capture time, or export time for older files. Repeated captures without a stable broadcast ID get separate folders to avoid mixing different broadcasts.
For YouTube recordings of ten minutes or more, Cutline downloads validated video and audio tracks into temporary storage before scanning. It uses original timed captions when available and local transcription otherwise. Allow free disk space for the full recording.
Completed Kick replays use a parallel low-bitrate audio scan where supported. With a clip count, Cutline ranks audio peaks across the replay before fetching full-quality highlights. Without a count, it exports each batch as it goes. Speech recognition runs only on selected clips, so quiet conversations can rank lower. Unsupported playlists use standard processing.

## Selection and caption checks
On completed Kick replays, speech activity, pauses and changes in volume inform scoring across the entire audio. With a count specified, Cutline considers previous exports from the same source and avoids overlapping them by more than two seconds when alternatives exist. Up to eight time bands contribute candidates for transcript review, depending on the requested count. Spacing and vocabulary overlap influence the final choice. Topics are compared using words, not a visual scene model. An unlimited job still exports as it scans. Standard recordings use speech-aware ranking and a proximity penalty for limited jobs. Live capture remains incremental.

Large V3 checks predicted word timing, repeated output and speech coverage. A suspect window gets one additional decoding pass. The app keeps the higher quality score. It also checks translated English segments and limits caption display durations. Existing text tracks can bypass speech recognition. These checks cannot reliably infer meaning when speakers overlap. Translation is an optional VTT track, with Roman captions in the video.

## Smart layouts and speaker tracking

Smart is the default for new clips. Cutline samples the landscape video five times per second, checks face positions and mouth motion against timed speech, and switches between portrait crops and the full frame. Before speaker tracking, Smart checks nine frames for stationary corner borders and verifies a face inside the detected inset. It uses the measured camera dimensions above the full game or watch party. If no inset is confirmed, regular tracking and the fixed-corner fallback remain available. Follow speaker includes smaller faces. Full frame skips tracking. A fixed facecam choice places the selected 36% corner above the complete gameplay frame.

Choose a layout beside a saved channel to apply it to upcoming clips. A preview appears during rendering for reframed clips. Camera choices can be wrong during laughter, rapid cuts, overlapping dialogue or phone calls. Existing exports retain their layout. Tracking runs locally and adds processing time. Run python setup_vision.py to restore the vision packages and model if needed. Cutline uses the full frame when tracking fails.

## Multiple speakers and live reactions

Run `python setup_dialogue.py` once for optional local dialogue analysis. It installs sherpa-onnx plus checksummed WeSpeaker and Parakeet model files (about 509 MB of model downloads). The normal Whisper path works without them. There is no account, subscription or audio upload for this processing.

For continuous live sections Cutline clusters voices locally and estimates a softer secondary voice track with frequency masks. When English is detected, a second recognizer checks wording, names and missed replies. This works best with distinct voices and can still miss simultaneous speech. Source audio remains unchanged. Group numbers are temporary estimates within a section. Cutline does not identify people or store voice embeddings.

Expand the score on a clip to see voice groups, expression peaks and transcript agreement where available. Confidence is capped by agreement when two usable transcripts exist. Fast exchanges and differing transcripts can trigger review. The camera analysis looks for changes in mouth shape, brows and head movement. A late strong reaction plus a clear verbal restart can shorten the lead-in. These cues do not establish a person's emotional state.

## Live caption confidence and reactions

Expand a clip score to inspect estimated subtitle confidence. Cutline uses speech alignment, recognizer probabilities when available, repetitions, background interference and reading speed. The score is a review aid. A high value cannot guarantee correct spellings, translations or names.

Cutline uses voice detection and spectrum measurements to skip sustained music or noise before transcription. It can recover short spoken sections. Very weak or repetitive candidates are rejected before encoding. Short samples and uncertain captions may still appear under **Needs review**. The previous clips remain unchanged.

Motion and mouth opening in a verified camera inset can raise a candidate’s rank. This cannot identify an emotion or tell who is speaking. When another complete section is available during export, Cutline can analyze one section ahead while FFmpeg continues capturing. Model calls still share a lock to limit GPU memory use.

## Live highlight checks

Live jobs check endings and separate abrupt chat moderation interruptions from a preceding story. A short complete reaction may be saved on its own. Cutline looks for quiet speech gaps of at least 2.8 seconds and leaves a margin on either side. It preserves louder action, detected scene jumps and separately timed speech. The dashboard shows source timestamps alongside the shorter playback duration. The previous facecam corner is checked again against the current frames.

Hindi-dominant gaming and watch-party streams use a Hindi transcription pass first. The separate English translation may still paraphrase names or miss details. Check captions before publishing.

## Highlight selection and editing

Cutline samples keyframes for scene changes. It can also use YouTube chat bursts and long recording replay heatmaps when available. It falls back to local ranking when these are missing. The recording shortlist discounts repeated topics and nearby highlights.

Choose **Edit clip** under any video. Seek to the boundaries and choose **Start here** or **End here**. Optionally choose **Split here** for two copies. Each part needs at least one second. Zoom and pan adjust the existing vertical export, so check that burned-in subtitles remain visible. **Reset** discards preview changes. **Export copies** keeps the original and saves copies with retimed subtitle files in the same folder.

## Creator preferences and highlight scores

Open **Creator preferences** on a clip. Choose a focus, a target length (24, 36 or 42 seconds), a framing default and a speech recognition hint. The next job loads these settings automatically. Sentence boundaries and available footage affect the actual length. Manual framing overrides the default. The language hint applies when Cutline transcribes audio. Existing platform captions can still be used.

**Keep** favors similar moments. **Favorite** counts twice and adds the clip to the Favorites view. **Skip** lowers priority without removing the clip. Choose another rating to replace it or click the same one again to clear it. Turn off learning to ignore votes while retaining favorites. Trashed clips stop contributing until restored. Edited copies start unrated.

The local job queue database stores preferences. Each clip JSON holds at most one rating. New jobs use active ratings for the same platform and creator. Older exports without a platform key apply only when rerunning that exact source. A saved creator profile takes precedence over earlier source defaults.

Expand **Highlight score** on new exports. The seven possible contributions are opening (20), content (20), reaction (15), audience (15), context (15), speech clarity (10) and originality (5). Unavailable categories are excluded from the denominator. Speech clarity uses the live confidence estimate. Audience uses available replay heatmap or chat peaks. A high score cannot guarantee views or accurate captions. Older and edited clips may show caption-only estimates.

Choose **Clutches and wins**, **Funny moments**, **Podcast insights** or **Debates** to favor those speech cues. A cue is an estimate. Cutline cannot confirm a victory from gameplay alone. Rating a clip also updates future priorities for that creator. Selection considers nearby setup, completed sentences, pauses and topic variety. Limited Kick replays compare transcribed finalists. Unlimited Kick replays still choose from audio before transcription.

New exports store a small set of hashes of ordered five-word phrases. Cutline compares them with other broadcasts by the same creator on the same platform. A close match can be skipped, so a job may return fewer clips than requested. Short passages, earlier exports without hashes and reruns of the same source are excluded from this cross-stream check.

## Draft planner

Open **Social draft** to edit suggestions based on the source title and transcript excerpt. Save locally or choose a future time and **Schedule**. Local drafts become Ready. The planner appears above the grid after the first save. Use **Save locally** to cancel a pending schedule before deleting a clip.

Run **Connect Postiz.cmd** to enable private drafts. New connections ask whether to send every new highlight automatically. Older configurations retain automatic drafts. For individual uploads, check the Postiz option and confirm the draft. Leave the time empty to send now. The local scheduler checks every five seconds while Cutline is running and processes overdue items at startup. Check Postiz before retrying an interrupted upload. Nothing publishes publicly.

**Connect Postiz** in the dashboard lists available Postiz Cloud channels after you enter a key. Choose a channel to save the connection locally in postiz.json. **Check Postiz** verifies access without uploading. Dashboard connections use manual drafts. Keep the key private and out of chat. New clips flag subtitle gaps of five seconds or longer, which may include silence.

For several clips, choose **Select clip** on each card or **Select all visible** after filtering by source. **Move to Trash** asks once for the group. Undo restores the successful moves. Hidden cards are deselected when switching filters. Permanent deletion stays individual in Trash.

## Quality checks and the caption editor

Live capture can reuse up to ten seconds of unused context from the previous section. When possible the ranking favors a shorter complete answer over a fragment. Speech detection checks for unsupported gaps before export. The recognition model retries up to two uncovered regions per pass. A separate check trims suspect closing fragments. The Needs review filter appears when new clips have flagged issues. Review flags are heuristics. They do not guarantee accuracy.

Choose **Captions & glossary** to add creator-specific spellings, one per line, such as `mouse pad = Mousepad`. Save settings for future jobs or edit the timed words and use **Rebuild captions**. Rebuilding replaces the MP4 captions and SRT locally without downloading again. The English VTT stays unchanged. Rebuilding requires a clean master and a clip without a pending schedule. Existing legacy exports and edited copies may lack masters.

New captioned clips retain a clean, silent vertical video beside the main MP4 for seven days by default. The original MP4 supplies audio during caption rebuilding. The studio-wide retention setting accepts 0–90 days. Zero expires the masters at the next cleanup and disables new ones. Active library cleanup runs on startup and hourly. Trash retains the whole bundle until restoration or permanent deletion.

## Recovery and storage

The local SQLite file `work/cutline.sqlite3` contains active jobs, source URLs, export checkpoints, temporary recording candidates, creator terms and retention settings. Keep it private and preserve it when cleaning temporary files. Queued jobs resume on startup. Completed live pieces can be recovered if their files remain readable. Previously processed six-minute podcast sections can reuse cached rankings, though source tracks may need downloading again. Some replay paths can rescan. Offline time cannot be recovered from a live feed. Stopping a job deliberately cancels recovery. **Run again** starts a separate job after completion.

There are two concurrent processing slots, serialized speech access, one encoder slot, a 1 GiB free-space check and a live backlog limit. Large recordings require more than the minimum. Use **Repair Cutline.cmd** with the app closed to reinstall runtime and tracking dependencies. This does not install optional GPU speech models.

### Subtitles

The switch below the link defaults to On and remembers your choice in this browser. New auto-clip channels inherit it. Each saved channel has a separate button for future clips. Off keeps internal speech analysis for highlights and exports clean video without caption files.

For live broadcasts, install the local speaker model with `python setup_dialogue.py` and enable face detection. Once multiple speakers are detected, Cutline scans the facecam at 6 fps and checks potential speech at 12 fps, compares mouth movement with timed speech and keeps words matching the strongest visible speaker. The dashboard shows **No verified lip sync** if the evidence is insufficient. Audio stays intact. Mixed-audio English translation is skipped for filtered clips. Ordinary recordings, replays and undetected speaker changes use normal captions. Tiny faces, delays, simultaneous voices and reactions can cause omissions or false matches.

Small facecams are cropped before resizing. For slight openings, both inner and outer lips must move together. Words crossing speaker boundaries or closely competing voice matches are withheld. This can miss speech when teammates talk over the streamer.

### Streamer voice

Open **Streamer voice** on a clip with a known channel. Play it, mark the start of 7–30 seconds of clear solo speech you have permission to use, then save. Use the same panel to replace or remove the channel profile. Cutline stores one normalized speaker vector under `.models/voices-v1/` using a hashed platform and creator key. No extra audio is saved. Removing the clip does not remove its voice profile.

Future live sections with captions enabled reuse the speaker embeddings. Moderate matches require mouth movement. Two consecutive strong matches can cover a hidden mouth. Competing voices and speaker changes veto uncertain words. Profile matching applies to single-voice sections too. When nothing matches, video still exports with original audio and a review flag. Translation from the mixed audio is disabled in this mode. A profile can match the wrong person or miss speech, especially when the sample includes background voices. Remove it to return to ordinary multi-speaker filtering.

### Subtitle review and voice updates

Cutline checks short Hindi speech regions for missing or low-confidence words. It can retry one region with surrounding audio and a noise estimate from nearby pauses. It also corrects common Roman Hindi spellings and gaming vocabulary. Noisy clips may take longer.

To refine a saved profile, choose **Streamer voice**, select 7–30 seconds of clear solo speech and choose **Add verified speech**. A matching sample contributes 25% to the updated profile before normalization. A mismatch leaves the original unchanged. Cutline does not learn from unverified team chat.

### Phase 13.1 optional speech models

Run `python setup_bilingual.py` from the project folder for the optional model files (about 1.6 GB). The installer verifies pinned SHA-256 checksums. Restart the studio after installation. In **Creator preferences → Speech recognition**, choose **Hinglish Prime (experimental)** to try the dedicated [Hinglish model](https://huggingface.co/Hub84/faster-whisper-hinglish-prime). Automatic detection keeps the multilingual recognizer. Models share a GPU slot, so changing modes can add loading time.

For live Hindi / Hinglish or Prime jobs with a saved voice, the optional [SepFormer model](https://huggingface.co/dellusional/sepformer-wsj02mix-int8-onnx) checks up to two ambiguous intervals per section. It separates two signals at 8 kHz and compares both to the enrolled speaker. Only a strong match with a clear lead changes the recognition input. Uncertain words can still be withheld. The MP4 soundtrack stays untouched. This requires the voice setup described above.

Roman Hindi corrections use nearby words and sentence breaks. A targeted weak-speech retry now consumes the retry budget for that window so a general gap pass cannot repeat it. Switching recognition modes does not change existing clips.

## Processing modes

Choose **Processing** beside Layout. The choice persists across restarts and applies studio-wide as new processing steps start.

- **Auto** overlaps analysis on PCs with at least six logical processors and allows live prefetch.
- **Background** lowers export priority on Windows and reduces simultaneous analysis and download work.
- **Low power** also reduces facecam preview width to at most 720 pixels and releases idle models after a minute instead of ten. Small faces may be harder to find. Power savings depend on hardware.

Recording exports try NVIDIA encoding with at least 512 MiB free on the first NVIDIA adapter. Encoder failure triggers CPU fallback and a two-minute cooldown. The dashboard shows the last successful encoder. New speech models use CPU below 1,400 MiB reported free. Memory checks are cached for 15 seconds.

Space estimates include a 1 GiB reserve. They cover the current track download or export step and depend on available metadata. At startup Cutline removes marked scratch directories older than 24 hours from work. Durable captures are excluded.

## Export checks and creator feedback

Cutline checks new vertical exports, clean masters, trims, splits and caption edits before replacing the destination. It scans packet timestamps and corruption flags, checks for 720 by 1280 video, and decodes the beginning of each required track. Clean masters are video-only. This quick check does not decode every frame or judge subtitle accuracy.

On profiled live streams, words outside detected turns and turns with repeated negative voice matches are withheld. This may omit real speech when the speaker detector misses a turn. Hinglish gaming captions join closely timed terms such as headshot and crosshair.

After **Skip**, choose an optional reason. Caption errors, wrong speaker and poor framing count as skips without penalizing the subject. Too long favors shorter clips, too slow favors denser speech and coverage, and incomplete ending favors finished thoughts and payoffs. Changes apply to future jobs for that creator when learning is enabled. Clicking Skip again clears the rating and reason.

## Speech separation and mixed languages

Auto rechecks language near pauses in longer conversations. With a local voice profile and the optional separator installed, live jobs can process up to two ambiguous regions per window in Auto or Background processing. A rescued word needs a strong separated voice match, visible mouth motion and the existing speaker checks. Low power skips separation. Without a visible facecam, overlap words remain withheld.

## Share potential

Expand the highlight score for an estimate based on opening strength, payoff, reactions and audience peaks. This is a ranking heuristic. It has no training data for actual views or shares. The shortlist drops repeated phrase signatures before filling available slots. A job may return fewer clips if there are too few distinct moments.

## Windows distribution and recovery

Extract the entire Cutline-Windows.zip folder to a writable local directory. Use Python 3.13 and Node.js 22 on PATH. Run Start Clipping.cmd. First setup needs internet access for packages and models. Optional voice and bilingual models still use the separate setup scripts.

Close Cutline before running Repair Cutline.cmd. It installs Python packages into a staging directory, tests imports and FFmpeg, and saves the previous runtime in .runtime-previous before switching. Restore Runtime.cmd swaps back. Interrupted switches with a missing runtime recover on launch. Older backup directories may remain under .runtime-backup-*. This protects Python dependencies only. Vision assets, speech models, settings and recordings are separate.

To build the source ZIP and SHA-256 file from a checkout run python build_release.py. The fixed file list excludes private data, cached dependencies, logs and media exports.

## Live dialogue in noisy streams

Cutline reuses speech-activity timings when reviewing a live window. On sparse Hindi speech it reduces stationary background noise for transcription only and tries a pass without the gaming prompt. A short retry can fill a missed or low-confidence utterance. The original audio stays in the clip.

With no detected camera and no voice profile, Cutline can estimate the foreground voice from multiple consistently louder turns. This requires at least five seconds of speech and a 5 dB lead in median turn level. Detected overlaps and uncertain words are withheld. A louder participant can still be mistaken for the streamer. These clips carry an **Estimated foreground voice** label and a review flag. Voice profiles and visible facecams retain their existing checks.

The live picker can skip brief chatter followed by a long wait, favors complete reactions and rejects weak dialogue. Background capture continues during analysis. In Auto, prefetching the next section during export requires six logical processors and at least 768 MiB of free GPU memory when available. Model changes invalidate the cached memory reading.

## Light and dark mode

Use the moon or sun in the dashboard header to switch themes. Cutline follows your device setting until you choose a theme. Your browser remembers the choice locally when storage is available.
