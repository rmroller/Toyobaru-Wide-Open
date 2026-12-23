import tarfile, traceback

src = r"D:\Downloads\Kiro WorkSpaces\Toyobaru-Wide-Open\local-files\hu-dump-2026-12-20\rootfs.tar.gz"
outp = r"D:\Downloads\Kiro WorkSpaces\Toyobaru-Wide-Open\.agents\tasks\wireless-carplay-fw-rewrite\package\_installed_ver.txt"
names = {"msoc_ver", "linux_ver", "pver", ".linux_ver_factory"}
w = open(outp, "w", encoding="utf-8")
w.write("scan start\n")
w.flush()
try:
    with tarfile.open(src, "r:gz") as t:
        while True:
            try:
                m = t.next()
            except Exception as e:
                w.write(f"[iter-exc, continuing] {e!r}\n")
                w.flush()
                continue
            if m is None:
                break
            base = m.name.rsplit("/", 1)[-1]
            if base in names and "version/linux" in m.name:
                kind = "sym->" + m.linkname if (m.issym() or m.islnk()) else ("file" if m.isfile() else str(m.type))
                line = f"{m.name}  [{kind}]"
                if m.isfile():
                    data = t.extractfile(m).read()
                    line += f" ({len(data)} B): {data.decode('utf-8','replace').strip()!r}"
                w.write(line + "\n")
                w.flush()
except Exception:
    w.write("FATAL:\n" + traceback.format_exc())
w.write("scan complete\n")
w.close()
