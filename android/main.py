from __future__ import annotations

import math
import threading
from kivy.app import App
from kivy.clock import Clock
from kivy.core.clipboard import Clipboard
from kivy.graphics import Color, Ellipse, Line, Rectangle, RoundedRectangle
from kivy.animation import Animation
from kivy.metrics import dp
from kivy.core.window import Window
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget
from kivy.uix.popup import Popup

from jarvis_mobile.engine import MobileEngine
from jarvis_mobile.voice import AndroidVoice
from jarvis_mobile.notifications import AndroidReminderScheduler
from jarvis_mobile.online import OnlineAssistant, OnlineAssistantError
from jarvis_mobile.desktop_link import DesktopLink, DesktopLinkError


class ReactorCore(Widget):
    """Lightweight animated HUD core drawn with Kivy primitives (no GPU assets)."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.phase = 0.0
        self._animation_event = None
        self.bind(pos=self.redraw, size=self.redraw)
        self.resume_animation()

    def pause_animation(self):
        if self._animation_event is not None:
            self._animation_event.cancel()
            self._animation_event = None

    def resume_animation(self):
        if self._animation_event is None:
            self._animation_event = Clock.schedule_interval(self._tick, 1 / 30)

    def _tick(self, dt):
        self.phase = (self.phase + dt * 42.0) % 360.0
        self.redraw()

    def redraw(self, *_):
        self.canvas.clear()
        cx, cy = self.center
        radius = min(self.width, self.height) * 0.37
        pulse = 1.0 + 0.035 * math.sin(math.radians(self.phase * 2.0))
        with self.canvas:
            Color(0.04, 0.62, 0.92, 0.08)
            Ellipse(pos=(cx - radius * 1.35, cy - radius * 1.35),
                    size=(radius * 2.7, radius * 2.7))
            Color(0.08, 0.72, 1.0, 0.72)
            Line(circle=(cx, cy, radius * 1.18, self.phase, self.phase + 235), width=1.15)
            Color(0.18, 0.9, 1.0, 0.5)
            Line(circle=(cx, cy, radius * 0.96, -self.phase * 0.7,
                         270 - self.phase * 0.7), width=1.0)
            Color(0.08, 0.55, 0.9, 0.75)
            Line(circle=(cx, cy, radius * 0.72), width=1.0)
            for index in range(12):
                angle = math.radians(self.phase + index * 30)
                inner = radius * 0.82
                outer = radius * (0.91 if index % 3 == 0 else 0.87)
                Line(points=[
                    cx + math.cos(angle) * inner, cy + math.sin(angle) * inner,
                    cx + math.cos(angle) * outer, cy + math.sin(angle) * outer,
                ], width=1.1)
            Color(0.12, 0.72, 1.0, 0.22)
            Ellipse(pos=(cx - radius * 0.53 * pulse, cy - radius * 0.53 * pulse),
                    size=(radius * 1.06 * pulse, radius * 1.06 * pulse))
            Color(0.22, 0.88, 1.0, 0.95)
            Ellipse(pos=(cx - radius * 0.34, cy - radius * 0.34),
                    size=(radius * 0.68, radius * 0.68))
            Color(0.02, 0.12, 0.22, 1)
            Ellipse(pos=(cx - radius * 0.27, cy - radius * 0.27),
                    size=(radius * 0.54, radius * 0.54))
            Color(0.42, 0.94, 1.0, 0.95)
            Line(circle=(cx, cy, radius * 0.2), width=1.1)


class HoloPanel(BoxLayout):
    """Layered translucent panel with a luminous edge for the mobile HUD."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._surface = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(16)])
        self._edge = Line(rounded_rectangle=(self.x, self.y, self.width, self.height, dp(16)), width=1.1)
        self._highlight = Line(points=[], width=1.0)
        with self.canvas.before:
            Color(0.025, 0.11, 0.18, 0.76)
            self.canvas.before.add(self._surface)
        with self.canvas.after:
            Color(0.15, 0.72, 0.96, 0.55)
            self.canvas.after.add(self._edge)
            Color(0.45, 0.9, 1.0, 0.55)
            self.canvas.after.add(self._highlight)
        self.bind(pos=self._sync_shape, size=self._sync_shape)

    def _sync_shape(self, *_):
        self._surface.pos = self.pos
        self._surface.size = self.size
        self._edge.rounded_rectangle = (self.x, self.y, self.width, self.height, dp(16))
        inset = dp(14)
        self._highlight.points = [self.x + inset, self.top - dp(1), self.right - inset, self.top - dp(1)]


