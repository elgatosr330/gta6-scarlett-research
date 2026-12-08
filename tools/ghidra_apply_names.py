# GhidraScript (Jython) — apply the public named-symbols registry to your project.
#
# Usage:
#   1. Load game_scarlett_master.exe v1.0.2.1 at its default image base 0x140000000.
#   2. Window > Script Manager > double-click this script (tools/ghidra_apply_names.py).
#   3. Pick docs/decompilation/named-symbols.tsv when prompted.
#
# Headless:
#   analyzeHeadless <image> <langspec> -postScript ghidra_apply_names.py \
#       -scriptArgs /path/to/named-symbols.tsv
#
# What it does, per TSV row (address, name, kind):
#   fn     -> rename the function at that address, or create one if absent
#   global -> add a user-defined label at that address
# Existing names are only overwritten when they look like Ghidra defaults
# (FUN_*/DAT_*); anything else is left alone so local work is never clobbered.

from ghidra.app.script import GhidraScript
from ghidra.program.model.symbol import SourceType


def looks_default(name):
    return name.startswith("FUN_") or name.startswith("DAT_")


class ApplyNames(GhidraScript):
    def run(self):
        if self.getScriptArgs():
            path = self.getScriptArg(0)
        else:
            path = self.askFile("Select named-symbols.tsv", "named-symbols.tsv").getAbsolutePath()

        fm = currentProgram.getFunctionManager()
        symtable = currentProgram.getSymbolTable()
        applied, renamed, created, labeled, skipped = 0, 0, 0, 0, 0

        with open(path) as f:
            next(f)  # header line
            for line in f:
                parts = line.rstrip("\n").split("\t")
                if len(parts) < 3:
                    continue
                addr_hex, name, kind = parts[0], parts[1], parts[2]
                try:
                    addr = toAddr(addr_hex)
                    if kind == "fn":
                        func = fm.getFunctionAt(addr)
                        if func is None:
                            func = fm.createFunction(addr, name)
                            created += 1
                        elif looks_default(func.getName()):
                            func.setName(name, SourceType.USER_DEFINED)
                            renamed += 1
                        else:
                            skipped += 1  # keep the contributor's own name
                    else:  # global
                        existing = symtable.getPrimarySymbol(addr)
                        if existing is None or looks_default(existing.getName()):
                            symtable.createLabel(addr, name, True, SourceType.USER_DEFINED)
                            labeled += 1
                        else:
                            skipped += 1
                    applied += 1
                except Exception as e:
                    print("skip %s (%s): %s" % (addr_hex, name, e))

        print("done: %d rows -> %d renamed, %d created, %d labeled, %d kept-local"
              % (applied, renamed, created, labeled, skipped))


ApplyNames().run()
