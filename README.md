# Comics Preview Docker

A Krita Python plugin that adds a **Comics Preview** dock panel, designed to work alongside Krita's built-in **Comics Project Management Tools (CPMT)** plugin.

## Features

- 📄 **Single-page view** — shows the current page thumbnail in the dock
- 📖 **Spread (two-page) view** — toggle a side-by-side spread layout (▣ button)
- 🔍 **Auto-follow** — when you open or switch to a page `.kra` file that belongs to a CPMT project, the dock detects the project and jumps to that page automatically
- 📂 **Manual project load** — open any `comicConfig.json` with the folder button
- **HQ mode** — load `mergedimage.png` (full composite) instead of `preview.png` (fast thumbnail); note this can be slow for large files
- ⏮◀▶⏭ **Navigation** — browse all pages without opening each file

## Installation

1. Copy `comics_preview_docker.desktop` to your Krita Python plugin directory:

   | OS | Path |
   |---|---|
   | Linux | `~/.local/share/krita/pykrita/` |
   | macOS | `~/Library/Application Support/krita/pykrita/` |
   | Windows | `%APPDATA%\krita\pykrita\` |

2. Copy the `comics_preview_docker/` **directory** to the same folder.

   The result should look like:

   ```
   pykrita/
   ├── comics_preview_docker.desktop
   └── comics_preview_docker/
       ├── __init__.py
       └── comics_preview_docker.py
   ```

3. Start Krita, open **Settings → Configure Krita → Python Plugin Manager** and enable **Comics Preview Docker**.

4. Restart Krita.

5. Enable the dock via **Settings → Dockers → Comics Preview**.

## Usage

### Automatic mode

Open any page `.kra` that is part of a CPMT project (i.e., it lives inside a folder that contains `comicConfig.json` or a subfolder thereof).  
The dock will find the config file automatically and show the corresponding page preview.

### Manual mode

Click **📂** in the dock toolbar and select your project's `comicConfig.json`.

### Spread view

Click **▣** to toggle two-page spread view.  
Even-indexed pages (0, 2, 4 …) are treated as recto (right) pages; odd-indexed pages as verso (left).

### High quality

Click **HQ** to load `mergedimage.png` — Krita's full flattened composite stored inside each `.kra` file — instead of the small `preview.png` thumbnail.  
This gives a crisper image but can be much slower for high-resolution files.

## Requirements

- Krita 5.0 or newer (PyQt5 or PyQt6)
- Comics Project Management Tools plugin (built into Krita) — needed to create the `comicConfig.json` project file

## Note ૮₍  ᴗ  ̫ ᴗ  ₎ა

Only tested on Linux with a right-to-left (manga) project.
macOS, Windows, and LTR projects are untested.

## License

GPL-3.0-or-later
