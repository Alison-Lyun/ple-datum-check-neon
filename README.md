# Datum Neon
Adapted from the Apache 2.0 [official Hermes starter](https://github.com/google-research/ple/tree/5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2/sample_submissions/hermes-opus).
The model target is Gemini 4 Neon. No sponsored model run is claimed.
A file audit runs in the task container. It only checks candidate output paths from the live instruction. A missing or malformed file can trigger one fresh session using the original workspace and the remaining task budget. The check cannot determine engineering correctness. Set DATUM_AUDIT=off to restore the starter query and single pass.

For explicit input paths, the task container can read bounded samples of tabular data, sheet dimensions, PDF metadata and DXF layers. A decimal sum of full numeric columns is provided only for small rectangular tables that pass basic screening. The header and subtotal heuristics cannot establish engineering meaning. Check revisions, mixed units, rows and scope independently. Set DATUM_PREVIEW=off to disable this step.
