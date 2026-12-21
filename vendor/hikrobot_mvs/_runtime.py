"""Load the private Windows x64 MVS runtime and its transport producers."""

import ctypes
import os
from pathlib import Path

if os.name != "nt" or ctypes.sizeof(ctypes.c_void_p) != 8:
    raise OSError("The bundled Hikrobot MVS SDK requires 64-bit Windows.")

RUNTIME = Path(__file__).resolve().parent / "runtime" / "win64"

# MVS loads transports and codecs by name after initialization.
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_user_dirs_and_system32 = 0x400 | 0x800
if not kernel32.SetDefaultDllDirectories(_user_dirs_and_system32):
    raise ctypes.WinError(ctypes.get_last_error())
_dll_dirs = [os.add_dll_directory(str(p)) for p in (RUNTIME, RUNTIME / "ThirdParty")]
os.environ["GENICAM_GENTL64_PATH"] = str(RUNTIME)
control = ctypes.WinDLL(str(RUNTIME / "MvCameraControl.dll"), winmode=0x100 | _user_dirs_and_system32)
