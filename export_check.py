"""Check completed MP4s before making them visible in the library."""


class InvalidExport(RuntimeError):
    pass


def verify(path, seconds, *, audio=True):
    import av
    try:
        with av.open(str(path)) as media:
            video = media.streams.video[0]
            if (video.codec_context.width, video.codec_context.height) != (720, 1280):
                raise InvalidExport('Unexpected export dimensions')
            tracks = [video]
            if audio:
                tracks.append(media.streams.audio[0])
            decoded = set()
            ends = {}
            for packet in media.demux(*tracks):
                if not packet.size:
                    continue
                if packet.is_corrupt or packet.pts is None:
                    raise InvalidExport('Damaged export packet')
                stream = packet.stream
                if stream.index not in decoded and packet.decode():
                    decoded.add(stream.index)
                end = (packet.pts + (packet.duration or 0)) * float(stream.time_base)
                ends[stream.index] = max(end, ends.get(stream.index, 0))
            for track in tracks:
                if track.index not in decoded:
                    raise InvalidExport('Undecodable export track')
                if abs(ends[track.index] - seconds) > min(.75, seconds * .2):
                    raise InvalidExport('Incomplete export track')
    except (IndexError, OSError, ValueError, av.error.FFmpegError) as exc:
        raise InvalidExport('Unreadable export or missing track') from exc
