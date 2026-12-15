# Repository scripts

Maintenance scripts should be safe to run repeatedly and produce a reviewable diff before changing paper notes.

- `prepare_site.py` generates the MkDocs source tree from reviewed, publishable notes, their referenced images and `website/`. The MkDocs hook in that script generates navigation using the same category list and publication rule. Run preparation again after changing notes or pictures.
- `serve_site.ps1` prepares and opens a local preview at `http://127.0.0.1:8000`.

