"""Anbindung an libprojectM 4 (C-Schnittstelle) und ein paar OpenGL-Aufrufe, beides per ctypes."""
import ctypes as C
import ctypes.util
import os
from pathlib import Path

H = C.c_void_p
_FEHLER = C.CFUNCTYPE(None, C.c_char_p, C.c_char_p, C.c_void_p)


def _lade(namen):
    for name in namen:
        if not name:
            continue
        try:
            return C.CDLL(name)
        except OSError:
            pass
    return None


def projectm_bibliothek():
    lib = _lade([os.environ.get("PROJECTM_LIB"), "libprojectM-4.so.4", "libprojectM-4.so",
                 ctypes.util.find_library("projectM-4")])
    if lib is None:
        raise RuntimeError("libprojectM 4 fehlt. Installieren mit: sudo pacman -S libprojectm")
    lib.projectm_create.restype = H
    lib.projectm_destroy.argtypes = [H]
    lib.projectm_load_preset_file.argtypes = [H, C.c_char_p, C.c_bool]
    lib.projectm_pcm_add_float.argtypes = [H, C.c_void_p, C.c_uint, C.c_int]
    lib.projectm_set_window_size.argtypes = [H, C.c_size_t, C.c_size_t]
    lib.projectm_set_fps.argtypes = [H, C.c_int32]
    lib.projectm_set_preset_locked.argtypes = [H, C.c_bool]
    lib.projectm_set_soft_cut_duration.argtypes = [H, C.c_double]
    lib.projectm_set_texture_search_paths.argtypes = [H, C.POINTER(C.c_char_p), C.c_size_t]
    lib.projectm_opengl_render_frame.argtypes = [H]
    lib.projectm_set_preset_switch_failed_event_callback.argtypes = [H, _FEHLER, H]
    return lib


class ProjectM:
    """Eine projectM-Instanz. Braucht beim Anlegen und Zeichnen einen aktiven OpenGL-Kontext."""

    def __init__(self, lib, breite, hoehe, fps=60, texturen=()):
        self.lib = lib
        self.h = lib.projectm_create()
        if not self.h:
            raise RuntimeError("projectM konnte nicht starten (OpenGL 3.3 nötig)")
        self.fehler = None
        self._cb = _FEHLER(self._gescheitert)
        lib.projectm_set_preset_switch_failed_event_callback(self.h, self._cb, None)
        lib.projectm_set_preset_locked(self.h, True)
        lib.projectm_set_fps(self.h, fps)
        self.groesse(breite, hoehe)
        ordner = [str(p).encode() for p in texturen if Path(p).is_dir()]
        if ordner:
            lib.projectm_set_texture_search_paths(self.h, (C.c_char_p * len(ordner))(*ordner), len(ordner))

    def _gescheitert(self, _datei, text, _nutzer):
        self.fehler = (text or b"").decode("utf-8", "replace") or "lässt sich nicht laden"

    def groesse(self, breite, hoehe):
        self.lib.projectm_set_window_size(self.h, breite, hoehe)

    def laden(self, pfad, dauer=0.0):
        """Lädt ein Visual, mit dauer > 0 weich. Gibt None oder einen Fehlertext zurück."""
        self.fehler = None
        if dauer > 0:
            self.lib.projectm_set_soft_cut_duration(self.h, float(dauer))
        self.lib.projectm_load_preset_file(self.h, os.fsencode(pfad), dauer > 0)
        return self.fehler

    def ton(self, stereo):
        """stereo: float32-Feld (n, 2)."""
        for i in range(0, len(stereo), 512):
            stueck = stereo[i:i + 512]
            self.lib.projectm_pcm_add_float(self.h, stueck.ctypes.data, len(stueck), 2)

    def zeichnen(self):
        self.lib.projectm_opengl_render_frame(self.h)

    def zu(self):
        if self.h:
            self.lib.projectm_destroy(self.h)
            self.h = None


def texturordner(presets):
    """Orte, an denen Bilder für Visuals liegen können."""
    orte = []
    for p in presets:
        orte += [Path(p), Path(p) / "textures", Path(p).parent / "textures"]
    return orte


# ---------- OpenGL ----------
FRAMEBUFFER, LESE_FB, ZEICHNE_FB, RENDERBUFFER = 0x8D40, 0x8CA8, 0x8CA9, 0x8D41
FARBE_BIT, RGB, RGBA8, UBYTE = 0x4000, 0x1907, 0x8058, 0x1401

