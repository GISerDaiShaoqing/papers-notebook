# Dai_PNS · Paper Note Studio

Dai_PNS (Paper Note Studio) is a cross-platform workspace for reading papers and maintaining the research notes in this repository. It includes a publisher DOI shortcut, a local PDF reader with copy/paste and highlight annotations, and a configurable AI drawer for selected-text translation and paper reading.

## Development

Python 3.10 or newer is required. From this directory:

```bash
python -m pip install -e ".[build]"
python -m papernote run --root ..
```

On Windows, the Miniconda interpreter can create the local environment and build `Dai_PNS.exe`:

```powershell
D:\Users\DELL\miniconda3\python.exe -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[build]"
.\build_exe.ps1
```

The packaged desktop application is `app/dist/Dai_PNS.exe`. The `app/.venv/Scripts/papernote.exe` file is a command-line entry point that expects a subcommand such as `run`; it is not the desktop launcher and closes after printing usage when double-clicked without arguments.

The app detects the repository when launched from the checkout. If it cannot find it, it asks the user to select the repository folder. PDF highlights are saved to a separate copy; the source PDF is left unchanged.

## AI settings

The assistant accepts OpenAI-compatible chat completion endpoints, including OpenAI, DeepSeek, Qwen, Kimi, GLM, and local Ollama services. Configure the base URL, model, and API key in the AI drawer. API keys are stored through the operating system's credential store when available. Text is sent only after the user starts a translation, paper-reading, or chat request.

Long PDFs are read in page-labelled sections and summarized into a Chinese draft following the six sections of the five reference notes. Full reading and filling empty sections both offer a review dialog. Click a page number to inspect its extracted text, then accept individual sections into the editor. Existing text and reviewed notes are protected. Reading a figure sends only the selected image and requires a vision-capable model.

For [Magpie](https://github.com/yetone/magpie/blob/main/docs/integrating.md), start its local gateway, configure a provider there, then choose Magpie in the AI settings. The preset reads the port in the local Magpie settings, defaulting to `http://127.0.0.1:3425/v1`. It checks `/api/hello`, loads the chat catalogue from `/v1/models` and sends the selected ID unchanged to `/v1/chat/completions`. The local app identifier is `magpie-dai-pns`. Upstream provider keys stay in Magpie.

While a model request is active, click 停止生成 in the assistant or press Esc in the main window. This aborts the active HTTP reply and cancels all remaining PDF chunks and synthesis. A cancelled chat prompt returns to the input field. Closing the assistant hides it while the request continues. Changing papers or exiting cancels the request.

## Reading and publishing

Add a DOI, import a local PDF or enter the title manually. The importer looks for a DOI in PDF metadata and on the first page, then requests bibliographic data from Crossref. Confirm the title and category before creating a note. Search the library by text and status. Select PDF text to insert a quote with a page number, or drag a rectangle and choose 截图 to insert a figure. The file menu lets you replace or unlink a PDF.

The app stores per-machine PDF paths and reading positions in QSettings. After an edit to a file, an idle timer writes a recovery copy under the local application data directory. Saving checks for external edits and refreshes the public index. The site includes reviewed notes unless `publish: false` is set. Only referenced images are copied. Any files committed to the public repository are still visible there.

## Cross-platform builds

Build on the current operating system with `python build.py`. GitHub Actions builds Windows x64, macOS Apple Silicon, and Linux x64 artifacts on their respective native runners. A pushed tag matching `v<__version__>` publishes all three binaries on GitHub Releases. Manual branch builds produce workflow artifacts only.

