#!/usr/bin/env python3

import os
import re
import argparse
import pyperclip
import time
from pytubefix import Playlist, YouTube
from pytubefix.helpers import reset_cache
from transliterate import translit
from anyascii import anyascii

REMOVE = r"[\\/\'\"_\.,:!;()…]"


def download(url, title, dest):
    attempt = 0
    while True:
        attempt += 1
        try:
            yt = YouTube(url)
            stream = yt.streams.filter(only_audio=True).order_by('abr').desc().first()
            if stream:
                print(f"Audio bitrate: {stream.abr}")
                print(f"Title: {title}")
                stream.download(dest, filename=f"{title}.{stream.subtype}")
            else:
                print(f"No audio stream found for: {title}")
            return
        except Exception as e:
            print(f"Attempt {attempt} failed: {e}. Retrying in {DELAY} sec...")
            time.sleep(DELAY)
    

def get_playlist_info(url):
    """Get playlist information"""
    playlist = Playlist(url)
    return list(playlist.videos)



if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('dest')
    parser.add_argument('-u', '--url')
    parser.add_argument('-r', '--remove')
    parser.add_argument('-t', '--title')
    parser.add_argument('-n', '--numbers')
    parser.add_argument('-l', '--language')
    parser.add_argument('-k', '--keep-parens', action='store_true',
                        help='keep text inside (...) and join it to the title with _')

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
            track_title = video.title
            track_url = video.watch_url
            print(track_title)
            if args.keep_parens:
                title = re.sub(r'\[.*?\]', '', track_title)  # remove [...] only
                title = re.sub(r'\((.*?)\)', r' \1 ', title)  # unwrap (...), keep contents
            else:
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


