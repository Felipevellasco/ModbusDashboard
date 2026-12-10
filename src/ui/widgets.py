"""Widgets da IHM de pneumática (desenhados no canvas, sem imagens).

- ValueBox ........ caixa de medição (tag, valor, unidade, qualidade)
- PressureBar ..... indicador vertical de pressão com faixa Pmin/Pmax
- ValveSymbol ..... válvula on/off (símbolo ISA) com comando x retorno
- CompressorSymbol  compressor (símbolo ISA) com comando x retorno
- ProcessDiagram .. sinóptico da planta (tubulação desenhada no canvas)
- TrendChart ...... gráfico de tendência com eixo de tempo, unidade e limites
"""
import math
import time
from datetime import datetime

from kivy.app import App
from kivy.clock import Clock
from kivy.core.text import Label as CoreLabel
from kivy.graphics import Color, Ellipse, Line, Rectangle, Triangle
from kivy.lang import Builder
from kivy.properties import (BooleanProperty, ListProperty, NumericProperty,
                             ObjectProperty, StringProperty)
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.widget import Widget

from . import theme as T
from .tags import P_SCALE_MAX, P_SCALE_MIN, TAGS, UNAVAILABLE


def _text(txt, size=13, bold=False, color=None):
    color = color or T.TEXT
    lbl = CoreLabel(text=str(txt), font_size=size, bold=bold, color=color)
    lbl.refresh()
    return lbl.texture


def _blit(canvas, tex, x, y, anchor="center"):
    w, h = tex.size
    if anchor == "center":
        x, y = x - w / 2, y - h / 2
    elif anchor == "left":
        y = y - h / 2
    elif anchor == "right":
        x, y = x - w, y - h / 2
    with canvas:
        Color(1, 1, 1, 1)
        Rectangle(texture=tex, pos=(x, y), size=(w, h))


def fmt_value(tag, value):
    info = TAGS.get(tag)
    if value is None:
        return "---"
    try:
        return f"{float(value):.{info.decimals if info else 1}f}"
    except (TypeError, ValueError):
        return str(value)


# --------------------------------------------------------------------------- #
# ValueBox
# --------------------------------------------------------------------------- #
Builder.load_string("""
<ValueBox>:
    orientation: 'vertical'
    padding: dp(4), dp(2)
    spacing: 0
    canvas.before:
        Color:
            rgba: self.bg_color
        Rectangle:
            pos: self.pos
            size: self.size
        Color:
            rgba: self.border_color
        Line:
            rectangle: (*self.pos, *self.size)
            width: self.border_width
    Label:
        text: root.label_text
        color: root.label_color
        bold: True
        font_size: root.font_size * 0.85
        size_hint_y: 0.42 if root.show_label else 0
        opacity: 1 if root.show_label else 0
    Label:
        text: root.value_text + ('  ' + root.unit if root.unit else '')
        color: root.value_color
        font_size: root.font_size
        bold: True
        size_hint_y: 0.58
""")