_SCHWARZ_VS = b"""#version 330
void main(){ vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2); gl_Position = vec4(p*2.0-1.0, 0.0, 1.0); }"""
_SCHWARZ_FS = b"""#version 330
uniform float deckung; out vec4 farbe;
void main(){ farbe = vec4(0.0, 0.0, 0.0, deckung); }"""


class GL:
    def __init__(self):
        gl = _lade(["libOpenGL.so.0", "libGL.so.1", ctypes.util.find_library("GL")])
        if gl is None:
            raise RuntimeError("OpenGL fehlt (Paket libglvnd)")
        gl.glCreateShader.restype = gl.glCreateProgram.restype = C.c_uint
        gl.glClearColor.argtypes = [C.c_float] * 4
        gl.glUniform1f.argtypes = [C.c_int, C.c_float]
        self.gl = gl
        self._klein = None
        self._prog = None

    def leeren(self, breite, hoehe):
        gl = self.gl
        gl.glBindFramebuffer(FRAMEBUFFER, 0)
        gl.glViewport(0, 0, breite, hoehe)
        gl.glDisable(0x0C11)  # Scissor
        gl.glClearColor(0.0, 0.0, 0.0, 1.0)
        gl.glClear(FARBE_BIT)

    def abdunkeln(self, deckung, breite, hoehe):
        """Legt Schwarz mit der angegebenen Deckung über das Bild."""
        gl = self.gl
        if self._prog is None:
            prog = gl.glCreateProgram()
            for art, text in ((0x8B31, _SCHWARZ_VS), (0x8B30, _SCHWARZ_FS)):
                sh = gl.glCreateShader(art)
                gl.glShaderSource(sh, 1, C.byref(C.c_char_p(text)), None)
                gl.glCompileShader(sh)
                gl.glAttachShader(prog, sh)
            gl.glLinkProgram(prog)
            vao = C.c_uint()
            gl.glGenVertexArrays(1, C.byref(vao))
            self._prog = (prog, vao.value, gl.glGetUniformLocation(prog, b"deckung"))
        prog, vao, ort = self._prog
        gl.glBindFramebuffer(FRAMEBUFFER, 0)
        gl.glViewport(0, 0, breite, hoehe)
        gl.glUseProgram(prog)
        gl.glUniform1f(ort, deckung)
        gl.glBindVertexArray(vao)
        gl.glDisable(0x0B71)  # Tiefe
        gl.glEnable(0x0BE2)
        gl.glBlendFunc(0x0302, 0x0303)
        gl.glDrawArrays(4, 0, 3)
        gl.glDisable(0x0BE2)
        gl.glBindVertexArray(0)
        gl.glUseProgram(0)

    def lesen(self, breite, hoehe):
        """Aktuelles Bild als RGB-Bytes, unterste Zeile zuerst."""
        puffer = C.create_string_buffer(breite * hoehe * 3)
        self.gl.glPixelStorei(0x0D05, 1)
        self.gl.glReadPixels(0, 0, breite, hoehe, RGB, UBYTE, puffer)
        return puffer.raw

    def verkleinert(self, breite, hoehe, b2, h2):
        """Verkleinert das fertige Bild auf der Grafikkarte und liest es aus."""
        gl = self.gl
        if self._klein is None:
            fbo, rb = C.c_uint(), C.c_uint()
            gl.glGenFramebuffers(1, C.byref(fbo))
            gl.glGenRenderbuffers(1, C.byref(rb))
            gl.glBindRenderbuffer(RENDERBUFFER, rb)
            gl.glRenderbufferStorage(RENDERBUFFER, RGBA8, b2, h2)
            gl.glBindFramebuffer(ZEICHNE_FB, fbo)
            gl.glFramebufferRenderbuffer(ZEICHNE_FB, 0x8CE0, RENDERBUFFER, rb)
            self._klein = fbo.value
        gl.glBindFramebuffer(LESE_FB, 0)
        gl.glBindFramebuffer(ZEICHNE_FB, self._klein)
        gl.glBlitFramebuffer(0, 0, breite, hoehe, 0, 0, b2, h2, FARBE_BIT, 0x2601)
        gl.glBindFramebuffer(LESE_FB, self._klein)
        roh = self.lesen(b2, h2)
        gl.glBindFramebuffer(FRAMEBUFFER, 0)
        return roh
