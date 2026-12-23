# Tools

| Category | Tool and purpose |
|---|---|
| Firmware containers | [Package reader and component carver](firmware/container/parsepkg.py) · [Component CRC and hash verification](firmware/container/verify.py) · [Release catalog generator](firmware/catalog/gr86_catalog.py) |
| Filesystems | [Read a QNX6 tree](firmware/qnx/qnx6.py) · [List or extract a QNX IFS](firmware/qnx/dumpifs.py) · [Linux image utilities](firmware/linux/) |
| Symbols | [Extract dynamic symbols](firmware/symbols/symextract.py) · [Generate the subsystem catalog](firmware/symbols/catgen.py) |
| Diagnostics | [Parse DLT storage records](diagnostics/dlt/dlt_parser.py) · [Event catalog and field observations](../research/diagnostics/README.md) |
| Graphics | [Decode an ATF atlas](graphics/texture-atlas/atf_decode.py) · [Encode an atlas](graphics/texture-atlas/atf_encode.py) · [Decode MIDDraw textures](graphics/cluster-textures/extract_textures.py) |
| App development | [AIR template and synthetic viewer](app-development/air-template/README.md) · [Engine data visualizer and simulator](app-development/engine-data-visualizer/README.md) |

The release catalog generator takes the four US ZIPs and their checksum manifest. This local workspace contains the v14 ZIP and the existing four-release inventory. The Linux and QNX inspection scripts that have default inputs use `local-data/firmware/us/a14/`. The app examples document their compiler and SDK prerequisites. ATF workflows use Pillow, texture2ddecoder and etcpak.

## Offline checks

From the repository root, run the fixture suites for the parser and atlas codecs.

```powershell
python -B -m unittest discover -s tools/diagnostics/dlt
python -B -m unittest discover -s tools/graphics/texture-atlas
```
