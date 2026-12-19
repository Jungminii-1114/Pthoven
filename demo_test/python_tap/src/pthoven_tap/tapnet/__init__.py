"""Offline thumb/ring detector. Importing the rule engine does not import torch."""

FINGERS = ("thumb", "ring")  # TapNet model outputs
# Labels, audit and rule scoring cover every finger; training still reads only FINGERS.
LABEL_FINGERS = ("thumb", "index", "middle", "ring", "pinky")
VERSION = "pthoven-tapnet.v1"
