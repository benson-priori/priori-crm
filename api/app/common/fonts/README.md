# PDF fonts

Drop the Poppins TrueType files in **this directory**:

```
api/app/common/fonts/Poppins-Regular.ttf
api/app/common/fonts/Poppins-Bold.ttf
```

Exactly those two filenames. `app/common/pdf.py` looks for them at import and
registers them automatically — there is no code change and no restart flag.
Until both are present it logs one INFO line and renders every document in
Helvetica, so a missing font degrades the look and never breaks invoicing.

Verify after adding them:

```bash
cd api
python -c "from app.common.pdf import _FONT_REGULAR; print(_FONT_REGULAR)"
# Poppins   -> registered
# Helvetica -> still falling back; check the filenames above
```

## Where to get them

Poppins is a Google Font under the SIL Open Font License 1.1, which permits
redistribution inside this repository. Download from
<https://fonts.google.com/specimen/Poppins> ("Get font" → the zip contains the
static TTFs) and copy the two files above out of it.

Add `OFL.txt` from the same zip alongside them — the licence requires the
copyright and permission notice travel with the font files.

## Why the files are committed rather than fetched

The SPA loads Poppins from the Google Fonts CDN, which works in a browser but
not in ReportLab: PDF generation runs server-side and embeds the glyphs into
the document. The production droplet installs no fonts either
(`deploy/droplet_rebuild.sh` deliberately keeps the package set minimal), so
the repository is the only place the renderer can reliably find them.

Committing them also pins the exact version, so a document generated today and
the same document regenerated next year lay out identically — which matters for
financial records that get reissued.

## If you add more weights

Register the face in `_register_brand_fonts()` in `app/common/pdf.py` and
reference it through a module-level constant. Nothing in that module names a
font directly; every style points at `_FONT_REGULAR` or `_FONT_BOLD`, which is
what keeps the documents consistent.
