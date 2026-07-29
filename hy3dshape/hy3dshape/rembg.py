# Hunyuan 3D is licensed under the TENCENT HUNYUAN NON-COMMERCIAL LICENSE AGREEMENT
# except for the third-party components listed below.
# Hunyuan 3D does not impose any additional limitations beyond what is outlined
# in the repsective licenses of these third-party components.
# Users must comply with all terms and conditions of original licenses of these third-party
# components and must ensure that the usage of the third party components adheres to
# all relevant laws and regulations.

# For avoidance of doubts, Hunyuan 3D means the large language models and
# their software and algorithms, including trained model weights, parameters (including
# optimizer states), machine-learning model code, inference-enabling code, training-enabling code,
# fine-tuning enabling code and other elements of the foregoing made publicly available
# by Tencent in accordance with TENCENT HUNYUAN COMMUNITY LICENSE AGREEMENT.

# Modified by Hunyuan-mcp-webui contributors in 2026 for macOS:
# disable incompatible pymatting/numba JIT before importing rembg.

import os

from PIL import Image

# The macOS wheel combination used by this project can make pymatting's
# numba cache fail at import time ("no locator available"). Background
# removal is a preprocessing step, so correctness is preferable to JIT speed
# here. This must be set before importing rembg/pymatting.
os.environ.setdefault("NUMBA_DISABLE_JIT", "1")

from rembg import remove, new_session


class BackgroundRemover():
    def __init__(self):
        self.session = new_session()

    def __call__(self, image: Image.Image):
        output = remove(image, session=self.session, bgcolor=[255, 255, 255, 0])
        return output
