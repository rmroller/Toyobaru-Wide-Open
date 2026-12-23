"""List firmware units, HMI views and QNX launch components alongside VM observations."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
import re
import tarfile


def report(archive, qnx):
    with tarfile.open(archive) as tar:
        def lines(name):
            with tar.extractfile("./" + name) as source:
                return source.read().decode("utf-8").splitlines()

        installed = dict(line.split()[:2] for line in lines("unit-files.txt") if line.strip())
        loaded = {}
        for line in lines("units.txt"):
            fields = line.lstrip("● ").split()
            if len(fields) >= 4:
                loaded[fields[0]] = tuple(fields[1:4])
        views = sorted(Path(p).name for p in lines("hmi-swfs.txt") if Path(p).name.startswith("VIEW_MODE_"))
        home_captured = ("./home-screen.txt" in tar.getnames()
                         and "Factory home grid captured" in lines("home-screen.txt"))
    states = Counter(row[1] for row in loaded.values())
    rows = ["# GR86 firmware inventory", "",
            f"The guest reported {len(installed)} service unit files and {len(loaded)} loaded service units. "
            + ", ".join(f"{count} {state}" for state, count in sorted(states.items())) + ".",
            "", "## Linux services", "",
            "| Unit | Install state | Load state | Active state | Substate |", "|---|---|---|---|---|"]
    for name in sorted(installed.keys() | loaded.keys()):
        load, active, substate = loaded.get(name, ("unobserved", "", ""))
        rows.append(f"| `{name}` | {installed.get(name, '')} | {load} | {active} | {substate} |")
    rows += ["", "## HMI views", "", f"The running firmware filesystem contains {len(views)} view SWFs.", ""]
    if home_captured:
        rows += ["The captured AIRPlayer surface contains the factory Home grid.", ""]
    rows.extend("- `" + name + "`" for name in views)
    if qnx:
        components = defaultdict(set)
        configs = sorted(qnx.rglob("slm-config*.xml"))
        if not configs:
            raise ValueError(f"No SLM component configurations under {qnx}")
        for config in configs:
            xml = re.sub(r"<!--.*?-->", "", config.read_text(encoding="utf-8"), flags=re.S)
            for name in re.findall(r"""<SLM:component\s+name=["']([^"']+)["']""", xml):
                components[name].add(config.relative_to(qnx).as_posix())
        rows += ["", "## QNX components", "",
                 f"The {len(configs)} supplied SLM configurations name {len(components)} distinct components. "
                 "Their runtime state is unverified.", "",
                 "| Component | SLM configuration |", "|---|---|"]
        for name, paths in sorted(components.items()):
            rows.append(f"| `{name}` | " + ", ".join(f"`{p}`" for p in sorted(paths)) + " |")
    return "\n".join(rows) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--qnx-root", type=Path, help="root of extracted QNX filesystems")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    content = report(args.archive, args.qnx_root)
    if args.output:
        args.output.write_text(content, encoding="utf-8")
    else:
        print(content, end="")