class JarvisMobileApp(App):
    title = "JARVIS MOBILE"

    def build(self):
        # Android's default soft input can cover dialogs instead of resizing them.
        Window.softinput_mode = "resize"
        self.engine = MobileEngine(self.user_data_dir)
        self.online_assistant = None
        self.online_endpoint = OnlineAssistant.DEFAULT_ENDPOINT
        self.online_model = OnlineAssistant.DEFAULT_MODEL
        self.online_history = []
        self.online_busy = False
        self.online_generation = 0
        self.desktop_link = None
        self.desktop_url = ""
        self.desktop_busy = False
        self.reminder_scheduler = None
        self.voice = AndroidVoice(
            on_text=lambda value: Clock.schedule_once(lambda _dt: self._on_voice(value), 0),
            on_status=lambda value: Clock.schedule_once(lambda _dt: self._status(value), 0),
        )

        root = BoxLayout(orientation="vertical", padding=(dp(10), dp(10)), spacing=dp(7))
        with root.canvas.before:
            Color(0.008, 0.018, 0.043, 1)
            self._bg = Rectangle(pos=root.pos, size=root.size)
        root.bind(pos=self._sync_bg, size=self._sync_bg)

        header = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(10))
        brand = BoxLayout(orientation="vertical", spacing=0)
        brand.add_widget(Label(
            text="[b]J.A.R.V.I.S.[/b]", markup=True, font_size="24sp",
            color=(0.78, 0.94, 1, 1), halign="left",
        ))
        brand.add_widget(Label(
            text="[color=36cfff]MOBILE COMMAND SYSTEM[/color]",
            markup=True, font_size="9sp", halign="left",
        ))
        header.add_widget(brand)
        self.pc_button = Button(
            text="PC  /  OFFLINE", size_hint_x=None, width=dp(112),
            background_normal="", background_down="",
            background_color=(0.035, 0.13, 0.2, 1),
            color=(0.35, 0.82, 0.95, 1), font_size="10sp",
        )
        self.pc_button.bind(on_release=lambda *_: self._open_desktop_settings())
        header.add_widget(self.pc_button)
        root.add_widget(header)

        self.status = Label(
            text="\u25cf SISTEMA PRONTO  /  N\u00daCLEO LOCAL", color=(0.3, 0.89, 1, 1),
            size_hint_y=None, height=dp(24), font_size="10sp", halign="left",
        )
        root.add_widget(self.status)
        self.reminder_scheduler = AndroidReminderScheduler(
            on_status=lambda value: Clock.schedule_once(
                lambda _dt: self._status(value), 0
            )
        )

        self.reactor_core = ReactorCore(size_hint_y=None, height=dp(205))
        self.quick_commands = (
            ("HORA", "que horas s\u00e3o"),
            ("DATA", "que dia \u00e9 hoje"),
            ("TAREFAS", "listar tarefas"),
            ("LEMBRETES", "listar lembretes"),
            ("BATERIA", "n\u00edvel da bateria"),
            ("NOVA NOTA", "__new_note__"),
        )
        self.feed = Label(
            text="[b][color=42d9ff]JARVIS[/color][/b]" + chr(10) + "N\u00facleo m\u00f3vel ativo. Selecione uma tela ou inicie um comando.",
            markup=True, halign="left", valign="top", size_hint_y=None,
            color=(0.82, 0.91, 1, 1), font_size="14sp",
        )
        self.feed.bind(
            width=lambda instance, value: setattr(instance, "text_size", (value, None)),
            texture_size=lambda instance, value: setattr(instance, "height", value[1] + dp(20)),
        )
        self.entry = TextInput(
            hint_text="Digite um comando para o JARVIS...", multiline=False,
            size_hint_y=1, font_size="15sp",
            background_normal="", background_active="",
            background_color=(0.035, 0.095, 0.15, 1),
            foreground_color=(0.9, 0.97, 1, 1),
            hint_text_color=(0.38, 0.58, 0.7, 1),
            cursor_color=(0.2, 0.85, 1, 1), padding=(dp(11), dp(12)),
        )
        self.entry.bind(on_text_validate=lambda *_: self._send())

        self.view_host = BoxLayout(orientation="vertical", spacing=dp(8))
        root.add_widget(self.view_host)
        self.nav = BoxLayout(size_hint_y=None, height=dp(58), spacing=dp(6), padding=(dp(2), dp(2)))
        for key, title, glyph in (
            ("home", "INICIO", "⌂"),
            ("commands", "COMANDOS", "◇"),
            ("chat", "CONVERSA", "◉"),
            ("system", "SISTEMA", "⚙"),
        ):
            tab = Button(
                text=f"[size=19sp][color=48d9ff]{glyph}[/color][/size]\n[size=9sp]{title}[/size]",
                markup=True, background_normal="", background_down="",
                background_color=(0.022, 0.075, 0.12, 0.9),
                color=(0.56, 0.77, 0.86, 1), font_size="9sp",
            )
            tab.bind(on_release=lambda _button, view=key: self._show_view(view))
            self.nav.add_widget(tab)
        root.add_widget(self.nav)
        self._show_view("home")
        return root

    def _scroll_page(self, content):
        content.size_hint_y = None
        content.bind(minimum_height=content.setter("height"))
        scroll = ScrollView(do_scroll_x=False, bar_width=dp(3), scroll_type=["bars", "content"])
        scroll.add_widget(content)
        return scroll

    def _holo_button(self, title, subtitle, callback, height=dp(92)):
        button = Button(
            text=f"[size=13sp][b]{title}[/b][/size]\n[size=10sp][color=83aebe]{subtitle}[/color][/size]",
            markup=True, size_hint_y=None, height=height,
            background_normal="", background_down="",
            background_color=(0.025, 0.13, 0.2, 0.94),
            color=(0.62, 0.93, 1, 1), font_size="12sp",
            halign="center", valign="middle",
        )
        button.bind(on_release=lambda *_: callback())
        return button

    def _show_view(self, name):
        if not hasattr(self, "view_host"):
            return
        self.current_view = name
        # These widgets are reused between screens, so detach them from the
        # previous page before clearing that page's container.
        if getattr(self, "feed", None) is not None and self.feed.parent is not None:
            self.feed.parent.remove_widget(self.feed)
        if getattr(self, "entry", None) is not None and self.entry.parent is not None:
            self.entry.parent.remove_widget(self.entry)
        self.view_host.clear_widgets()
        builders = {
            "home": self._build_home_view,
            "commands": self._build_commands_view,
            "chat": self._build_chat_view,
            "system": self._build_system_view,
        }
        if name == "home" and self.reactor_core.parent is not None:
            self.reactor_core.parent.remove_widget(self.reactor_core)
        view = builders.get(name, self._build_home_view)()
        view.opacity = 0.75
        self.view_host.add_widget(view)
        Animation(opacity=1, d=0.22, t="out_quad").start(view)

    def _build_home_view(self):
        body = BoxLayout(orientation="vertical", spacing=dp(10), padding=(dp(1), dp(1)))
        hero = HoloPanel(
            orientation="vertical", padding=(dp(12), dp(10)), spacing=dp(1),
            size_hint_y=None, height=dp(315),
        )
        hero.add_widget(self.reactor_core)
        hero.add_widget(Label(
            text="[b][color=9deeff]J.A.R.V.I.S.[/color][/b]  [color=3abfe7]// MOBILE CORE[/color]",
            markup=True, size_hint_y=None, height=dp(26), font_size="13sp",
        ))
        hero.add_widget(Label(
            text="SISTEMA LOCAL  •  PRONTO PARA COMANDO",
            size_hint_y=None, height=dp(20), font_size="9sp", color=(0.45, 0.76, 0.86, 1),
        ))
        body.add_widget(hero)
        body.add_widget(Label(
            text="[b]PAINEL HOLOGR\u00c1FICO[/b]   [color=39718b]// SELECIONE UM M\u00d3DULO[/color]",
            markup=True, size_hint_y=None, height=dp(24), font_size="10sp",
            color=(0.55, 0.86, 0.96, 1), halign="left",
        ))
        modules = GridLayout(
            cols=2, spacing=dp(8), size_hint_y=None, height=dp(208),
            row_default_height=dp(100), row_force_default=True,
        )
        options = (
            ("COMANDOS", "A\u00e7\u00f5es do n\u00facleo", lambda: self._show_view("commands")),
            ("CONVERSA", "Voz e mensagens", lambda: self._show_view("chat")),
            ("LINK COM PC", "Parear com Windows", self._open_desktop_settings),
            ("GEMINI ONLINE", "Configurar IA", self._open_online_settings),
        )
        for title, subtitle, action in options:
            modules.add_widget(self._holo_button(title, subtitle, action, height=dp(96)))
        body.add_widget(modules)
        body.add_widget(HoloPanel(
            orientation="vertical", padding=(dp(12), dp(7)), spacing=dp(2),
            size_hint_y=None, height=dp(68),
        ))
        system_card = body.children[0]
        system_card.add_widget(Label(
            text="[color=56d9ff]STATUS[/color]  LOCAL ATIVO   /   PC " + ("ONLINE" if self.desktop_link else "OFFLINE") + "   /   GEMINI " + ("PRONTO" if self.online_assistant else "N\u00c3O CONFIGURADO"),
            markup=True, size_hint_y=None, height=dp(24), font_size="9sp", halign="left",
        ))
        return self._scroll_page(body)

    def _build_commands_view(self):
        body = BoxLayout(orientation="vertical", spacing=dp(10), padding=(dp(1), dp(4)))
        body.add_widget(Label(
            text="[b]CENTRAL DE COMANDO[/b]\n[color=5590a7]A\u00e7\u00f5es executadas localmente no celular[/color]",
            markup=True, size_hint_y=None, height=dp(58), font_size="14sp", halign="left",
        ))
        grid = GridLayout(
            cols=2, spacing=dp(9), size_hint_y=None, height=dp(318),
            row_default_height=dp(100), row_force_default=True,
        )
        subtitles = {
            "HORA": "Rel\u00f3gio local",
            "DATA": "Calend\u00e1rio atual",
            "TAREFAS": "Lista pessoal",
            "LEMBRETES": "Alarmes e avisos",
            "BATERIA": "Estado do aparelho",
            "NOVA NOTA": "Salvar na mem\u00f3ria",
        }
        for title, command in self.quick_commands:
            grid.add_widget(self._holo_button(title, subtitles.get(title, "N\u00facleo local"), lambda value=command: self._quick_command(value), height=dp(100)))
        body.add_widget(grid)
        body.add_widget(HoloPanel(
            orientation="vertical", padding=(dp(12), dp(10)), size_hint_y=None, height=dp(86),
        ))
        body.children[0].add_widget(Label(
            text="Digite tamb\u00e9m um comando natural na tela CONVERSA.\nComandos do Windows exigem o PC pareado e ligado.",
            size_hint_y=None, height=dp(58), font_size="11sp", color=(0.54, 0.75, 0.84, 1),
        ))
        return self._scroll_page(body)

    def _build_chat_view(self):
        page = BoxLayout(orientation="vertical", spacing=dp(7), padding=(dp(1), dp(2)))
        page.add_widget(Label(
            text="[b]INTERFACE DE VOZ E CONVERSA[/b]   [color=39718b]// N\u00daCLEO ATIVO[/color]",
            markup=True, size_hint_y=None, height=dp(28), font_size="10sp", halign="left",
        ))
        history = ScrollView(size_hint=(1, 1), do_scroll_x=False, bar_width=dp(3), scroll_type=["bars", "content"])
        transcript = HoloPanel(orientation="vertical", padding=(dp(12), dp(10)), size_hint_y=None)
        transcript.add_widget(self.feed)
        transcript.bind(minimum_height=transcript.setter("height"))
        history.add_widget(transcript)
        page.add_widget(history)
        composer = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(7))
        composer.add_widget(self.entry)
        send = self._holo_button("ENVIAR", "", self._send, height=dp(50))
        send.size_hint_x = None
        send.width = dp(82)
        composer.add_widget(send)
        page.add_widget(composer)
        voice_row = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(7))
        voice_row.add_widget(self._holo_button("◉   FALAR COM JARVIS", "Reconhecimento de voz", self.voice.listen, height=dp(46)))
        voice_row.add_widget(self._holo_button("GEMINI", "IA online", self._open_online_settings, height=dp(46)))
        page.add_widget(voice_row)
        return page

    def _build_system_view(self):
        body = BoxLayout(orientation="vertical", spacing=dp(10), padding=(dp(1), dp(4)))
        body.add_widget(Label(
            text="[b]SISTEMA E CONEX\u00d5ES[/b]\n[color=5590a7]Gerencie os m\u00f3dulos do JARVIS[/color]",
            markup=True, size_hint_y=None, height=dp(58), font_size="14sp", halign="left",
        ))
        body.add_widget(self._holo_button("PC  /  " + ("CONECTADO" if self.desktop_link else "OFFLINE"), "Parear, consultar ou encerrar conex\u00e3o", self._open_desktop_settings, height=dp(108)))
        body.add_widget(self._holo_button("GEMINI  /  " + ("ATIVO" if self.online_assistant else "CONFIGURAR"), "Chave guardada somente durante esta sess\u00e3o", self._open_online_settings, height=dp(108)))
        body.add_widget(HoloPanel(orientation="vertical", padding=(dp(12), dp(10)), size_hint_y=None, height=dp(122)))
        body.children[0].add_widget(Label(
            text="[color=47d4ff]MODO LOCAL[/color]\nData, hora, tarefas, notas e lembretes funcionam no aparelho.\n\n[color=47d4ff]MODO ONLINE[/color]\nA IA Gemini precisa de internet e de uma chave v\u00e1lida.",
            markup=True, size_hint_y=None, height=dp(102), font_size="10sp", color=(0.65, 0.83, 0.89, 1),
        ))
        return self._scroll_page(body)

    def _quick_command(self, command):
        if command == "__new_note__":
            self._show_view("chat")
            self.entry.text = "lembre que "
            self.entry.focus = True
            self._status("NOVA NOTA  /  DIGITE O CONTE\u00daDO")
            return
        self._show_view("chat")
        self.entry.text = command
        self._send()

    def on_start(self):
        # Ask for notification consent only after the Android activity has started.
        self.reminder_scheduler.sync(self.engine.all_reminders())

    def on_pause(self):
        # Voice capture and speech output are foreground-only; never keep the
        # microphone open after the user leaves the Jarvis screen.
        self.voice.pause()
        self.reactor_core.pause_animation()
        return True

    def on_resume(self):
        # Recreate the recognizer lazily on the next explicit VOZ tap.
        self.voice.resume()
        self.reactor_core.resume_animation()
        self._status("NÚCLEO LOCAL RETOMADO")

    def _sync_bg(self, widget, _value):
        # Use a rectangle so the background covers the complete responsive layout.
        self._bg.pos = widget.pos
        self._bg.size = widget.size

    def _status(self, value):
        message = str(value or "SISTEMA PRONTO")
        self.status.text = "\u25cf " + message
        normalized = message.upper()
        if hasattr(self, "pc_button"):
            if "PC CONECTADO" in normalized or "CANAL HTTPS ATIVO" in normalized:
                self.pc_button.text = "PC  /  ONLINE"
                self.pc_button.color = (0.35, 1.0, 0.72, 1)
            elif "PC DESCONECTADO" in normalized or "PC INDISPON\u00cdVEL" in normalized:
                self.pc_button.text = "PC  /  OFFLINE"
                self.pc_button.color = (0.35, 0.82, 0.95, 1)

    def _on_voice(self, value):
        self.entry.text = value
        self._send()

    def _append_exchange(self, command, answer):
        self.feed.text += (
            f"\n\n[b][color=67dfff]VOCÊ[/color][/b]\n{command}"
            f"\n\n[b][color=42d9ff]JARVIS[/color][/b]\n{answer}"
        )
        Clock.schedule_once(lambda _dt: self._scroll_history(), 0.05)

    def _open_online_settings(self):
        panel = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))
        panel.add_widget(Label(
            text="CONFIGURAR GEMINI / IA ONLINE",
            size_hint_y=None, height=dp(30), color=(0.45, 0.9, 1, 1),
        ))
        endpoint = TextInput(
            text=self.online_endpoint, multiline=False, size_hint_y=None,
            height=dp(43), hint_text="URL HTTPS compativel com Gemini",
        )
        model = TextInput(
            text=self.online_model, multiline=False, size_hint_y=None,
            height=dp(43), hint_text="Nome do modelo",
        )
        api_key = TextInput(
            text="", multiline=False, password=True, size_hint_y=None,
            height=dp(43), hint_text="Chave Gemini (nao sera salva no aparelho)",
            input_type="text",
        )
        panel.add_widget(Label(text="ENDPOINT GEMINI / HTTPS", size_hint_y=None, height=dp(18)))
        panel.add_widget(endpoint)
        panel.add_widget(Label(text="MODELO", size_hint_y=None, height=dp(18)))
        panel.add_widget(model)
        panel.add_widget(Label(text="CHAVE GEMINI", size_hint_y=None, height=dp(18)))
        key_row = BoxLayout(size_hint_y=None, height=dp(43), spacing=dp(7))
        key_row.add_widget(api_key)
        paste_key = Button(text="COLAR", size_hint_x=None, width=dp(76))
        key_row.add_widget(paste_key)
        panel.add_widget(key_row)
        panel.add_widget(Label(
            text="A chave fica apenas na memória desta sessão. Use somente um provedor confiável.",
            size_hint_y=None, height=dp(34), font_size="10sp",
        ))
        buttons = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        cancel = Button(text="CANCELAR")
        activate = Button(text="CONECTAR", background_color=(0.02, 0.42, 0.68, 1))
        buttons.add_widget(cancel)
        buttons.add_widget(activate)
        panel.add_widget(buttons)
        scroll = ScrollView(do_scroll_x=False, bar_width=dp(4))
        panel.size_hint_y = None
        panel.bind(minimum_height=panel.setter("height"))
        scroll.add_widget(panel)
        popup = Popup(
            title="JARVIS / GEMINI ONLINE", content=scroll,
            size_hint=(0.94, 0.88), auto_dismiss=False,
        )
        cancel.bind(on_release=lambda *_: popup.dismiss())

        def paste_api_key(*_):
            clipboard_value = Clipboard.paste()
            if clipboard_value:
                api_key.text = clipboard_value.strip()
                api_key.cursor = (len(api_key.text), 0)
                api_key.focus = True
                self._status("CHAVE COLADA • TOQUE EM CONECTAR")
            else:
                self._status("AREA DE TRANSFERENCIA VAZIA")

        paste_key.bind(on_release=paste_api_key)

        def keep_key_visible(_widget, focused):
            if focused:
                Clock.schedule_once(
                    lambda _dt: scroll.scroll_to(api_key, padding=dp(16), animate=True),
                    0.2,
                )

        api_key.bind(focus=keep_key_visible)

        def activate_online(*_):
            try:
                assistant = OnlineAssistant(endpoint.text, model.text, api_key.text)
            except OnlineAssistantError as exc:
                self._status(str(exc).upper())
                return
            previous_assistant = self.online_assistant
            self.online_generation += 1
            self.online_busy = False
            if previous_assistant is not None:
                previous_assistant.close()
            self.online_assistant = assistant
            self.online_endpoint = endpoint.text.strip()
            self.online_model = model.text.strip()
            api_key.text = ""
            self.online_history.clear()
            popup.dismiss()
            self._status("IA ONLINE CONFIGURADA • CHAVE SOMENTE EM MEMÓRIA")

        activate.bind(on_release=activate_online)
        popup.open()


    def _open_desktop_settings(self):
        panel = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(8))
        panel.add_widget(Label(
            text="CONECTAR AO JARVIS DESKTOP",
            size_hint_y=None, height=dp(30), color=(0.45, 0.9, 1, 1),
        ))
        address = TextInput(
            text=self.desktop_url, multiline=False, size_hint_y=None,
            height=dp(43), hint_text="https://IP-DO-PC:8001",
        )
        pin = TextInput(
            text="", multiline=False, password=True, size_hint_y=None,
            height=dp(43), hint_text="Código temporário de 8 caracteres",
        )
        panel.add_widget(Label(text="ENDEREÇO HTTPS DO PC", size_hint_y=None, height=dp(18)))
        panel.add_widget(address)
        panel.add_widget(Label(text="CÓDIGO DE PAREAMENTO", size_hint_y=None, height=dp(18)))
        panel.add_widget(pin)
        panel.add_widget(Label(
            text="Gere o código em Remote Control no PC. O certificado HTTPS precisa ser confiável no Android.",
            size_hint_y=None, height=dp(48), font_size="10sp",
        ))
        buttons = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        cancel = Button(text="FECHAR")
        connect = Button(text="PAREAR", background_color=(0.02, 0.42, 0.68, 1))
        disconnect = Button(text="DESCONECTAR")
        buttons.add_widget(cancel)
        if self.desktop_link is not None:
            buttons.add_widget(disconnect)
        buttons.add_widget(connect)
        panel.add_widget(buttons)
        popup = Popup(
            title="JARVIS / LINK LOCAL", content=panel,
            size_hint=(0.94, 0.66), auto_dismiss=False,
        )
        cancel.bind(on_release=lambda *_: popup.dismiss())

        def disconnect_pc(*_):
            if self.desktop_link is not None:
                self.desktop_link.close()
            self.desktop_link = None
            self._status("PC DESCONECTADO • MODO MÓVEL INDEPENDENTE")
            popup.dismiss()

        disconnect.bind(on_release=disconnect_pc)

        def pair_pc(*_):
            if self.desktop_busy:
                self._status("AGUARDE A CONEXÃO ATUAL")
                return
            self.desktop_busy = True
            self.desktop_url = address.text.strip()
            pairing_code = pin.text
            pin.text = ""
            connect.disabled = True
            self._status("PAREANDO COM O PC…")

            def worker():
                link = None
                error = None
                try:
                    link = DesktopLink(self.desktop_url)
                    link.pair(pairing_code)
                except DesktopLinkError as exc:
                    error = str(exc)
                except Exception:
                    error = "Falha inesperada ao conectar ao PC."
                def finish(_dt):
                    self.desktop_busy = False
                    connect.disabled = False
                    if error:
                        if link is not None:
                            link.close()
                        self._status(error.upper())
                        return
                    previous = self.desktop_link
                    self.desktop_link = link
                    if previous is not None:
                        previous.close()
                    self._status("PC CONECTADO • CANAL HTTPS ATIVO")
                    popup.dismiss()
                Clock.schedule_once(finish, 0)

            threading.Thread(target=worker, daemon=True, name="jarvis-desktop-pair").start()

        connect.bind(on_release=pair_pc)
        popup.open()

    def _send_to_desktop(self, command):
        if self.desktop_busy:
            self._status("AGUARDE A CONEXÃO COM O PC")
            return
        link = self.desktop_link
        if link is None:
            message = "PC não conectado. Use o botão PC para parear; o modo móvel continua disponível."
            self._append_exchange(command, message)
            self._status("PC DESCONECTADO • COMANDO NÃO ENVIADO")
            return
        self.desktop_busy = True
        self._status("ENVIANDO COMANDO CIFRADO AO PC…")

        def worker():
            error = None
            try:
                link.send_command(command)
            except DesktopLinkError as exc:
                error = str(exc)
            except Exception:
                error = "Falha inesperada ao enviar comando ao PC."
            def finish(_dt):
                self.desktop_busy = False
                if error:
                    self._append_exchange(command, error)
                    self._status("PC INDISPONÍVEL OU SESSÃO EXPIRADA")
                    if "sessão expirada" in error.casefold():
                        link.close()
                        if self.desktop_link is link:
                            self.desktop_link = None
                else:
                    self._append_exchange(
                        command,
                        "Comando recebido pelo servidor do PC. A execução ainda depende do processamento no Windows."
                    )
                    self._status("COMANDO ACEITO PELO PC")
            Clock.schedule_once(finish, 0)

        threading.Thread(target=worker, daemon=True, name="jarvis-desktop-command").start()

    def _finish_online(self, generation, command, answer=None, error=None):
        if generation != self.online_generation:
            return
        self.online_busy = False
        if error:
            self._status("IA ONLINE INDISPONÍVEL")
            response = error
        else:
            response = answer
            self.online_history.extend([
                {"role": "user", "content": command},
                {"role": "assistant", "content": response},
            ])
            self.online_history = self.online_history[-8:]
            self._status("IA ONLINE PRONTA")
        self._append_exchange(command, response)
        self.voice.speak(response)

    def _ask_online(self, command):
        if self.online_busy:
            self._status("JÁ EXISTE UMA CONSULTA À IA EM ANDAMENTO")
            return
        assistant = self.online_assistant
        if assistant is None:
            self._status("CONFIGURE A IA ONLINE PRIMEIRO")
            return
        self.online_busy = True
        self.online_generation += 1
        generation = self.online_generation
        history = list(self.online_history)
        self._status("CONSULTANDO IA ONLINE…")

        def worker():
            try:
                answer = assistant.ask(command, history)
                Clock.schedule_once(
                    lambda _dt: self._finish_online(generation, command, answer=answer), 0
                )
            except OnlineAssistantError as exc:
                message = str(exc)
                Clock.schedule_once(
                    lambda _dt, value=message: self._finish_online(
                        generation, command, error=value
                    ), 0
                )
            except Exception as exc:
                print(f"[Jarvis Mobile] online assistant failure: {exc}")
                Clock.schedule_once(
                    lambda _dt: self._finish_online(
                        generation, command,
                        error="Ocorreu uma falha inesperada na conexão com a IA."
                    ), 0
                )

        threading.Thread(target=worker, daemon=True, name="jarvis-online-ai").start()

    def _send(self):
        command = self.entry.text.strip()
        if not command:
            return
        self.entry.text = ""
        lowered = command.casefold()
        if lowered.startswith("no pc ") or lowered.startswith("no computador "):
            desktop_command = command.split(" ", 2)[-1].strip()
            if desktop_command:
                self._send_to_desktop(desktop_command)
            return
        result = self.engine.handle(command)
        self.reminder_scheduler.sync(self.engine.all_reminders())
        if result.message.startswith("Esse comando ainda não está disponível") and self.online_assistant:
            self._ask_online(command)
            return
        self._append_exchange(command, result.message)
        self.voice.speak(result.message)

    def _scroll_history(self):
        # The feed remains scrollable as the conversation grows.
        panel = self.feed.parent
        scroll = panel.parent if panel is not None else None
        if isinstance(scroll, ScrollView):
            scroll.scroll_y = 0

    def on_stop(self):
        self.voice.close()
        if self.desktop_link is not None:
            self.desktop_link.close()
        self.desktop_link = None
        # Invalidate callbacks from requests that may still be finishing in the background.
        self.online_generation += 1
        # Drop the in-memory API credential and conversation when the app exits.
        if self.online_assistant is not None:
            self.online_assistant.close()
        self.online_assistant = None
        self.online_history.clear()
        self.online_busy = False


if __name__ == "__main__":
    JarvisMobileApp().run()
