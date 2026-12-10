"""KivyUI — camada de apresentação (ViewModel) do supervisório de pneumática.

Uso pela Application:
    ui = KivyUI(application)
    application.ui = ui
    ui.run()

Toda chamada vinda de outra thread (update, set_connection, log_event,
retorno do histórico) é repassada para a thread da interface com @mainthread,
então a tela nunca trava durante conexão, leitura ou gravação.
"""
import os
import time
from collections import deque
from datetime import datetime, timedelta

from kivy.app import App
from kivy.clock import Clock, mainthread
from kivy.core.window import Window
from kivy.lang import Builder
from kivy.properties import (BooleanProperty, DictProperty, ListProperty,
                             NumericProperty, ObjectProperty, StringProperty)
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.popup import Popup

from . import theme as T
from . import widgets  # noqa: F401  (registra os widgets no Factory)
from .tags import (CONFIRM_COMMANDS, DRIVERS, MOTORS, FREQ_MAX_HZ, FREQ_MIN_HZ, HISTORY_VARS,
                   P_ALARM_HI, P_MAX_DEFAULT, P_MIN_DEFAULT, P_SCALE_MAX, P_SCALE_MIN,
                   OUT_OF_SERVICE, RAMP_MAX_S, RAMP_MIN_S, TAGS, TREND_GROUPS, UNAVAILABLE)
from .state import PlantState
from .widgets import fmt_value

CMD_TIMEOUT_S = 10.0        # tempo máximo para o retorno confirmar um comando
TREND_KEEP_S = 1800         # quanto tempo de tendência fica em memória
KV_FILE = os.path.join(os.path.dirname(__file__), "pneumatica.kv")
PRESETS = {"CLP": ("10.15.30.182", 502), "SIMULADOR": ("127.0.0.1", 5020)}

AUTO_TXT = {
    "DISABLED": "DESATIVADO",
    "OFF": "AUTO · AGUARDANDO Pmín",
    "ON": "AUTO · COMPRIMINDO até Pmáx",
    "FAULT": "FALHA",
}


class ConfirmPopup(Popup):
    def __init__(self, title, text, on_yes, **kw):
        box = BoxLayout(orientation="vertical", padding=12, spacing=12)
        box.add_widget(Label(text=text, halign="center"))
        row = BoxLayout(size_hint_y=None, height=48, spacing=12)
        yes = Button(text="CONFIRMAR", bold=True)
        no = Button(text="Cancelar")
        row.add_widget(no)
        row.add_widget(yes)
        box.add_widget(row)
        super().__init__(title=title, content=box, size_hint=(None, None), size=(420, 220),
                         auto_dismiss=True, **kw)
        yes.bind(on_release=lambda *_: (self.dismiss(), on_yes()))
        no.bind(on_release=lambda *_: self.dismiss())


