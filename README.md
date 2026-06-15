# Windows Spotlight Downloader

Downloads Windows Spotlight wallpapers from https://windows10spotlight.com/.

## Features

- Downloads all available Spotlight images.
- Saves image metadata (ID, tags, description, filename) to a CSV file.
- Resumable downloads using a state file.
- Automatically detects and downloads newly added images.

## Output

- `images/` — downloaded wallpapers
- `metadata.csv` — image metadata
- `state.json` — download progress and resume information