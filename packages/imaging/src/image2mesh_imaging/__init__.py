"""Image preflight: format sniffing, safe decoding, normalisation and QA metrics.

Pure functions over files. No network, database or secrets. The control plane runs
``python -I -m image2mesh_imaging.sandbox`` in a subprocess with resource limits rather than
decoding untrusted images in its own process (PRD §12, D-36).
"""

__version__ = "0.1.0"