class KivyUI(App):
    title = "Supervisório · Compressor e Sistema Pneumático"

    # ---- dados de processo ----
    values = DictProperty({})
    stale = BooleanProperty(True)
    last_update = NumericProperty(0)
    last_update_txt = StringProperty("--:--:--")

    # ---- comunicação ----
    comm_state = StringProperty("DESCONECTADO")
    comm_msg = StringProperty("")
    env = StringProperty("SIMULADOR")
    host = StringProperty(PRESETS["SIMULADOR"][0])
    port = NumericProperty(PRESETS["SIMULADOR"][1])
    scan_s = NumericProperty(1.0)
    can_command = BooleanProperty(False)

    # ---- compressor ----
    running = ObjectProperty(None, allownone=True)
    motor_cmd = ObjectProperty(None, allownone=True)
    motor_cmd_txt = StringProperty("—")
    motor_fb_txt = StringProperty("—")
    motor_cmd_failed = BooleanProperty(False)
    driver_cmd = NumericProperty(0)
    driver_fb = NumericProperty(0)
    motor_sel_cmd = NumericProperty(0)    # motor pedido (1 verde, 2 azul)
    motor_sel_fb = NumericProperty(0)     # motor confirmado (co.tipo_motor)

    # ---- controle automático ----
    auto_state = StringProperty("DISABLED")
    auto_enabled = BooleanProperty(False)
    partidas = NumericProperty(0)
    p_min = NumericProperty(P_MIN_DEFAULT)
    p_max = NumericProperty(P_MAX_DEFAULT)
    pressure_alarm = BooleanProperty(False)
    pressostato = BooleanProperty(False)
    t_min_rest = NumericProperty(0)
    alarm_banner = StringProperty("")

    event_log = ListProperty([])
    theme_name = StringProperty(T.NOME)
    hist_preset = NumericProperty(60)     # botão de período selecionado no histórico (0 = manual)

    def __init__(self, application=None, **kw):
        super().__init__(**kw)
        self.application = application
        self.trend = {tag: deque() for tag in TAGS}
        self.run_band = deque()
        self.valve_cmd = {}          # n -> (aberta_solicitado, t)
        self.valve_failed = set()
        self._motor_cmd_t = 0.0
        self.trend_group = list(TREND_GROUPS)[1]
        self.unavailable = UNAVAILABLE
        self.out_of_service = OUT_OF_SERVICE
        self.trend_window = 300
        self.p_scale = (P_SCALE_MIN, P_SCALE_MAX)
        self.tags = TAGS
        self.trend_groups = TREND_GROUPS
        self.history_vars = HISTORY_VARS
        self.colors = T
        self.ramp_range = (RAMP_MIN_S, RAMP_MAX_S)
        self.freq_range = (FREQ_MIN_HZ, FREQ_MAX_HZ)
        self._motor_last = ""        # último comando manual já resolvido (texto)
        self._hist_last = None       # última consulta do histórico (para redesenhar)

    # ------------------------------------------------------------------ #
    # Ciclo de vida
    # ------------------------------------------------------------------ #
    def build(self):
        Window.clearcolor = T.BG
        Window.minimum_width, Window.minimum_height = 1100, 680
        root = Builder.load_file(KV_FILE)
        Clock.schedule_interval(self._tick, 0.5)
        Clock.schedule_interval(self._refresh_trends, 1.0)
        return root

    def set_theme(self, nome):
        """Troca o tema (claro/escuro) recriando as telas; dados e estado são mantidos."""
        if nome == self.theme_name or not self.root:
            return
        T.apply(nome)
        self.theme_name = nome
        Window.clearcolor = T.BG
        old = self.root
        tela = old.ids.sm.current
        conn = old.ids.conn.ids
        campos = (conn.host_in.text, conn.port_in.text, conn.scan_in.text)
        h = old.ids.hist.ids
        hist = (h.h_var.text, h.h_start.text, h.h_end.text, h.h_status.text)
        sub = old.ids.compd.ids.csm.current
        Builder.unload_file(KV_FILE)
        new = Builder.load_file(KV_FILE)
        Window.remove_widget(old)
        self.root = new
        Window.add_widget(new)
        new.ids.sm.current = tela
        c = new.ids.conn.ids
        c.host_in.text, c.port_in.text, c.scan_in.text = campos
        new.ids.compd.ids.csm.current = sub
        h = new.ids.hist.ids
        h.h_var.text, h.h_start.text, h.h_end.text, h.h_status.text = hist
        if self._hist_last:                 # redesenha a última consulta no gráfico novo
            self._render_history(*self._hist_last)
        self._sync_equipment()
        self._refresh_trends()
        self.log_event(f"Tema {nome.upper()} aplicado")

    def on_start(self):
        self.log_event("Supervisório iniciado")

    def on_stop(self):
        if self.application and hasattr(self.application, "stop"):
            try:
                self.application.stop()
            except Exception:
                pass

    # ------------------------------------------------------------------ #
    # API chamada pela Application (thread-safe)
    # ------------------------------------------------------------------ #
    @mainthread
    def update(self, state):
        """Único ponto de entrada da Application: recebe um PlantState (ver state.py).

        Atualiza conexão, eventos, controle e, se a comunicação estiver OK, as medições.
        (Também aceita um dict {tag: valor}, útil em testes.)
        """
        if isinstance(state, PlantState):
            c = state.conexao
            self.set_connection(c.estado, c.ambiente, c.host, c.porta, c.mensagem)
            for nivel, texto in state.eventos:
                self.log_event(texto, nivel)
            if c.estado != "CONECTADO":
                # sem comunicação: mantém os últimos valores (marcados com "?")
                self._apply({k: v for k, v in state.flat(("controle",)).items()})
                return
            readings = state.flat()
        else:
            readings = dict(state)
        self._apply(readings, measured=True)

    def _apply(self, readings, measured=False):
        if not measured:
            self._apply_control(readings)
            return
        now = time.time()
        new = dict(self.values)
        new.update(readings)
        self.values = new
        self.last_update = now
        self.last_update_txt = datetime.fromtimestamp(now).strftime("%H:%M:%S")
        self.stale = False

        for tag, v in readings.items():
            if tag in self.trend and isinstance(v, (int, float)):
                dq = self.trend[tag]
                dq.append((now, float(v)))
                while dq and dq[0][0] < now - TREND_KEEP_S:
                    dq.popleft()

        # estados derivados
        st = [readings.get(k, self.values.get(k)) for k in ("status_ats48", "status_atv31", "status_tesys")]
        if any(s is not None for s in st):
            run = any(bool(s) for s in st if s is not None)
            if self.running is not None and run != self.running:
                quem = "automático" if self.auto_enabled else "retorno"
                self.log_event(f"Compressor {'LIGADO' if run else 'DESLIGADO'} ({quem})")
            self.running = run
        self._resolve_motor_cmd()
        self._resolve_valve_cmds()
        self.run_band.append((now, bool(self.running)))
        while self.run_band and self.run_band[0][0] < now - TREND_KEEP_S:
            self.run_band.popleft()
        if "indica_driver" in readings:
            self.driver_fb = int(readings["indica_driver"] or 0)
        if "tipo_motor" in readings and readings["tipo_motor"] is not None:
            novo = int(readings["tipo_motor"] or 0)
            if novo != self.motor_sel_fb and self.motor_sel_fb:
                self.log_event(f"Motor {self.motor_name(novo)} selecionado (retorno)")
            self.motor_sel_fb = novo
        self._apply_control(readings)
        self._check_alarms()
        self._sync_equipment()

    def _apply_control(self, readings):
        if "auto_state" in readings:
            if readings["auto_state"] != self.auto_state:
                self.log_event(f"Controle automático: {AUTO_TXT.get(readings['auto_state'], readings['auto_state'])}",
                               "alarme" if readings["auto_state"] == "FAULT" else "info")
            self.auto_state = readings["auto_state"]
            self.auto_enabled = self.auto_state != "DISABLED"
            if self.auto_enabled and self.motor_cmd is not None:
                # o automático assume o compressor: descarta pedido manual pendente
                self.motor_cmd, self.motor_cmd_failed, self._motor_last = None, False, ""
        if "pressostato" in readings:
            self.pressostato = bool(readings["pressostato"])
        if "t_min_restante" in readings:
            self.t_min_rest = float(readings["t_min_restante"] or 0)
        if "partidas" in readings:
            self.partidas = int(readings["partidas"])
        if "p_min" in readings:
            self.p_min = float(readings["p_min"])
        if "p_max" in readings:
            self.p_max = float(readings["p_max"])

    @mainthread
    def set_connection(self, state, env=None, host=None, port=None, message=""):
        prev = self.comm_state
        self.comm_state = state
        self.comm_msg = message
        if env:
            self.env = env
        if host:
            self.host = host
        if port:
            self.port = int(port)
        if state != prev:
            lvl = "alarme" if state == "FALHA" else "info"
            self.log_event(f"Comunicação: {state} {message}".strip(), lvl)
        if state != "CONECTADO":
            self.stale = True
        self._update_permissions()

    @mainthread
    def log_event(self, text, level="info"):
        ts = datetime.now().strftime("%H:%M:%S")
        # (hora, nível, texto, instante) — o instante serve para cruzar com o histórico
        self.event_log = [(ts, level, text, time.time())] + self.event_log[:499]

    # ------------------------------------------------------------------ #
    # Formatação para o .kv
    # ------------------------------------------------------------------ #
    def fv(self, tag, *_):
        """Valor formatado com unidade (passe app.values / app.stale no kv para rebind)."""
        v = self.values.get(tag)
        u = TAGS[tag].unit if tag in TAGS else ""
        txt = fmt_value(tag, v)
        if v is not None and self.stale:
            txt = "? " + txt
        return f"{txt} {u}".strip()

    def driver_name(self, n, *_):
        return DRIVERS.get(int(n or 0), "—")

    def motor_name(self, n, *_):
        return MOTORS.get(int(n or 0), "—")

    def auto_txt(self, s, *_):
        return AUTO_TXT.get(s, s)

    def ev_color(self, level):
        return {"alarme": T.ALARM, "aviso": T.WARN, "info": T.TEXT}.get(level, T.TEXT)

    # ------------------------------------------------------------------ #
    # Supervisão local: dado desatualizado, timeout de comando, alarmes
    # ------------------------------------------------------------------ #
    def _tick(self, *_):
        now = time.time()
        limit = max(3 * self.scan_s, 3.0)
        stale = self.comm_state != "CONECTADO" or (now - self.last_update) > limit
        if stale and not self.stale and self.last_update:
            self.log_event("Leituras desatualizadas (sem dados novos)", "aviso")
        self.stale = stale
        # timeout de comando do motor
        if self.motor_cmd is not None and self.motor_cmd != self.running and not self.motor_cmd_failed:
            if now - self._motor_cmd_t > CMD_TIMEOUT_S:
                self.motor_cmd_failed = True
                self.log_event("Comando do compressor sem confirmação do equipamento", "alarme")
        self._resolve_valve_cmds()
        for n, (want, t) in list(self.valve_cmd.items()):
            if now - t > CMD_TIMEOUT_S and n not in self.valve_failed:
                self.valve_failed.add(n)
                self.log_event(f"XV-{n}: comando sem confirmação", "alarme")
        self._update_permissions()
        self._check_alarms()
        self._sync_equipment()

    def _update_permissions(self):
        self.can_command = self.comm_state == "CONECTADO" and not self.stale

    def _check_alarms(self):
        p = self.values.get("pressao")
        msgs = []
        # alarme de pressão: pressostato ou limite de segurança fixo (NÃO o Pmáx da histerese,
        # que é ajuste de operação; passar um pouco do Pmáx é normal no automático)
        self.pressure_alarm = bool(self.values.get("pressostato")) or (
            p is not None and p > P_ALARM_HI)
        if self.comm_state != "CONECTADO":
            msgs.append(f"COMUNICAÇÃO {self.comm_state} — leituras desatualizadas, comandos bloqueados")
        elif self.stale:
            msgs.append("SEM DADOS NOVOS — leituras desatualizadas, comandos bloqueados")
        if self.values.get("pressostato"):
            msgs.append("PRESSOSTATO: PRESSÃO ALTA")
        elif p is not None and p > P_ALARM_HI:
            msgs.append(f"PRESSÃO MUITO ALTA ({p:.2f} kgf/cm²)")
        if self.motor_cmd_failed:
            msgs.append("COMPRESSOR NÃO CONFIRMOU O COMANDO")
        if self.valve_failed:
            msgs.append("VÁLVULA SEM CONFIRMAÇÃO: " + ", ".join(f"XV-{n}" for n in sorted(self.valve_failed)))
        for tag in ("temp_r", "temp_s", "temp_t", "temp_carc"):
            v, hi = self.values.get(tag), TAGS[tag].hi
            if v is not None and hi is not None and v > hi:
                msgs.append(f"{TAGS[tag].desc.upper()} ALTA")
        if self.auto_state == "FAULT":
            msgs.append("CONTROLE AUTOMÁTICO EM FALHA")
        self.alarm_banner = "   |   ".join(msgs)

    def _sync_equipment(self):
        if not self.root:
            return
        ids = self.root.ids.op.ids
        stale = self.stale
        for n in range(1, 7):
            w = ids[f"xv{n}"]
            if f"xv{n}" in OUT_OF_SERVICE:
                w.out_of_service, w.state, w.cmd = True, None, None
                continue
            got = self.values.get(f"xv{n}")
            w.state = None if got is None else bool(got)
            w.cmd = self.valve_cmd[n][0] if n in self.valve_cmd else None
            w.cmd_failed = n in self.valve_failed
            w.stale = stale
            w.enabled = self.can_command
        comp = ids.comp
        comp.state = self.running
        comp.cmd = self.motor_cmd
        comp.cmd_failed = self.motor_cmd_failed
        comp.stale = stale
        # textos comando x retorno
        if self.motor_cmd is None:
            self.motor_cmd_txt = self._motor_last or "—"
        else:
            self.motor_cmd_txt = "LIGAR" if self.motor_cmd else "DESLIGAR"
            self.motor_cmd_txt += "  (SEM CONFIRMAÇÃO)" if self.motor_cmd_failed else "  (enviado, aguardando)"
        self.motor_fb_txt = "—" if self.running is None else ("LIGADO" if self.running else "DESLIGADO")

    def _resolve_valve_cmds(self):
        """Pedido de válvula confirmado pela leitura (update): sai da lista de pendentes."""
        for n, (want, _t) in list(self.valve_cmd.items()):
            got = self.values.get(f"xv{n}")
            if got is not None and bool(got) == want:
                self.log_event(f"XV-{n} {'ABERTA' if want else 'FECHADA'} (retorno)")
                del self.valve_cmd[n]
                self.valve_failed.discard(n)

    def _resolve_motor_cmd(self):
        """Pedido manual confirmado pelo update(): para de acompanhar (não gera alarme depois)."""
        if self.motor_cmd is not None and self.running == self.motor_cmd:
            self._motor_last = ("LIGAR" if self.motor_cmd else "DESLIGAR") + "  (confirmado)"
            self.motor_cmd, self.motor_cmd_failed = None, False

    # ------------------------------------------------------------------ #
    # Ações do operador
    # ------------------------------------------------------------------ #
    def _app(self, method, *args):
        if not self.application:
            self.log_event(f"(sem Application) {method}{args}", "aviso")
            return False
        try:
            getattr(self.application, method)(*args)
            return True
        except Exception as e:  # nunca derrubar a tela por erro da camada inferior
            self.log_event(f"Erro em {method}: {e}", "alarme")
            return False

    def _blocked(self):
        if not self.can_command:
            self.log_event("Comando bloqueado: sem comunicação válida", "aviso")
            return True
        return False

    def ask_motor(self, on):
        if self._blocked():
            return
        if self.auto_enabled:
            self.log_event("Comando manual bloqueado: controle automático ativo", "aviso")
            return
        # só exige o motor quando a Application informa o motor (co.tipo_motor); a versão
        # atual da Application ainda não lê esse registrador
        if on and "tipo_motor" in self.values and self.values.get("tipo_motor") is not None \
                and not (self.motor_sel_fb or self.motor_sel_cmd):
            self.log_event("Selecione o motor (verde ou azul) antes de ligar", "aviso")
            return
        if on and self.driver_cmd and self.driver_cmd != self.driver_fb:
            # a Application liga a partida que o CLP CONFIRMOU (indica_driver); se ainda não
            # confirmou a troca, o LIGAR iria para a partida antiga
            self.log_event("Aguardando o CLP confirmar a partida selecionada", "aviso")
            return
        if on and self.auto_state == "FAULT":
            self.log_event("Automático em FALHA: reconheça a falha antes de comandar", "aviso")
            return
        if on and not self.driver_fb and not self.driver_cmd:
            self.log_event("Selecione o tipo de partida antes de ligar", "aviso")
            return
        if CONFIRM_COMMANDS:
            txt = "LIGAR o compressor?" if on else "DESLIGAR o compressor?"
            ConfirmPopup("Comando do compressor", txt, lambda: self._do_motor(on)).open()
        else:
            self._do_motor(on)

    def _do_motor(self, on):
        if self.running is not None and self.running == on:
            self.log_event(f"Compressor já está {'LIGADO' if on else 'DESLIGADO'}", "aviso")
            return
        if self._app("start_compressor" if on else "stop_compressor"):
            self.motor_cmd, self._motor_cmd_t, self.motor_cmd_failed = on, time.time(), False
            self.log_event(f"Solicitado: {'LIGAR' if on else 'DESLIGAR'} compressor")
            self._sync_equipment()

    def reset_driver(self):
        if self._blocked():
            return
        if self._app("reset_driver"):
            self.motor_cmd_failed = False
            self.motor_cmd = None
            self.log_event("Solicitado: RESET da partida")

    def select_driver(self, n):
        if self._blocked():
            return
        if self.running:
            self.log_event("Troca de partida só com o compressor desligado", "aviso")
            return
        if self._app("select_driver", n):
            self.driver_cmd = n
            self.log_event(f"Solicitado: partida {DRIVERS[n]}")

    def select_motor(self, n):
        if self._blocked():
            return
        if self.running:
            self.log_event("Troca de motor só com o compressor desligado", "aviso")
            return
        if not hasattr(self.application, "select_motor"):
            self.log_event("Seleção de motor ainda não disponível na Application", "aviso")
            return
        if self._app("select_motor", n):
            self.motor_sel_cmd = n
            self.log_event(f"Solicitado: motor {MOTORS[n]}")

    def set_all_valves(self, aberta):
        """Abre ou fecha de uma vez todas as válvulas disponíveis (para ensaios)."""
        if self._blocked():
            return
        alvo = [n for n in range(1, 7)
                if f"xv{n}" not in UNAVAILABLE and f"xv{n}" not in OUT_OF_SERVICE
                and n not in self.valve_cmd and self.values.get(f"xv{n}") != aberta]
        if not alvo:
            self.log_event(f"Todas as válvulas já estão {'ABERTAS' if aberta else 'FECHADAS'}", "aviso")
            return
        self.log_event(f"Solicitado: {'ABRIR' if aberta else 'FECHAR'} todas as válvulas")
        for n in alvo:
            if self._app("set_valve", n, aberta):
                self.valve_cmd[n] = (aberta, time.time())
                self.valve_failed.discard(n)
        self._sync_equipment()

    def apply_ramps(self, acc, dcc):
        if self._blocked():
            return
        acc, dcc = int(round(acc)), int(round(dcc))
        lo, hi = self.ramp_range
        if not (lo <= acc <= hi and lo <= dcc <= hi):
            self.log_event(f"Rampas fora da faixa ({lo}–{hi} s)", "aviso")
            return
        if self._app("set_ramps", acc, dcc):
            self.log_event(f"Solicitado: rampas acel. {acc} s / desacel. {dcc} s")

    def apply_freq(self, hz):
        if self._blocked():
            return
        hz = round(float(hz), 1)
        lo, hi = self.freq_range
        if not (lo <= hz <= hi):
            self.log_event(f"Frequência fora da faixa ({lo:g}–{hi:g} Hz)", "aviso")
            return
        if self._app("set_inverter_freq", hz):
            self.log_event(f"Solicitado: frequência do inversor {hz:.1f} Hz")

    def show_out_of_service(self, tag):
        """Equipamento com defeito: só informa, nunca envia comando."""
        nome = tag.upper().replace("XV", "XV-").replace("FV", "FV-")
        self.log_event(f"{nome} fora de operação (defeito na bancada): comando não enviado", "aviso")
        box = BoxLayout(orientation="vertical", padding=12, spacing=12)
        box.add_widget(Label(text=f"{nome} está FORA DE OPERAÇÃO\n(defeito na bancada).\n\n"
                                  "Nenhum comando é enviado para este equipamento.",
                             halign="center"))
        ok = Button(text="OK", bold=True, size_hint_y=None, height=44)
        box.add_widget(ok)
        pop = Popup(title=nome, content=box, size_hint=(None, None), size=(380, 230))
        ok.bind(on_release=lambda *_: pop.dismiss())
        pop.open()

    def valve_pressed(self, n):
        tag = f"xv{n}"
        if tag in UNAVAILABLE:
            return
        if tag in OUT_OF_SERVICE:
            self.show_out_of_service(tag)
            return
        if self._blocked():
            return
        cur = self.values.get(f"xv{n}")
        want = not bool(cur) if cur is not None else True
        if n in self.valve_cmd:
            self.log_event(f"XV-{n}: aguardando retorno do comando anterior", "aviso")
            return
        if CONFIRM_COMMANDS:
            txt = f"{'ABRIR' if want else 'FECHAR'} a válvula XV-{n}?"
            ConfirmPopup(f"Válvula XV-{n}", txt, lambda: self._do_valve(n, want)).open()
        else:
            self._do_valve(n, want)

    def _do_valve(self, n, want):
        if self._app("set_valve", n, want):
            self.valve_cmd[n] = (want, time.time())
            self.valve_failed.discard(n)
            self.log_event(f"Solicitado: {'ABRIR' if want else 'FECHAR'} XV-{n}")
            self._sync_equipment()

    def apply_limits(self, pmin_txt, pmax_txt):
        try:
            pmin, pmax = float(pmin_txt.replace(",", ".")), float(pmax_txt.replace(",", "."))
        except ValueError:
            self.log_event("Limites inválidos: use números (ex.: 5,0)", "aviso")
            return
        lo, hi = self.p_scale
        if not (lo <= pmin < pmax <= hi):
            self.log_event(f"Limites inválidos: exige {lo:g} ≤ Pmín < Pmáx ≤ {hi:g}", "aviso")
            return
        if pmax - pmin < 0.3:
            self.log_event("Histerese muito pequena (mín. 0,3 kgf/cm²)", "aviso")
            return
        if self._app("set_pressure_limits", pmin, pmax):
            self.p_min, self.p_max = pmin, pmax
            self.log_event(f"Faixa de operação: {pmin:.2f} a {pmax:.2f} kgf/cm²")

    def recover_fault(self):
        """Reconhece a falha do automático (FAULT -> DISABLED). Sem isso, o modo manual
        fica travado depois de qualquer falha (pressostato ou comunicação)."""
        if self._app("recover_fault"):
            self.log_event("Solicitado: reconhecer falha do controle automático")

    def toggle_auto(self):
        if self.auto_state == "FAULT":
            self.recover_fault()
            return
        if not self.auto_enabled and self._blocked():
            return
        want = not self.auto_enabled
        if want and not (self.driver_fb or self.driver_cmd):
            self.log_event("Selecione o tipo de partida antes do modo automático", "aviso")
            return
        if CONFIRM_COMMANDS:
            txt = ("ATIVAR o controle automático por faixa de pressão?\n"
                   f"Liga em {self.p_min:.2f} e desliga em {self.p_max:.2f} kgf/cm²") if want \
                else "DESATIVAR o controle automático?"
            ConfirmPopup("Controle automático", txt, lambda: self._do_auto(want)).open()
        else:
            self._do_auto(want)

    def _do_auto(self, want):
        if self._app("set_auto", want):
            self.log_event(f"Solicitado: {'ATIVAR' if want else 'DESATIVAR'} automático")

    def reset_counter(self):
        if self._app("reset_start_counter"):
            self.log_event("Contador de partidas zerado")

    # ---- conexão ----
    def choose_env(self, env):
        self.env = env
        h, p = PRESETS[env]
        scr = self.root.ids.conn.ids
        scr.host_in.text, scr.port_in.text = h, str(p)

    def do_connect(self, host, port_txt, scan_txt):
        try:
            port, scan = int(port_txt), float(scan_txt.replace(",", "."))
            if not (0.2 <= scan <= 60):
                raise ValueError
        except ValueError:
            self.log_event("Parâmetros de conexão inválidos (porta inteira, scan 0,2–60 s)", "aviso")
            return
        self.host, self.port, self.scan_s = host.strip(), port, scan
        self.set_connection("CONECTANDO", self.env, self.host, port)
        self._app("connect", self.host, port, scan, self.env)

    def do_disconnect(self):
        self._app("disconnect")

    # ------------------------------------------------------------------ #
    # Tendências
    # ------------------------------------------------------------------ #
    def set_trend_group(self, g):
        self.trend_group = g
        self._refresh_trends()

    def set_trend_window(self, s):
        self.trend_window = s
        self._refresh_trends()

    def _refresh_trends(self, *_):
        if not self.root:
            return
        now = time.time()
        band = list(self.run_band)
        tr = self.root.ids.trend.ids
        w = self.trend_window
        tr.chart_p.stale = tr.chart_g.stale = self.stale
        tr.chart_p.set_data([("PIT-01", list(self.trend["pressao"]))],
                            limits=[(self.p_min, f"Pmín {self.p_min:.2f}"), (self.p_max, f"Pmáx {self.p_max:.2f}")],
                            band=band, t0=now - w, t1=now, band_label="compressor ligado")
        tags = TREND_GROUPS[self.trend_group]
        tr.chart_g.title = self.trend_group
        tr.chart_g.unit = TAGS[tags[0]].unit
        tr.chart_g.set_data([(TAGS[t].label, list(self.trend[t])) for t in tags], t0=now - w, t1=now)

    # ------------------------------------------------------------------ #
    # Histórico
    # ------------------------------------------------------------------ #
    def history_preset(self, minutes):
        self.hist_preset = minutes
        ids = self.root.ids.hist.ids
        # fim arredondado para o PRÓXIMO minuto, para incluir as leituras do minuto atual
        end = datetime.now().replace(second=0, microsecond=0) + timedelta(minutes=1)
        ids.h_end.text = end.strftime("%d/%m/%Y %H:%M")
        ids.h_start.text = (end - timedelta(minutes=minutes)).strftime("%d/%m/%Y %H:%M")

    def history_query(self, label, start_txt, end_txt):
        tag = next((t for t in HISTORY_VARS if self.hist_label(t) == label), None)
        if tag is None:
            self.log_event("Escolha a variável", "aviso")
            return
        try:
            t0 = datetime.strptime(start_txt.strip(), "%d/%m/%Y %H:%M")
            t1 = datetime.strptime(end_txt.strip(), "%d/%m/%Y %H:%M")
            if t1 <= t0:
                raise ValueError
        except ValueError:
            self.root.ids.hist.ids.h_status.text = "Intervalo inválido. Formato: dd/mm/aaaa hh:mm (início < fim)"
            return
        self.root.ids.hist.ids.h_status.text = "Consultando…"
        self._app("query_history", tag, t0, t1,
                  lambda pts, err=None: self._history_result(tag, t0, t1, pts, err))

    def hist_label(self, tag):
        i = TAGS[tag]
        return f"{i.label} — {i.desc} ({i.unit})"

    @mainthread
    def _history_result(self, tag, t0, t1, pts, err):
        ids = self.root.ids.hist.ids
        if err:
            ids.h_status.text = f"Erro na consulta: {err}"
            return
        self._hist_last = (tag, t0, t1, pts)
        self._render_history(tag, t0, t1, pts)

    def _render_history(self, tag, t0, t1, pts):
        ids = self.root.ids.hist.ids
        info = TAGS[tag]
        series = [(p[0].timestamp(), p[1]) for p in pts]
        ids.h_chart.title = f"{info.label} — {info.desc}"
        ids.h_chart.unit = info.unit
        # eventos/comandos da sessão dentro do intervalo: numerados no gráfico e na lista ao lado
        a_, b_ = t0.timestamp(), t1.timestamp()
        evs = sorted((e for e in self.event_log if len(e) > 3 and a_ <= e[3] <= b_), key=lambda e: e[3])
        markers = [(e[3], e[1], str(i + 1)) for i, e in enumerate(evs)]
        ids.h_chart.set_data([(info.label, series)], t0=a_, t1=b_, relative=False, markers=markers)
        ids.h_events.data = [{"text": f"{i + 1}.  {datetime.fromtimestamp(e[3]):%d/%m %H:%M:%S}  {e[2]}",
                              "color": self.ev_color(e[1]), "bold": e[1] == "alarme"}
                             for i, e in enumerate(evs)]
        ids.h_events_title.text = (f"EVENTOS NO PERÍODO ({len(evs)})" if evs
                                   else "EVENTOS NO PERÍODO (nenhum nesta sessão)")
        if pts:
            vs = [p[1] for p in pts]
            ids.h_status.text = (f"{len(pts)} registros  ·  mín {min(vs):.{info.decimals}f}  ·  "
                                 f"média {sum(vs) / len(vs):.{info.decimals}f}  ·  "
                                 f"máx {max(vs):.{info.decimals}f} {info.unit}")
        else:
            ids.h_status.text = "Nenhum registro no intervalo."
        step = max(1, len(pts) // 300)
        ids.h_table.data = [{"text": f"{p[0]:%d/%m/%Y %H:%M:%S}    {p[1]:.{info.decimals}f} {info.unit}"}
                            for p in pts[::step]]
        ids.h_table_title.text = f"Data/hora    {info.label} ({info.unit})" + (
            f"   [1 a cada {step}]" if step > 1 else "")


def run(application=None):
    KivyUI(application).run()
