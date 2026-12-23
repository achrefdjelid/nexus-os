"""Ask the EGL driver which renderer it provides. Runs in a child process, because a broken driver may crash."""
import ctypes
import subprocess
import sys

SOFTWARE = ("llvmpipe", "softpipe", "swrast", "software")


def _probe() -> str:
    egl = ctypes.CDLL("libEGL.so.1")
    ptr, i32 = ctypes.c_void_p, ctypes.c_int32
    egl.eglGetProcAddress.restype = ptr
    egl.eglGetProcAddress.argtypes = [ctypes.c_char_p]
    get_display = ctypes.CFUNCTYPE(ptr, ctypes.c_uint32, ptr, ptr)(egl.eglGetProcAddress(b"eglGetPlatformDisplayEXT"))
    display = get_display(0x31DD, None, None)  # EGL_PLATFORM_SURFACELESS_MESA
    for fn, args in (("eglInitialize", [ptr, ptr, ptr]), ("eglBindAPI", [ctypes.c_uint32]),
                     ("eglChooseConfig", [ptr, ptr, ptr, i32, ptr]), ("eglMakeCurrent", [ptr, ptr, ptr, ptr])):
        getattr(egl, fn).argtypes = args
    egl.eglCreateContext.restype = ptr
    egl.eglCreateContext.argtypes = [ptr, ptr, ptr, ptr]
    if not egl.eglInitialize(display, None, None):
        return ""
    egl.eglBindAPI(0x30A0)  # OpenGL ES
    config, count = ptr(), i32()
    attribs = (i32 * 3)(0x3040, 4, 0x3038)  # EGL_RENDERABLE_TYPE, ES2, EGL_NONE
    egl.eglChooseConfig(display, attribs, ctypes.byref(config), 1, ctypes.byref(count))
    context = egl.eglCreateContext(display, config, None, (i32 * 3)(0x3098, 2, 0x3038))
    if not context or not egl.eglMakeCurrent(display, None, None, context):
        return ""
    gl = ctypes.CDLL("libGLESv2.so.2")
    gl.glGetString.restype = ctypes.c_char_p
    gl.glGetString.argtypes = [ctypes.c_uint32]
    return (gl.glGetString(0x1F01) or b"").decode()


def renderer() -> str:
    try:
        name = subprocess.run([sys.executable, "-m", "ashref.core.glprobe"], capture_output=True, text=True, timeout=10).stdout.strip()
        return "NVIDIA" if any(s in name.lower() for s in SOFTWARE) and maker_driver() else name
    except (OSError, subprocess.TimeoutExpired):
        return ""


def maker_driver(sys_dir: str = "/sys") -> bool:
    """NVIDIA's own driver draws the desktop, but does not answer the question asked above; Mesa then answers with the processor."""
    from pathlib import Path
    return any(p.resolve().name == "nvidia" for p in Path(sys_dir).glob("class/drm/card[0-9]/device/driver"))


def is_software(name: str) -> bool:
    return not name or any(s in name.lower() for s in SOFTWARE)


if __name__ == "__main__":
    print(_probe())
