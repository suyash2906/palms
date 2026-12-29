"""PALMS: control your computer with your hands, head and eyes. Free, and local only."""

import os

# numpy sets aside 750 MB to calculate on many threads at once. PALMS never does with it.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
# Without this, OpenCV can spend many seconds on Windows trying out converters for a camera.
os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")
