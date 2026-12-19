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

## Highlight selection and editing

Cutline samples keyframes for scene changes. It can also use YouTube chat bursts and long recording replay heatmaps when available. It falls back to local ranking when these are missing. The recording shortlist discounts repeated topics and nearby highlights.

Choose **Edit clip** under any video. Seek to the boundaries and choose **Start here** or **End here**. Optionally choose **Split here** for two copies. Each part needs at least one second. Zoom and pan adjust the existing vertical export, so check that burned-in subtitles remain visible. **Reset** discards preview changes. **Export copies** keeps the original and saves copies with retimed subtitle files in the same folder.

## Draft planner

Open **Social draft** to edit suggestions based on the source title and transcript excerpt. Save locally or choose a future time and **Schedule**. Local drafts become Ready. The planner appears above the grid after the first save. Use **Save locally** to cancel a pending schedule before deleting a clip.

Run **Connect Postiz.cmd** to enable private drafts. New connections ask whether to send every new highlight automatically. Older configurations retain automatic drafts. For individual uploads, check the Postiz option and confirm the draft. Leave the time empty to send now. The local scheduler checks every five seconds while Cutline is running and processes overdue items at startup. Check Postiz before retrying an interrupted upload. Nothing publishes publicly.

**Connect Postiz** in the dashboard lists available Postiz Cloud channels after you enter a key. Choose a channel to save the connection locally in postiz.json. **Check Postiz** verifies access without uploading. Dashboard connections use manual drafts. Keep the key private and out of chat. New clips flag subtitle gaps of five seconds or longer, which may include silence.

For several clips, choose **Select clip** on each card or **Select all visible** after filtering by source. **Move to Trash** asks once for the group. Undo restores the successful moves. Hidden cards are deselected when switching filters. Permanent deletion stays individual in Trash.