class ValueBox(BoxLayout):
    """Caixa de medição ligada automaticamente a App.values[tag]."""
    tag = StringProperty("")
    label_text = StringProperty("")
    unit = StringProperty("")
    value_text = StringProperty("---")
    show_label = BooleanProperty(True)
    font_size = NumericProperty(15)
    alarm = BooleanProperty(False)   # pode ser forçado externamente (ex.: pressostato)
    quality = StringProperty("nodata")  # ok | stale | alarm | nodata
    bg_color = ListProperty(list(T.SURFACE))
    label_color = ListProperty(list(T.TEXT_SOFT))
    border_color = ListProperty(list(T.BORDER))
    border_width = NumericProperty(1)
    value_color = ListProperty(list(T.TEXT))

    def on_kv_post(self, *_):
        info = TAGS.get(self.tag)
        if info:
            self.label_text = self.label_text or info.label
            self.unit = self.unit or info.unit
        app = App.get_running_app()
        if app is not None and hasattr(app, "values"):
            app.bind(values=self.refresh, stale=self.refresh)
        self.bind(alarm=self.refresh)
        self.refresh()

    def refresh(self, *_):
        app = App.get_running_app()
        v = app.values.get(self.tag) if app else None
        self.value_text = fmt_value(self.tag, v)
        info = TAGS.get(self.tag)
        out_of_limit = False
        if info and v is not None:
            out_of_limit = (info.hi is not None and v > info.hi) or \
                           (info.lo is not None and v < info.lo)
        if v is None:
            self.quality = "nodata"
        elif app.stale:
            self.quality = "stale"
        elif self.alarm or out_of_limit:
            self.quality = "alarm"
        else:
            self.quality = "ok"
        q = self.quality
        self.bg_color = list(T.SURFACE)
        self.label_color = list(T.TEXT_SOFT)
        self.border_width = 1
        self.border_color = list(T.BORDER)
        self.value_color = list(T.TEXT)
        if q == "stale":
            self.border_color, self.border_width = list(T.STALE), 2
            self.value_color = list(T.STALE)
            self.value_text = "? " + self.value_text
        elif q == "alarm":
            self.border_color, self.border_width = list(T.ALARM), 2.5
            self.value_color = list(T.ALARM)
            self.value_text = "! " + self.value_text
        elif q == "nodata":
            self.value_color = list(T.TEXT_SOFT)


# --------------------------------------------------------------------------- #
# PressureBar
# --------------------------------------------------------------------------- #
class PressureBar(Widget):
    """Barra vertical: escala, valor atual, faixa de operação Pmin–Pmax."""
    value = ObjectProperty(None, allownone=True)
    p_min = NumericProperty(5.0)
    p_max = NumericProperty(7.0)
    vmin = NumericProperty(P_SCALE_MIN)
    vmax = NumericProperty(P_SCALE_MAX)
    stale = BooleanProperty(False)
    alarm = BooleanProperty(False)
    unit = StringProperty("kgf/cm²")

    def __init__(self, **kw):
        super().__init__(**kw)
        self._trig = Clock.create_trigger(self.redraw)
        self.bind(pos=self._trig, size=self._trig, value=self._trig, p_min=self._trig,
                  p_max=self._trig, stale=self._trig, alarm=self._trig)

    def on_kv_post(self, *_):
        app = App.get_running_app()
        if app is not None and hasattr(app, "values"):
            app.bind(values=self._pull)
        self._pull()

    def _pull(self, *_):
        app = App.get_running_app()
        self.value = app.values.get("pressao") if app else None

    def _y(self, v, y0, h):
        v = max(self.vmin, min(self.vmax, v))
        return y0 + (v - self.vmin) / (self.vmax - self.vmin) * h

    def redraw(self, *_):
        c = self.canvas
        c.clear()
        bw = min(46, self.width * 0.30)
        x0 = self.x + self.width * 0.42
        y0, h = self.y + 22, self.height - 44
        with c:
            Color(*T.SURFACE)
            Rectangle(pos=(x0, y0), size=(bw, h))
            # faixa de operação (sombreado neutro)
            Color(*T.BAND)
            ya, yb = self._y(self.p_min, y0, h), self._y(self.p_max, y0, h)
            Rectangle(pos=(x0, ya), size=(bw, yb - ya))
            # valor
            if self.value is not None:
                col = T.STALE if self.stale else (T.ALARM if self.alarm else T.EQUIP_ON)
                Color(*col)
                yv = self._y(self.value, y0, h)
                Rectangle(pos=(x0 + bw * 0.25, y0), size=(bw * 0.5, yv - y0))
            Color(*T.BORDER)
            Line(rectangle=(x0, y0, bw, h), width=1)
            # limites
            Color(*T.LIMIT_LINE)
            Line(points=[x0 - 8, ya, x0 + bw + 8, ya], width=1.6)
            Line(points=[x0 - 8, yb, x0 + bw + 8, yb], width=1.6)
            Color(*T.BORDER)
        # escala
        step = 2 if (self.vmax - self.vmin) > 6 else 1
        v = self.vmin
        while v <= self.vmax + 1e-9:
            yy = self._y(v, y0, h)
            with c:
                Color(*T.BORDER)
                Line(points=[x0 - 5, yy, x0, yy], width=1)
            _blit(c, _text(f"{v:g}", 11, color=T.TEXT_SOFT), x0 - 8, yy, "right")
            v += step
        _blit(c, _text(f"Pmáx {self.p_max:.1f}", 11, True, T.LIMIT_LINE), x0 + bw + 10, yb, "left")
        _blit(c, _text(f"Pmín {self.p_min:.1f}", 11, True, T.LIMIT_LINE), x0 + bw + 10, ya, "left")
        _blit(c, _text(self.unit, 11, color=T.TEXT_SOFT), x0 + bw / 2, self.y + 8)
        if self.value is not None:
            _blit(c, _text(f"< {self.value:.2f}", 12, True, T.STALE if self.stale else T.TEXT), x0 + bw + 2, self._y(self.value, y0, h), "left")


