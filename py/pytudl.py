#!/usr/bin/env python3

import os
import re
import argparse
import pyperclip
import yt_dlp
from transliterate import translit
from anyascii import anyascii

REMOVE = r"[\\/\'\"_\.,:!;()…]"
# REPLACE with  \ -> Re-make/Re-model


class _FilteredLogger:
    """yt-dlp routes ALL normal status output (e.g. "[youtube] Extracting
    URL...", "[download] Destination...", progress percentages) through
    logger.debug()/info() once a custom logger is set - not just genuine
    warnings/errors. So debug()/info() are silenced entirely here, and only
    warnings not already implied by our own NOTE/summary output are shown.
    """
    _SUPPRESS = (
        'PO Token',
        'forcing SABR streaming',
        'Signature solving failed',
        'n challenge solving failed',
    )

    def debug(self, msg):
        pass

    def info(self, msg):
        pass

    def warning(self, msg):
        if not any(s in msg for s in self._SUPPRESS):
            print(msg)

    def error(self, msg):
        print(msg)


def download(url, title, dest):
    """Download audio from YouTube using yt-dlp"""
    ydl_opts = {
        # Prefer Opus/WebM, but this only helps if one of the clients below
        # still returns a real (non-SABR/non-PO-Token-gated) URL for it.
        # If every client's audio-only formats get filtered out, this falls
        # back to /best, which can end up being an old combined itag (e.g.
        # 18: 360p video+audio) instead of a real audio-only stream.
        'format': 'bestaudio[acodec^=opus]/bestaudio[ext=webm]/bestaudio/best',
        'outtmpl': os.path.join(dest, f'{title}.%(ext)s'),
        'noplaylist': True,
        'quiet': True,
        'noprogress': True,
        'logger': _FilteredLogger(),
        'extractor_args': {
            'youtube': {
                'player_client': ['android', 'web', 'mweb', 'tv', 'tv_embedded', 'ios'],
            }
        },
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        vcodec = info.get('vcodec')
        is_combined = bool(vcodec and vcodec != 'none')

        if is_combined:
            print(
                f"NOTE: no audio-only stream was available for this video; "
                f"downloaded combined video+audio format "
                f"'{info.get('format_id')}' instead."
            )
            # 'abr' (audio-only bitrate) is usually absent for these legacy
            # muxed formats; 'tbr' is the *combined* video+audio container
            # bitrate, not the audio bitrate alone - label it accordingly.
            bitrate = info.get('tbr') or info.get('abr') or 'N/A'
            print(f"Bitrate (combined video+audio): {bitrate}")
        else:
            bitrate = info.get('abr') or info.get('tbr') or 'N/A'
            print(f"Audio bitrate: {bitrate}")

        print(f"Title: {title}")


def get_playlist_info(url):
    """Get playlist information"""
    ydl_opts = {
        'extract_flat': True,
        'quiet': True,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)
        return info.get('entries', [])



if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('dest')
    parser.add_argument('-u', '--url')
    parser.add_argument('-r', '--remove')
    parser.add_argument('-t', '--title')
    parser.add_argument('-n', '--numbers')
    parser.add_argument('-l', '--language')

    args = parser.parse_args()
    
    dest = f'{os.getcwd()}/{args.dest}'
    if not os.path.exists(dest):
        os.makedirs(dest)

    if args.url is None:
        url = pyperclip.paste()
        print(url)
        if not url.startswith("http"):
            print("No valid URL found in clipboard.")
            exit()
        else:
            args.url = url

    # Avoid yt-dlp's "YouTube Music is not directly supported" warning
    args.url = args.url.replace("music.youtube.com", "www.youtube.com")

    if "list=" in args.url:
        tracks = get_playlist_info(args.url)
        num = 1

        if args.numbers:
            numbers = args.numbers.split(',')
            # use match from 3.12?
            start = int(numbers[0])
            num = int(numbers[1]) if len(numbers) > 1 else start + 1
            tracks = tracks[start:] if len(numbers) < 3 else tracks[start : int(numbers[2])]

        for video in tracks:
            track_title = video.get('title')
            track_url = f"https://www.youtube.com/watch?v={video.get('id')}"
            print(track_title)
            title = re.sub(r'\(.*?\)|\[.*?\]', '', track_title)  # remove (...)  and [...]
           
            if args.language:
                title = translit(title, args.language, reversed=True)
            else:
                title = anyascii(title)

            if args.remove:
                title = title.replace(args.remove, '')
                
            title = re.sub(REMOVE, '', title)
            title = re.sub(' +', '_', title.strip())
            track = num if num > 9 else f'0{num}'
            title = f"{track}_{title}"
            
            print(title)
            
            if num == 1:
                response = input("Continue? (y/n): ").lower()
                if response != 'y':
                    exit()
               
            download(track_url, title, dest)
            num += 1
    else:
        download(args.url, args.title, dest)
