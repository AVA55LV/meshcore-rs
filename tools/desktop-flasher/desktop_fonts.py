"""Load bundled Noto Sans into this GUI process, never into system font storage."""
import ctypes as C
from ctypes.util import find_library
import os
from pathlib import Path
import sys

FILES = ("NotoSans-Regular.ttf", "NotoSans-Bold.ttf")


def register_noto(directory):
    paths = [Path(directory) / name for name in FILES]
    if not all(path.is_file() for path in paths):
        return False
    try:
        if sys.platform == "darwin":
            return _register_macos(paths)
        if sys.platform.startswith("linux"):
            return _register_fontconfig(paths)
    except (OSError, AttributeError):
        return False
    return False


def _register_fontconfig(paths):
    lib = C.CDLL(find_library("fontconfig") or "libfontconfig.so.1")
    lib.FcConfigGetCurrent.restype = C.c_void_p
    lib.FcConfigAppFontAddFile.argtypes = [C.c_void_p, C.c_char_p]
    lib.FcConfigAppFontAddFile.restype = C.c_int
    config = lib.FcConfigGetCurrent()
    return bool(config and all(lib.FcConfigAppFontAddFile(config, os.fsencode(path)) for path in paths))


def _register_macos(paths):
    framework = "/System/Library/Frameworks/"
    cf = C.CDLL(framework + "CoreFoundation.framework/CoreFoundation")
    ct = C.CDLL(framework + "CoreText.framework/CoreText")
    cf.CFURLCreateFromFileSystemRepresentation.argtypes = [C.c_void_p, C.c_char_p, C.c_long, C.c_bool]
    cf.CFURLCreateFromFileSystemRepresentation.restype = C.c_void_p
    cf.CFRelease.argtypes = [C.c_void_p]
    cf.CFRelease.restype = None
    ct.CTFontManagerRegisterFontsForURL.argtypes = [C.c_void_p, C.c_int, C.c_void_p]
    ct.CTFontManagerRegisterFontsForURL.restype = C.c_bool
    loaded = True
    for path in paths:
        raw = os.fsencode(path)
        url = cf.CFURLCreateFromFileSystemRepresentation(None, raw, len(raw), False)
        if not url:
            return False
        try:
            # kCTFontManagerScopeProcess: no writing to the user's font library.
            loaded = bool(ct.CTFontManagerRegisterFontsForURL(url, 1, None)) and loaded
        finally:
            cf.CFRelease(url)
    return loaded
