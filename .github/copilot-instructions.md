# Copilot Instructions for  Documentation

## EMF to PNG Conversion

When working with EMF (Enhanced Metafile) files:

1. **Always convert EMF files to PNG** before referencing them in markdown
2. Use the following PowerShell command to convert all EMF files:

```powershell
Add-Type -AssemblyName System.Drawing
Get-ChildItem "images\*.emf" | ForEach-Object {
    $img = [System.Drawing.Image]::FromFile($_.FullName)
    $pngPath = $_.FullName -replace '\.emf$', '.png'
    $img.Save($pngPath, [System.Drawing.Imaging.ImageFormat]::Png)
    $img.Dispose()
    Write-Host "Converted: $($_.Name) -> $([System.IO.Path]::GetFileName($pngPath))"
}
```

3. Keep the original EMF files for archival purposes
4. Reference only the PNG versions in markdown files

## Diagram Preferences

When working with documentation in this workspace:

1. **Prefer Mermaid diagrams** over static images when creating new diagrams or flowcharts
2. When an EMF or image file exists, also create a corresponding Mermaid version in the `mermaid/` folder
3. Use the naming convention: `<image_name>.mermaid` for standalone files and embed in markdown with code fences

## Mermaid Diagram Standards

- Use `flowchart TB` (top-to-bottom) for block diagrams
- Use `sequenceDiagram` for protocol/communication flows
- Use `classDef` for color-coding component types:
  - `register` - blue tones
  - `logic` - orange tones
  - `interface` - green tones
  - `output` - red tones

## File Associations

| Image File | Mermaid Equivalent |
|------------|-------------------|
| `images/image_28784ba0.png` | `mermaid/image_28784ba0.mermaid` |
| `images/image_43bffa81.png` | `mermaid/image_43bffa81.mermaid` |

## Markdown Embedding

When embedding diagrams in markdown documentation:
- Include the PNG/image as the primary view for static rendering
- Add a collapsible `<details>` section below each image that references the corresponding Mermaid file from the `mermaid/` folder
- This allows users to toggle between the original image and the interactive Mermaid diagram
- Do NOT auto-generate Mermaid diagrams - only reference existing files from the `mermaid/` folder

## Example Structure

```markdown
![Diagram Description](images/diagram.png)

<details>
<summary>📊 View as Mermaid Diagram</summary>

See [mermaid/diagram.md](mermaid/diagram.md) or embed inline:

\`\`\`mermaid
flowchart TB
    A --> B
\`\`\`

</details>
```

## Workflow

1. User creates/adds an image to `images/` folder
2. When a Mermaid equivalent is needed, user creates it manually in `mermaid/` folder with matching name
3. Copilot should reference existing Mermaid files when embedding - not generate new ones
4. The collapsible section provides an alternative view without replacing the original image

---

## Pdf2Md Skill — Pre-Commit Testing

**Whenever you modify files under `.claude/skills/Pdf2Md-convert/`** (especially `pdf2md.py`), you **MUST** run the following tests before committing:

### 1. Syntax Check

```bash
python -c "import ast; ast.parse(open('.claude/skills/Pdf2Md-convert/pdf2md.py', encoding='utf-8').read()); print('Syntax OK')"
```

### 2. Unit Tests — Watermark Text Extraction

```bash
python test_watermark_extraction.py
```

This runs 7 test cases covering:
- `Tj` operator text extraction
- `TJ` operator (array with kerning) text extraction
- Mixed `Tj`/`TJ` operators
- Empty/no-text-operator blocks
- Full watermark text reconstruction
- Full PDF stream pattern matching (gray color + keywords)
- Legal note markdown formatting

**All 7 tests must pass.**

### 3. Integration Test — Real PDF Watermark Extraction

```bash
python test_watermark_integration.py
```

This tests against `input/DWC_usb3_programming_WM-17928.pdf` (a real PDF with a known Synopsys confidential watermark). It verifies:
- The watermark text is successfully extracted from the actual PDF stream
- The extracted text contains expected keywords (`confidential`, `redistribute`)

> **Note:** This test requires `PyMuPDF` (`pip install pymupdf`) and the test PDF in `input/`. If either is missing, the test self-skips with exit code 0.

### 4. Sync Copies

After tests pass, ensure the updated file is synced to **all three locations**:

| Location | Tracked by Git? |
|----------|-----------------|
| `.claude/skills/Pdf2Md-convert/pdf2md.py` | No (gitignored) |
| `skills/Pdf2Md-convert/pdf2md.py` (in `wcs-skills-hub` repo) | **Yes** |
| `.claude/skills/Pdf2Md-convert/pdf2md.py` (in `wcs-skills-hub` repo) | No (gitignored) |

### Pre-Commit Checklist

```
[ ] python -c "import ast; ..."       → Syntax OK
[ ] python test_watermark_extraction.py → All 7 tests passed
[ ] python test_watermark_integration.py → Integration test PASSED
[ ] File synced to wcs-skills-hub/skills/Pdf2Md-convert/pdf2md.py
[ ] File synced to wcs-skills-hub/.claude/skills/Pdf2Md-convert/pdf2md.py
```

**Do NOT commit if any test fails.** Fix the issue first, re-run all tests, then commit.

