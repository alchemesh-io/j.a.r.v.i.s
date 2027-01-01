# Single entry point of CI: `make check` is the pull-request gate. The tasks live in scripts/tasks.py,
# which `make.ps1` launches too, so every OS runs the same commands.
UV ?= uv
.PHONY: bootstrap governance test unit cov lint fmt security check scan clean

# Spelled out, not held in a variable: the self-scan reads target names from this line.
bootstrap governance test unit cov lint fmt security check scan clean:
	UV=$(UV) $(UV) run --no-project --isolated python scripts/tasks.py $@
