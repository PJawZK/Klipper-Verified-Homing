# Artsy native install preflight timeout

- Done: Replaced whole staged-tree copy with a local pinned checkout and added named subprocess timeout diagnostics. The report failed before service or config changes were armed.
- Next: Retry the same attended stationary cutover with the corrected pinned worker.
- Context: The original timeout report did not identify the operation. Neither installation nor motion was attempted from this workspace.