# --------------------------------------------------------------------------- #
# Símbolos de equipamento (válvula e compressor)
# --------------------------------------------------------------------------- #
class _Equipment(ButtonBehavior, Widget):
    """Base: estado confirmado (state), comando pendente (cmd) e falha de comando."""
    name = StringProperty("")
    state = ObjectProperty(None, allownone=True)   # retorno lido (True/False/None)
    cmd = ObjectProperty(None, allownone=True)     # último comando solicitado
    cmd_failed = BooleanProperty(False)
    stale = BooleanProperty(False)
    enabled = BooleanProperty(True)

    def __init__(self, **kw):
        super().__init__(**kw)
        self._trig = Clock.create_trigger(self.redraw)
        self.bind(pos=self._trig, size=self._trig, state=self._trig, cmd=self._trig,
                  cmd_failed=self._trig, stale=self._trig, enabled=self._trig)

    @property
    def pending(self):
        return self.cmd is not None and self.cmd != self.state and not self.cmd_failed

    def status_text(self):  # sobrescrito
        return ""

    def cmd_text(self):  # sobrescrito
        return ""

    def _status_box(self, cx, cy):
        """Caixa com o estado CONFIRMADO (lido no update). O pedido pendente aparece
        só como uma etiqueta abaixo ("> ABRIR enviado"), sem mudar o símbolo."""
        txt = self.status_text()
        col, border, bw = T.TEXT, T.BORDER, 1
        if self.stale:
            txt, col, border, bw = "? " + txt, T.STALE, T.STALE, 1.5
        elif self.cmd_failed:
            txt, col, border, bw = "! " + txt + " · FALHA CMD", T.ALARM, T.ALARM, 1.5
        tex = _text(txt, 12, True, col)
        w, h = tex.size[0] + 12, tex.size[1] + 6
        with self.canvas:
            Color(*T.SURFACE)
            Rectangle(pos=(cx - w / 2, cy - h / 2), size=(w, h))
            Color(*border)
            Line(rectangle=(cx - w / 2, cy - h / 2, w, h), width=bw)
        _blit(self.canvas, tex, cx, cy)
        if self.pending and not self.stale:
            _blit(self.canvas, _text(f"> {self.cmd_text()} enviado", 11, True, T.WARN), cx, cy - h / 2 - 9)