---

## Visio2Md Skill — Pre-Commit Testing

**Whenever you modify files under `.claude/skills/Visio2Md-image2mermaid/`** (especially `convert_visio.py`, `extract_visio_full.py`, or `image2mermaid.py`), you **MUST** run the following tests before committing:

### 1. Syntax Check

```bash
python -c "
import ast, pathlib
for f in pathlib.Path('.claude/skills/Visio2Md-image2mermaid').glob('*.py'):
    ast.parse(f.read_text(encoding='utf-8'))
    print(f'Syntax OK: {f.name}')
"
```

### 2. Unit Tests — Visio XML Extraction

```bash
python test_visio_extraction.py
```

This runs 30 test cases across 7 test groups:
- VSDX is a valid ZIP archive
- VSDX internal structure (pages.xml, page files, multiple pages)
- Page enumeration (known pages: "2025 - TxPowerMngModel final", "2025 - Remote TPC", etc.)
- Shape extraction from content pages (count, text labels)
- Connection extraction (FromSheet/ToSheet attributes)
- `extract_visio_full.py` functional test (subprocess, exit code, output validation)
- Syntax check on all Python files in the skill directory

**All 30 tests must pass.**

> **Note:** This test requires `input/TxPowerMng.vsdx` in the workspace. If the file is missing, the test self-skips with exit code 0.

### 3. Integration Test — Full Visio-to-Mermaid Conversion

```bash
python test_visio_integration.py
```

This tests the complete conversion pipeline against `input/TxPowerMng.vsdx` using the ChAI LLM API. It verifies:
- `convert_visio.py` exits with code 0
- Output files are created: `.mermaid`, `_styled.md`, `_explanation.md`
- Mermaid output contains diagram directives (`flowchart`/`graph`)
- Mermaid output contains expected shape keywords (TX Power, SAR, PHY, etc.)
- Mermaid output contains connection arrows (`-->`)
- stdout mentions shapes and connections

> **Note:** This test requires `CHAI_SDK_CLIENT_SECRET` (set in environment or `.env` file), the `chai_utilities` module from `Doc2Md-convert`, and `input/TxPowerMng.vsdx`. If any prerequisite is missing, the test self-skips with exit code 0.

### 4. Unit Tests — Visio XML Extraction (visio_for_gila)

```bash
python test_visio_gila_extraction.py
```

This runs 32 test cases across 7 test groups:
- VSDX is a valid ZIP archive
- VSDX internal structure (pages.xml, single page file)
- Page enumeration (single page: "Page-1")
- Shape extraction (62 shapes, text labels, keywords: sar, phy, power, ppag, fhss)
- Connection extraction (42 Connect elements with FromSheet/ToSheet)
- `extract_visio_full.py` functional test (produces output, page list, shapes, connectors)
- Syntax check on all Python files in the skill directory

**All 32 tests must pass.**

> **Note:** This test requires `input/visio_for_gila.vsdx` in the workspace. If the file is missing, the test self-skips with exit code 0.

### 5. Integration Test — Full Visio-to-Mermaid Conversion (visio_for_gila)

```bash
python test_visio_gila_integration.py
```

This tests the complete conversion pipeline against `input/visio_for_gila.vsdx` using the ChAI LLM API. It verifies:
- `convert_visio.py` exits with code 0
- Output files are created: `.mermaid`, `_styled.md`, `_explanation.md`
- Mermaid output contains diagram directives (`flowchart`/`graph`)
- Mermaid output contains expected shape keywords (power, sar, phy, etc.)
- Mermaid output contains connection arrows (`-->`)
- No empty labels (`[""]`) in Mermaid output
- stdout mentions shapes and connections

> **Note:** This test requires `CHAI_SDK_CLIENT_SECRET` (set in environment or `.env` file), the `chai_utilities` module from `Doc2Md-convert`, and `input/visio_for_gila.vsdx`. If any prerequisite is missing, the test self-skips with exit code 0.

### 6. Sync Copies

After tests pass, ensure updated files are synced to **all three locations**:

| Location | Tracked by Git? |
|----------|-----------------|
| `.claude/skills/Visio2Md-image2mermaid/*.py` | No (gitignored) |
| `skills/Visio2Md-image2mermaid/*.py` (in `wcs-skills-hub` repo) | **Yes** |
| `.claude/skills/Visio2Md-image2mermaid/*.py` (in `wcs-skills-hub` repo) | No (gitignored) |

### Pre-Commit Checklist

```
[ ] python -c "import ast; ..."                → All 9 .py files: Syntax OK
[ ] python test_visio_extraction.py            → All 30 tests passed (TxPowerMng)
[ ] python test_visio_integration.py           → Integration test PASSED — 10 checks (TxPowerMng)
[ ] python test_visio_gila_extraction.py       → All 32 tests passed (visio_for_gila)
[ ] python test_visio_gila_integration.py      → Integration test PASSED — 11 checks (visio_for_gila)
[ ] Files synced to wcs-skills-hub/skills/Visio2Md-image2mermaid/
[ ] Files synced to wcs-skills-hub/.claude/skills/Visio2Md-image2mermaid/
```

**Do NOT commit if any test fails.** Fix the issue first, re-run all tests, then commit.
