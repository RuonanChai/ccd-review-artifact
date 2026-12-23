"""Presentation-layer scene anonymization.

Internal identifiers (run IDs, directories, manifests, hashes) are never
rewritten. Only labels rendered in the paper pass through this mapping.
"""

SCENE_ALIAS = {
    "outdoor": "Outdoor",
    "c2": "Outdoor",
    "bonsai": "Bonsai",
    "bo": "Bonsai",
    "garden": "Garden",
    "ga": "Garden",
    "train": "Train",
    "tr": "Train",
}

SCENE_SHORT = {
    "outdoor": "Outdoor",
    "bonsai": "Bonsai",
    "garden": "Garden",
    "train": "Train",
}

DEVICE_ALIAS = {
    "laptop": "RTX 4070 laptop (Windows 11)",
    "gb10": "GB10 workstation (Ubuntu)",
    "thor": "Jetson AGX Thor (Ubuntu)",
}

DEVICE_SHORT = {
    "laptop": "Laptop",
    "gb10": "GB10",
    "thor": "Thor",
}

NET_ALIAS = {
    "N0": "unshaped",
    "N1": "matched rate",
    "N2": "50 Mb/s",
    "N3": "50 Mb/s, 40 ms",
}


def scene(name: str) -> str:
    return SCENE_ALIAS.get(name, name)


def scene_short(name: str) -> str:
    return SCENE_SHORT.get(name, SCENE_ALIAS.get(name, name))


def device(name: str) -> str:
    return DEVICE_SHORT.get(name, name)
