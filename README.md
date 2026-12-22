# Reprint

Reprint turns a video or a folder of image frames into 16mm film strips, 35mm film strips or numbered grids. It writes a multipage PDF or one TIFF per page.

Print at **100% / actual size** with page fitting disabled. The film sheets use the V3 template from the original scripts. No Adobe software is required.

## Film templates

Open **Print guide** in Reprint to download either PDF offline.

Download the [Regular 16mm guide](site/templates/direct-anim-16mm_v3.pdf) or [35mm 4-perf guide](site/templates/direct-anim-35mm-4perf_v3.pdf) to position clear film leader. Print the guide separately on US Letter at actual size. Check alignment with one test sheet before printing a batch.

## Install Reprint

Reprint opens in your default browser and processes video on your computer. The desktop installers include Python and the video tools. You don't need to open a terminal to use the app.

Download Reprint from [the project website](https://laserprint-reprint.artificial-images.com/) or [GitHub Releases](https://github.com/dvschultz/reprint/releases/latest). Follow the [Mac](#install-on-a-mac) or [Windows](#install-on-windows) steps below. You can also [run from source](#run-from-source).

### Install on a Mac

Choose **About This Mac** from the Apple menu to see your chip or processor.

- **Apple silicon** (M1 or newer), macOS 14 or later — download [Reprint.dmg](https://github.com/dvschultz/reprint/releases/latest/download/Reprint.dmg).
- **Intel** — download [Reprint-Intel.dmg](https://github.com/dvschultz/reprint/releases/latest/download/Reprint-Intel.dmg). This build targets macOS 12 Monterey or later. So far it has been tested under Rosetta only.

1. Double-click the downloaded disk image.
2. Drag **Reprint** onto the **Applications** folder in the window that opens.
3. Eject the Reprint disk image, then open **Reprint** from **Applications**.

Click the Reprint icon in the Dock to reopen the browser tab. To stop the app, choose **Quit** from its Dock menu.

### Install on Windows

Download [Reprint-Setup.exe](https://github.com/dvschultz/reprint/releases/latest/download/Reprint-Setup.exe) for Windows 11 on x64 PCs. The v0.1.0 installer is unsigned, so Windows may display an unknown publisher warning.

1. If you received a ZIP containing the installer, right-click it and choose **Extract All**.
2. Double-click **Reprint-Setup.exe**. If Windows hides file extensions, look for **Reprint-Setup** with the type **Application**.
3. Keep the suggested folder and click **Next**, then **Install**. Setup installs Reprint for your Windows account.
4. Leave **Open Reprint** checked and click **Finish**. You can also launch **Reprint** from the Start menu.

Open Reprint again from Start to return to the same session. To stop it, right-click the Reprint icon near the clock and choose **Quit Reprint**. Look under **Show hidden icons** if you don't see it.

### Check your installation

1. Click **Try the sample** or **Use sample**. The ten-second clip should fill one sheet with 300 frames using the default 16mm layout.
2. Leave **Save to** blank and click **Export PDF**.
3. Click **Show in Finder** or **Show in File Explorer**. If the folder opens behind your browser on Windows, click the flashing folder icon on the taskbar.
4. Open `sheets.pdf` in the new folder under **Movies** on Mac or **Videos** on Windows. You should see ten strips of 30 frames each.

Closing the browser tab leaves Reprint running. If the page doesn't open, use **Open Reprint in Browser** in the Mac app menu or the Windows tray menu. Wait for exports to finish before quitting.

## Run from source

Download and extract the repository with **Code → Download ZIP**, or clone it with Git. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and FFmpeg, which includes ffprobe.

On **Mac**, open Terminal and use Homebrew.

```sh
brew install uv ffmpeg
```

On **Windows**, open PowerShell and use WinGet.

```powershell
winget install --id astral-sh.uv --exact
winget install --id Gyan.FFmpeg.Essentials --exact
```

Open a new terminal in the extracted folder containing `app.py` and `uv.lock`. Run the following command on either platform.

```sh
uv run --locked app.py
```

The first run downloads dependencies and opens [Reprint on this computer](http://127.0.0.1:8765/). Keep the terminal open while working. Press **Control-C** there to stop the server and cancel an active export. If the port is busy, run `uv run --locked app.py --port 0` and use the address printed in the terminal. Add `--no-open` to skip opening a browser.

On Mac, you can also double-click **Reprint.command** after installing the dependencies. It picks an available port automatically.

To build an installer, see the [Mac disk image guide](macos/README.md) or the [Windows installer guide](windows/README.md).

## Make a print

1. Drop a video in the app, use the folder button or paste an absolute path.
2. Drag the playhead and use **Set in** and **Set out**, or enter frame numbers. Both ends are included. **Every Nth** at 1 keeps all frames. At 3 with In set to 11, Reprint takes frames 11, 14, 17 and so on. Leave Out blank to include the rest of the clip. The app uses the first video stream, skipping cover art and audio.
3. Choose a layout. Click any cell to see the original beside its print orientation, compare fits and check crop guides. Type a sheet number to jump or use the double arrows to go to the ends. **Margins** overlays the printer boundary. Preview thumbnails load for the visible sheet, up to 1,200 per page for very dense custom grids. Counts and page positions may be estimates until extraction finishes. The strip is a sampled overview.
4. Choose **Save to** or leave it blank. Dropped videos and the sample default to a new folder in **Movies** on Mac or **Videos** on Windows. For videos opened by path or picker, the new folder goes beside the source. **Keep extracted PNGs** adds a `frames/` subfolder in chronological order. The Brother check is on by default.
5. Click **Export**. The app handles one export at a time. You can refresh the tab while it runs. When it finishes, use **Show in Finder** or **Show in File Explorer** to open the result.

**Presets** saves named layouts, frame intervals, format and printer options in `~/Library/Application Support/Reprint/presets.json` on Mac or `%LOCALAPPDATA%\Reprint\presets.json` on Windows. Your source, trim range and destination stay separate. The size and time estimates are approximate. They vary with image complexity, codec, drive and computer speed.

By default, PDF keeps the original pixel dimensions. Reprint reuses compressed data from compatible RGB frames generated by FFmpeg. This can make the PDF larger. For smaller files, **Optimize for Brother** scales oversized frames down for roughly 600 PPI at the selected fit, accounting for the crop. It also sets TIFFs to 600 DPI. The kept PNGs always retain the original resolution. Print a proof to compare detail before selecting this option for an entire project.

The browser hides the original path of a dropped video. Reprint keeps a temporary local copy until you clear it, replace it or stop the server. The server holds one dropped video across all tabs. Use the folder button or paste a path to skip this copy for large videos.

Allow disk space for the entire separated PNG sequence plus the print files on the destination drive. Reprint checks free space as it works and stops below 1 GiB. Cancelling or encountering an error removes the job's temporary files. No print job is sent.

## Command line for image folders

Run from the repository root with uv. Replace `/path/to/frames` with your folder.

```sh
uv run reprint.py 16mm /path/to/frames -o regular.pdf
uv run reprint.py 35mm /path/to/frames --perf 3 --fit crop --format tiff --dpi 600 -o strips
uv run reprint.py grid /path/to/frames --preset 11x8.5-4x5 -o grid.pdf
```

Any mode writes one PDF by default. It embeds the original JPEG bytes, losslessly compresses PNG and TIFF samples at native resolution, and retains embedded ICC profiles. For TIFF, use `--format tiff` and give `-o` a directory without existing `page-*.tif` files. Pages are white-backed sRGB files named `page-0001.tif` onward, with resolution metadata (default 600 DPI). Use a separate output directory. A successful PDF run replaces the named output file.

## Brother HL-L3210CW

```sh
uv run reprint.py 16mm /path/to/frames --printer hl-l3210cw -o film.pdf
```

Add `--printer hl-l3210cw` to any mode. It checks the actual frame positions, paper dimensions and lowest source pixels per inch (PPI) while writing the file. Warnings leave the layout and requested TIFF DPI unchanged. For standard sizes the PDF also asks compatible viewers to select paper by page size. The command never sends a print job or changes the printer queue.

Use **AirPrint, Color, 600 DPI, actual size**. Match the paper size and turn off page fitting. Prefer PDF for fractional placement. For TIFF the default 600 DPI matches the AirPrint raster resolution. [Brother lists 600 × 600 DPI and a 2400 × 600 quality mode](https://support.brother.com/g/b/spec.aspx?c=us&lang=en&prod=hll3210cw_us_eu_as). A higher TIFF DPI cannot add detail to a low-resolution source.

This offline check uses a 4.32 mm margin on each edge and a 3–8.5 × 5–14 inch feed range from the macOS AirPrint driver. [Brother specifies 4.23 mm for Letter, A4 and Legal](https://support.brother.com/g/s/id/htmldoc/printer/cv_hll3210cw/uke/html/GUID-1BBF837B-7708-4FCB-8F03-EBC668571B9F_25.html). The driver margin is slightly more conservative. Check a single printed sheet against the physical template before a long run.

Two full grids need attention. With `8x8-4x4`, use `--left 44 --top 44` if you can move the grid 2 pt up and left. With `8x11-5x3`, use `11x8-5x3` if landscape paper is acceptable. Both adjustments preserve frame size.

## Layouts

Files are sorted naturally by name. Hidden files, subfolders and unsupported extensions are skipped. One file supplies one frame. Source orientation is applied before placement. Film modes take PNGs, start at the last frame and fill down each column. Mirroring horizontally and rotating 180° flips top and bottom while preserving left and right.

Both film modes offer three **Frame fit** options in the preview, PDF and TIFF.

| Fit | CLI | Placement |
| --- | --- | --- |
| Stretch (default) | `--fit stretch` | Resize to the cell width and height, which can distort the image. |
| Pad | `--fit pad` | Preserve proportions at full width and center vertically. Tall frames can overlap, triggering a warning. |
| Crop | `--fit crop` | Fill the cell proportionally and trim equal amounts from the sides or from the top and bottom. |

- **16mm** defaults to `--frames-per-column 30 --film regular`. Use `--film super` for Super 16.
- **35mm** defaults to `--perf 4` (12 rows). Use `--perf 3` for 16 rows.
- **Grid** takes PNG, JPEG and TIFF, filling across each row in forward order. Run `uv run reprint.py grid --help` for all 14 presets. Names give page width × height in inches, then columns × rows. The active JSX layout is `11x8.5-4x5`. Override any preset with `--rows`, `--columns`, `--left`, `--top`, `--item-width`, `--item-height`, `--page-width`, `--page-height` or `--start-count`. Dimensions and offsets are points (72 per inch). Numbering starts at 1. The 24 pt text frame starts 20 pt from the left and 30 pt from the top. The JSX leaves the font unspecified. PDF uses Helvetica and TIFF uses Arial or Pillow's fallback.

### Labels that differ from the measurements

The [original grid measurements](fixtures/grid.csv) take precedence over the labels in the Illustrator script. Off-page content is clipped at the sheet edge, with a warning.

| JSX line | Label | Actual preset |
| --- | --- | --- |
| 3 | 8.5 × 11 portrait | `8x11-2x5` |
| 28 | 8.5 × 11 landscape | `11x8-5x3` |
| 93 | 11 × 8.5 “vertical” | `11x8.5-3x4` landscape |
| 119 | 8.5 × 8.5 | `8x8-4x4` |
| 132 | 8.5 × 11 portrait | `8x11-5x3` |

Line 132 keeps line 28's placements on a portrait page. The right edge is 719.6 pt on a 576 pt page. Column four is partly clipped and column five is entirely outside the page.

## Check a print

```sh
uv run generate_frames.py sample-frames
uv run reprint.py 16mm sample-frames -o sample.pdf
uv run pytest -q -s
node --test test_preview.cjs
```

The generator writes 301 numbered PNGs to a new or empty folder. Use `--count 49` for two 4-perf pages or `--count 21` for two default grid pages. Tests require Poppler's `pdftoppm` on PATH. They check PDF coordinates and measure visible borders, order, orientation and page breaks at 600 DPI against the JSX values.

The preview tests use Node.js to check that loading thumbnails keeps the selected frame in place. Artists don't need Node.js to run Reprint.

## Deploy the landing page

The Vercel project serves `site/`. Its [download redirects](site/vercel.json) point to the latest GitHub release. Keep the three installer filenames unchanged when publishing new releases. For page edits, deploy the `site/` directory from the repository root.

```sh
vercel deploy site --prod --project laserprint-reprint --scope derrick-8841s-projects
```

### Preview with local installers

From a Git checkout of the release commit, put the matching [Mac installers](macos/README.md) (`Reprint.dmg` and `Reprint-Intel.dmg`) and [Windows installer](windows/README.md) (`Reprint-Setup.exe`) in `dist/`. Run these commands from the repository root to stage and preview the site locally.

```sh
uv run --locked stage_site.py
uv run --locked python -m http.server 8766 --bind 127.0.0.1 --directory build/site
```

Open [the local preview](http://127.0.0.1:8766/). The script gets the page, PDF templates and source ZIP from Git `HEAD`, copies the installers and checks local file links before replacing `build/site/`. Commit page edits before staging again.

## License

Reprint’s code is available under the [MIT License](LICENSE). The featured films, sample video and PDF templates are excluded from this license. Third-party software retains its own licenses.
