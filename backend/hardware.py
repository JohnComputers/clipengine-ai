import ctypes
import os
import site
from pathlib import Path

_handles = []


def load_nvidia_libraries():
    """Expose application-local NVIDIA wheel DLLs only to this Python process."""
    if os.name != "nt":
        return
    folders = []
    for root in site.getsitepackages():
        parent = Path(root)
        for sub in (
            "nvidia/cublas/bin",
            "nvidia/cudnn/bin",
            "nvidia/cuda_runtime/bin",
            "nvidia/cuda_nvrtc/bin",
            "nvidia/cu12/bin",
            "torch/lib",
        ):
            folder = parent / sub
            if folder.is_dir() and (sub != "torch/lib" or (folder / "cublas64_12.dll").is_file()):
                folders.append(str(folder))
    for folder in folders:
        _handles.append(os.add_dll_directory(folder))
    if folders:
        os.environ["PATH"] = os.pathsep.join([*folders, os.environ.get("PATH", "")])


def speech_runtime():
    if os.name != "nt":
        return False
    load_nvidia_libraries()
    try:
        ctypes.WinDLL("cublas64_12.dll")
        ctypes.WinDLL("cudnn64_9.dll")
        import ctranslate2

        return bool(ctranslate2.get_supported_compute_types("cuda"))
    except (OSError, RuntimeError, ValueError, ImportError):
        return False