class ValveSymbol(_Equipment):
    """Válvula. state True = ABERTA (claro), False = FECHADA (preenchida escura).

    kind "onoff" (atuador retangular, XV) ou "control" (atuador em cúpula, FV).
    out_of_service: equipamento com defeito — desenhado em cinza tracejado, com a
    etiqueta "FORA DE OPERAÇÃO" e sem estado/comando.
    O widget ocupa só o símbolo (área de toque); nome acima e caixa de estado à direita.
    """
    kind = StringProperty("onoff")
    out_of_service = BooleanProperty(False)

    def on_out_of_service(self, *_):
        self._trig()

    def status_text(self):
        if self.out_of_service:
            return "FORA DE OPERAÇÃO"
        if self.state is None:
            return "---"
        return "ABERTA" if self.state else "FECHADA"

    def cmd_text(self):
        return "ABRIR" if self.cmd else "FECHAR"

    def redraw(self, *_):
        c = self.canvas
        c.clear()
        cx, cy = self.center_x, self.center_y - 6
        w, h = 44, 24
        oos = self.out_of_service
        fill = T.EQUIP_OFF if self.state else T.EQUIP_ON
        if self.state is None or oos:
            fill = T.UNKNOWN if not oos else T.PANEL
        line = T.TEXT_SOFT if oos else T.LINE
        dash = dict(dash_length=4, dash_offset=3) if oos else {}
        lw = 1 if oos else 1.2          # o tracejado do Kivy só funciona com largura 1
        with c:
            Color(*T.PANEL)
            Rectangle(pos=(cx - w / 2 - 2, cy - h / 2 - 2), size=(w + 4, h + 4))
            Color(*fill)
            Triangle(points=[cx - w / 2, cy - h / 2, cx - w / 2, cy + h / 2, cx, cy])
            Triangle(points=[cx + w / 2, cy - h / 2, cx + w / 2, cy + h / 2, cx, cy])
            Color(*line)
            Line(points=[cx - w / 2, cy - h / 2, cx - w / 2, cy + h / 2, cx, cy,
                         cx + w / 2, cy - h / 2, cx + w / 2, cy + h / 2, cx, cy,
                         cx - w / 2, cy - h / 2], width=lw, **dash)
            Line(points=[cx, cy, cx, cy + h * 0.8], width=lw, **dash)   # haste
            if self.kind == "control":                                   # atuador em cúpula
                Line(ellipse=(cx - 11, cy + h * 0.8 - 9, 22, 18, -90, 90), width=lw)
                Line(points=[cx - 11, cy + h * 0.8, cx + 11, cy + h * 0.8], width=lw)
            else:                                                        # atuador on/off
                Line(rectangle=(cx - 9, cy + h * 0.8, 18, 8), width=lw, **dash)
            if oos:                                                      # risco diagonal
                Color(*T.TEXT_SOFT)
                Line(points=[cx - w / 2 - 4, cy - h / 2 - 4, cx + w / 2 + 4, cy + h / 2 + 4], width=1.3)
        _blit(c, _text(self.name, 13, True, T.TEXT_SOFT if oos else T.TEXT), cx, cy + h * 0.8 + 18)
        if oos:
            tex = _text("FORA DE OPERAÇÃO", 11, True, T.TEXT_SOFT)
            tw, th = tex.size[0] + 12, tex.size[1] + 6
            if self.kind == "control":      # etiqueta embaixo (à direita fica o FIT-02)
                bx, by = cx - tw / 2, cy - h / 2 - 10 - th
            else:                           # etiqueta à direita, como o estado das XV
                bx, by = cx + w / 2 + 12, cy - th / 2
            with c:
                Color(*T.PANEL)
                Rectangle(pos=(bx, by), size=(tw, th))
                Color(*T.BORDER)
                Line(rectangle=(bx, by, tw, th), width=1, dash_length=4, dash_offset=3)
            _blit(c, tex, bx + 6, by + th / 2, "left")
        else:
            self._status_box(cx + w / 2 + 52, cy)
        if not self.enabled:
            with c:
                Color(0.5, 0.5, 0.5, 0.35)
                Line(points=[cx - w / 2, cy - h / 2 - 4, cx + w / 2, cy - h / 2 - 4], width=1)


class CompressorSymbol(_Equipment):
    """Compressor (símbolo ISA: círculo com trapézio). state True = LIGADO."""

    def status_text(self):
        if self.state is None:
            return "---"
        return "LIGADO" if self.state else "DESLIGADO"

    def cmd_text(self):
        return "LIGAR" if self.cmd else "DESLIGAR"

    def redraw(self, *_):
        c = self.canvas
        c.clear()
        r = min(self.width, self.height) * 0.30
        cx, cy = self.center_x, self.y + self.height * 0.58
        with c:
            Color(*(T.EQUIP_ON if self.state else T.EQUIP_OFF))
            Ellipse(pos=(cx - r, cy - r), size=(2 * r, 2 * r))
            Color(*(T.SYMBOL_ON_FILL if self.state else T.LINE))
            Line(points=[cx - r * 0.85, cy + r * 0.5, cx + r * 0.85, cy + r * 0.2], width=1.4)
            Line(points=[cx - r * 0.85, cy - r * 0.5, cx + r * 0.85, cy - r * 0.2], width=1.4)
            Color(*T.LINE)
            Line(circle=(cx, cy, r), width=1.5)
        _blit(c, _text(self.name, 13, True), cx, cy + r + 12)
        self._status_box(cx, self.y + 10)


