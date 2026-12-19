# Reproducing the Pango Win32 glyph mismatch

This standalone Python test loads the installed Pango, HarfBuzz and Cairo DLLs. It needs no GTK, BleachBit, third-party Python packages or registry changes. Run on Windows with Segoe UI and Python 3.9 or later matching the DLL architecture. Only point the test at a trusted build.

## Build both configurations

Use two separate vcpkg installations. Start with [the original port](https://github.com/microsoft/vcpkg/tree/27c5bb0a5135fc82649f2634cf0488342fd3b058/ports/pango) in one and [the updated port](https://github.com/az0/vcpkg/tree/a95d846368bd8f08a98790867b60bfa80c116efc/ports/pango) in the other. From each checkout, run the following in PowerShell.

```powershell
.\bootstrap-vcpkg.bat -disableMetrics
.\vcpkg.exe install pango:x64-windows-release --host-triplet=x64-windows-release
```

Check that the original installation has HarfBuzz without the `directwrite` feature. A different port may already have enabled it in an existing installation. In a Visual Studio developer shell, use `dumpbin /imports installed\x64-windows-release\bin\pangowin32-1.0-0.dll | Select-String hb_directwrite_face_create` to check whether Pango uses the DirectWrite API.

## Run the test

Save [font_probe.py](font_probe.py) in a new folder. In that folder, download the samples from their upstream releases. The script checks the SHA-256 of each sample before using it.

```powershell
Invoke-WebRequest 'https://raw.githubusercontent.com/source-foundry/Hack/v3.003/build/ttf/Hack-Regular.ttf' -OutFile hack.ttf
Invoke-WebRequest 'https://raw.githubusercontent.com/ryanoasis/nerd-fonts/v3.4.0/patched-fonts/FiraCode/Regular/FiraCodeNerdFont-Regular.ttf' -OutFile fira-v3.4.0.ttf

foreach ($variant in 'before', 'after') {
    # Adjust these checkout paths for your machine.
    $bin = "C:\src\$variant\installed\x64-windows-release\bin"
    py -3 font_probe.py $bin win32 --png "$variant-normal.png"
    py -3 font_probe.py $bin win32 --demo hack --png "$variant-hack.png"
    py -3 font_probe.py $bin win32 --demo fira --png "$variant-fira.png"
}
Get-FileHash *.png
```

Each demo changes the family name and some font selection metadata in an in-memory copy of a sample. It registers that copy with GDI using `AddFontMemResourceEx` for the lifetime of one process. The character map stays intact. This simulates the two APIs resolving the same font request differently. If the original HarfBuzz PostScript name stays `SegoeUI`, the collision did not reproduce on your machine.

For each requested Pango font, the test compares `hb_font_get_nominal_glyph` with `cairo_scaled_font_text_to_glyphs` for 22 individual characters at 9 pt. It separately renders a Pango layout at 15 pt. The three rows are Segoe UI, Segoe UI Bold and Arial.

## Results

The comparison used MSVC 14.44 on Windows 11 x64, Pango 1.58.0, HarfBuzz 15.1.0#1 and Cairo 1.18.6. Both builds reused the same installed prerequisites, including GLib 2.88.0. Pango, HarfBuzz and Cairo were built from the vcpkg ports.

The first row is the affected one. The other two rows are controls. Each glyph ID pair below gives HarfBuzz first and Cairo second for the digit `0`.

| Test | Original port | Updated port |
| --- | --- | --- |
| No private font | [19 / 19](before-normal.txt) | [19 / 19](after-normal.txt) |
| Hack | [555 / 19](before-hack.txt) | [19 / 19](after-hack.txt) |
| Fira Code NF | [20 / 19](before-fira.txt) | [19 / 19](after-fira.txt) |

### Original port with Hack

![Incorrect glyphs with Hack](before-hack.png)

### Original port with Fira Code NF

![Incorrect glyphs with Fira Code NF](before-fira.png)

### Updated port with Hack

![Correct glyphs with Hack](after-hack.png)

[Updated Fira Code NF](after-fira.png) and the controls [before](before-normal.png) and [after](after-normal.png) produced byte-identical PNGs on the test machine. Compare hashes within a single environment, as fonts and rasterization can vary between machines.
