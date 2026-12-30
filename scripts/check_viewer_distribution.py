"""Structural exclusions for a future Widgets-only binary staging directory.

A passing structural scan is NOT legal clearance: source delivery, native
linking, EULA and platform-binary review remain separate release requirements.
"""
import argparse
import json
import re
from pathlib import Path

GPL_QT_COMPONENTS = ("qtlottie", "qt6lottie", "qtqmlcompiler", "qt6qmlcompiler",
                     "qtquicktimeline", "qt6quicktimeline", "qtvirtualkeyboard", "qt6virtualkeyboard")
GPL_QT_PLUGINS = ("qlottievectorimage", "qtvirtualkeyboardplugin",
                  "virtualkeyboardplugin", "qtquicktimelineplugin",
                  "qtquicktimelineblendtreesplugin")


def scan_distribution(root):
    root = Path(root)
    findings = []
    for path in root.rglob("*"):
        relative = path.relative_to(root)
        parts = [part.casefold() for part in relative.parts]
        filename = parts[-1]
        if "isoschematron" in parts or filename in ("rng2schtrn.xsl", "xsd2schtrn.xsl"):
            findings.append({"path": relative.as_posix(), "issue": "Excluded lxml ISO Schematron resource/subpackage"})
            continue
        # Qt libraries can be frameworks, DLLs, or versioned Unix/shared bindings.
        native = (filename.endswith((".dll", ".dylib", ".framework", ".pyd"))
                  or re.search(r"\.so(?:\.\d+)*$", filename) is not None)
        normalized = filename[3:] if filename.startswith("lib") else filename
        excluded_native = (any(normalized.startswith(component + ".")
                               for component in GPL_QT_COMPONENTS + GPL_QT_PLUGINS)
                           or normalized.startswith("qtvkb"))
        if native and excluded_native:
            findings.append({"path": relative.as_posix(), "issue": "Unused GPL Qt component excluded by the proprietary Widgets distribution profile"})
        elif any("virtualkeyboard" in part for part in parts) and (native or filename.endswith((".qml", ".js", ".qmltypes"))):
            findings.append({"path": relative.as_posix(), "issue": "Unused GPL VirtualKeyboard QML/native payload"})
    return {"root": str(root.resolve()), "structural_exclusions_pass": not findings,
            "licensing_clearance": "NOT_ASSESSED",
            "remaining_review": ["Exact Qt/native dependency closure and source/build material",
                                 "lxml static LGPL iconv relinking or compliant replacement build",
                                 "MPL/EPL covered-source delivery, notices, commercial terms",
                                 "LGPL replacement rights/EULA and runtime/font notices"],
            "findings": findings}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    if not args.directory.is_dir():
        parser.error("directory must exist")
    report = scan_distribution(args.directory)
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report["structural_exclusions_pass"] else 1)


if __name__ == "__main__":
    main()