# --------------------------------------------------------------------------- #
# Sinóptico
# --------------------------------------------------------------------------- #
# Posições relativas (fração da largura/altura do diagrama). Os widgets filhos
# definidos no .kv usam os MESMOS valores em pos_hint.
L = {
    "comp": (0.12, 0.40),
    "tank": (0.36, 0.42, 0.16, 0.44),   # cx, cy, w, h
    "pit": (0.36, 0.82),
    "j": (0.50, 0.49),                  # tee de saída do tanque
    "fit03": (0.585, 0.49),
    "man_x": 0.67,                      # manifold das XV-2..6
    "xv1_y": 0.92,
    "fit02": (0.62, 0.92),
    "valve_x": 0.76,
    "valves_y": [0.775, 0.63, 0.49, 0.345, 0.20],
    "atm_x": 0.975,
}


class ProcessDiagram(FloatLayout):
    """Desenha tubulação, tanque e rótulos. Equipamentos/medições são filhos (.kv)."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self._trig = Clock.create_trigger(self.redraw)
        self.bind(pos=self._trig, size=self._trig)

    def P(self, fx, fy):
        return self.x + fx * self.width, self.y + fy * self.height

    def redraw(self, *_):
        c = self.canvas.before
        c.clear()
        P = self.P
        pw = 3
        tx, ty, tw, th = L["tank"]
        with c:
            Color(*T.PANEL)
            Rectangle(pos=self.pos, size=self.size)
            Color(*T.PIPE)
            # compressor -> tanque
            Line(points=[*P(L["comp"][0] + 0.05, L["comp"][1] + 0.05), *P(tx - tw / 2, L["comp"][1] + 0.05)], width=pw)
            # tomada do PIT-01
            Line(points=[*P(tx, ty + th / 2), *P(tx, L["pit"][1] - 0.05)], width=1.5)
            # saída do tanque -> tee -> FIT-03 -> manifold
            jx, jy = L["j"]
            Line(points=[*P(tx + tw / 2, jy), *P(L["man_x"], jy)], width=pw)
            # tee -> ramo XV-1 -> ATM (some se a XV-1 estiver com defeito)
            if "xv1" not in UNAVAILABLE:
                Line(points=[*P(jx, jy), *P(jx, L["xv1_y"]), *P(L["atm_x"], L["xv1_y"])], width=pw)
            # manifold vertical
            ys = L["valves_y"]
            Line(points=[*P(L["man_x"], ys[0]), *P(L["man_x"], ys[-1])], width=pw)
            for y in ys:
                Line(points=[*P(L["man_x"], y), *P(L["atm_x"], y)], width=pw)
            # dreno
            Line(points=[*P(tx, ty - th / 2), *P(tx, 0.06)], width=1.5)
            # tanque (vaso vertical)
            x0, y0 = P(tx - tw / 2, ty - th / 2)
            w, h = tw * self.width, th * self.height
            Color(*T.SURFACE)
            Rectangle(pos=(x0, y0), size=(w, h))
            Ellipse(pos=(x0, y0 + h - w * 0.15), size=(w, w * 0.3))
            Ellipse(pos=(x0, y0 - w * 0.15), size=(w, w * 0.3))
            Color(*T.TEXT_SOFT)
            Line(points=[x0, y0, x0, y0 + h], width=1.3)
            Line(points=[x0 + w, y0, x0 + w, y0 + h], width=1.3)
            Line(ellipse=(x0, y0 + h - w * 0.15, w, w * 0.3, -90, 90), width=1.3)
            Line(ellipse=(x0, y0 - w * 0.15, w, w * 0.3, 90, 270), width=1.3)
        _blit(c, _text("TQ-01", 16, True), *P(tx, ty + 0.03))
        _blit(c, _text("RESERVATÓRIO", 12, color=T.TEXT_SOFT), *P(tx, ty - 0.02))
        _blit(c, _text("V-1 dreno (manual)", 11, color=T.TEXT_SOFT), *P(tx + 0.012, 0.08), "left")
        for y in ([] if "xv1" in UNAVAILABLE else [L["xv1_y"]]) + L["valves_y"]:
            _blit(c, _text("ATM", 11, True, T.TEXT_SOFT), *P(L["atm_x"] + 0.002, y + 0.03), "right")


# --------------------------------------------------------------------------- #
# Gráfico de tendência
# --------------------------------------------------------------------------- #
def _nice_ticks(lo, hi, n=5):
    if hi - lo < 1e-9:
        hi = lo + 1
    raw = (hi - lo) / n
    mag = 10 ** math.floor(math.log10(raw))
    step = min((s * mag for s in (1, 2, 2.5, 5, 10) if s * mag >= raw), default=mag * 10)
    start = math.floor(lo / step) * step
    ticks, v = [], start
    while v <= hi + step * 0.01:
        if v >= lo - step * 0.01:
            ticks.append(round(v, 10))
        v += step
    return ticks


class TrendChart(Widget):
    """Gráfico de linhas com eixo de tempo, unidade, legenda, limites e faixa de estado.

    set_data(series=[(nome, [(t_epoch, valor), ...]), ...],
             limits=[(valor, rótulo), ...],
             band=[(t_epoch, bool), ...],   # ex.: compressor ligado (sombreado)
             t0=..., t1=..., relative=True)
    """
    title = StringProperty("")
    unit = StringProperty("")
    stale = BooleanProperty(False)

    def __init__(self, **kw):
        super().__init__(**kw)
        self.series, self.limits, self.band = [], [], []
        self.markers = []
        self.t0 = self.t1 = None
        self.relative = False
        self.band_label = ""
        self._trig = Clock.create_trigger(self.redraw)
        self.bind(pos=self._trig, size=self._trig, stale=self._trig)

    def set_data(self, series, limits=(), band=(), t0=None, t1=None, relative=False,
                 band_label="", markers=()):
        """markers: [(t_epoch, nivel, rótulo), ...] -> linhas verticais (eventos/comandos)."""
        self.series, self.limits, self.band = list(series), list(limits), list(band)
        self.t0, self.t1, self.relative, self.band_label = t0, t1, relative, band_label
        self.markers = list(markers)
        self._trig()

    def redraw(self, *_):
        c = self.canvas
        c.clear()
        ml, mr, mb, mt = 62, 14, 40, 30
        x0, y0 = self.x + ml, self.y + mb
        W, H = self.width - ml - mr, self.height - mb - mt
        if W < 20 or H < 20:
            return
        with c:
            Color(*T.SURFACE)
            Rectangle(pos=self.pos, size=self.size)
        ttex = _text(self.title, 14, True)
        _blit(c, ttex, self.x + 8, self.top - 14, "left")

        pts_all = [p for _, s in self.series for p in s if p[1] is not None]
        t1 = self.t1 if self.t1 is not None else time.time()
        t0 = self.t0 if self.t0 is not None else t1 - 300
        if t1 - t0 < 1:
            t1 = t0 + 1
        vals = [v for _, v in pts_all] + [v for v, _ in self.limits]
        lo, hi = (min(vals), max(vals)) if vals else (0.0, 1.0)
        pad = (hi - lo) * 0.1 or (abs(hi) * 0.1 or 1)
        lo, hi = lo - pad, hi + pad
        if min(vals or [1]) >= 0 and lo < 0:
            lo = 0.0

        def X(t):
            return x0 + (t - t0) / (t1 - t0) * W

        def Y(v):
            return y0 + (v - lo) / (hi - lo) * H

        # faixa de estado (ex.: compressor ligado)
        if self.band:
            with c:
                Color(*T.BAND)
                start = None
                for t, on in self.band + [(t1, False)]:
                    if on and start is None:
                        start = t
                    elif not on and start is not None:
                        a, b = max(X(start), x0), min(X(t), x0 + W)
                        if b > a:
                            Rectangle(pos=(a, y0), size=(b - a, H))
                        start = None
        # grade e eixo Y
        for v in _nice_ticks(lo, hi):
            yy = Y(v)
            with c:
                Color(*T.GRID)
                Line(points=[x0, yy, x0 + W, yy], width=1)
            _blit(c, _text(f"{v:g}", 11, color=T.TEXT_SOFT), x0 - 6, yy, "right")
        _blit(c, _text(self.unit, 11, True, T.TEXT_SOFT), self.x + 6, self.top - 34, "left")
        # eixo X
        span = t1 - t0
        nt = 6
        for i in range(nt + 1):
            t = t0 + span * i / nt
            xx = X(t)
            with c:
                Color(*T.GRID)
                Line(points=[xx, y0, xx, y0 + H], width=1)
            if self.relative:
                lab = f"{t - t1:.0f}"
            else:
                lab = datetime.fromtimestamp(t).strftime("%H:%M:%S" if span < 86400 else "%d/%m %H:%M")
            _blit(c, _text(lab, 11, color=T.TEXT_SOFT), xx, y0 - 10)
        xlabel = "tempo (s) — 0 = agora" if self.relative else ("hora" if span < 86400 else "data/hora")
        _blit(c, _text(xlabel, 11, True, T.TEXT_SOFT), x0 + W / 2, self.y + 8)
        # limites
        for v, lab in self.limits:
            if lo <= v <= hi:
                yy = Y(v)
                with c:
                    Color(*T.LIMIT_LINE)
                    Line(points=[x0, yy, x0 + W, yy], width=1.3, dash_length=6, dash_offset=4)
                _blit(c, _text(lab, 11, True, T.LIMIT_LINE), x0 + W - 4, yy + 8, "right")
        # eventos/comandos: linha vertical tracejada + número (igual ao da lista de eventos)
        for t, nivel, rot in self.markers:
            if t0 <= t <= t1:
                xx = X(t)
                col = T.ALARM if nivel == "alarme" else (T.WARN if nivel == "aviso" else T.INFO)
                with c:
                    Color(*col)
                    Line(points=[xx, y0, xx, y0 + H], width=1, dash_length=4, dash_offset=3)
                _blit(c, _text(rot, 10, True, col), xx + 2, y0 + H - 8, "left")
        # séries
        legend_x = self.x + 8 + ttex.size[0] + 24
        for i, (name, pts) in enumerate(self.series):
            col = T.STALE if self.stale else T.SERIES[i % len(T.SERIES)]
            line = []
            for t, v in pts:
                if v is None or t < t0 or t > t1:
                    continue
                line += [X(t), Y(v)]
            with c:
                Color(*col)
                if len(line) >= 4:
                    Line(points=line, width=1.6)
                elif len(line) == 2:
                    Ellipse(pos=(line[0] - 2, line[1] - 2), size=(4, 4))
                Line(points=[legend_x, self.top - 14, legend_x + 18, self.top - 14], width=2)
            tex = _text(name, 11, True, col)
            _blit(c, tex, legend_x + 22, self.top - 14, "left")
            legend_x += 30 + tex.size[0]
        if self.band and self.band_label:
            with c:
                Color(*T.BAND)
                Rectangle(pos=(legend_x, self.top - 20), size=(18, 12))
            _blit(c, _text(self.band_label, 11, color=T.TEXT_SOFT), legend_x + 22, self.top - 14, "left")
        if self.stale:
            _blit(c, _text("? DADOS DESATUALIZADOS", 12, True, T.STALE), x0 + W - 6, y0 + H - 12, "right")
        with c:
            Color(*T.BORDER)
            Line(rectangle=(x0, y0, W, H), width=1)
