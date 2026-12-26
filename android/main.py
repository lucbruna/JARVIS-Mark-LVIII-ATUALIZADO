from __future__ import annotations

import math
import threading
from kivy.app import App
from kivy.clock import Clock
from kivy.core.clipboard import Clipboard
from kivy.graphics import Color, Ellipse, Line, Mesh, Rectangle
from kivy.animation import Animation
from kivy.metrics import dp
from kivy.core.window import Window
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.floatlayout import FloatLayout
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


class SpatialField(Widget):
    """Perspective light field with synchronized ribbons, contours, and motes."""

    STATES = {
        "idle": ("PRONTO", (0.16, 0.72, 1.0), 0.42),
        "listening": ("OUVINDO", (0.26, 1.0, 0.82), 1.35),
        "thinking": ("PENSANDO", (0.63, 0.46, 1.0), 2.1),
        "speaking": ("FALANDO", (0.18, 0.9, 1.0), 1.65),
        "executing": ("EXECUTANDO", (1.0, 0.62, 0.24), 1.75),
        "alert": ("ALERTA", (1.0, 0.24, 0.32), 1.05),
    }

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.phase = 0.0
        self.state = "idle"
        self.parallax_x = 0.0
        self.parallax_y = 0.0
        self._parallax_target = (0.0, 0.0)
        self._animation_event = None
        self.bind(pos=self.redraw, size=self.redraw)
        self.resume_animation()

    def set_state(self, state):
        self.state = state if state in self.STATES else "idle"
        self.redraw()

    def pause_animation(self):
        if self._animation_event is not None:
            self._animation_event.cancel()
            self._animation_event = None

    def resume_animation(self):
        if self._animation_event is None:
            self._animation_event = Clock.schedule_interval(self._tick, 1 / 30)

    def _tick(self, dt):
        _label, _color, speed = self.STATES[self.state]
        self.phase = (self.phase + dt * speed * 2.5) % (2 * math.pi)
        self.parallax_x += (self._parallax_target[0] - self.parallax_x) * min(1.0, dt * 5.0)
        self.parallax_y += (self._parallax_target[1] - self.parallax_y) * min(1.0, dt * 5.0)
        self.redraw()

    def redraw(self, *_):
        self.canvas.clear()
        if self.width <= 1 or self.height <= 1:
            return
        cx, cy = self.center
        width, height = self.width, self.height
        rgb = self.STATES[self.state][1]
        pulse = 0.78 + 0.22 * (0.5 + 0.5 * math.sin(self.phase * 1.3))
        px, py = self.parallax_x * width * 0.025, self.parallax_y * height * 0.025
        with self.canvas:
            # A broad, soft light plane anchors the depth without a circular core.
            Color(rgb[0], rgb[1], rgb[2], 0.035 * pulse)
            Ellipse(pos=(cx - width * 0.43 + px, cy - height * 0.34 + py),
                    size=(width * 0.86, height * 0.68))

            horizon = cy - height * 0.16 + py
            floor = self.y + height * 0.10
            # Receding rails and curved topographic slices establish perspective.
            Color(rgb[0], rgb[1], rgb[2], 0.16)
            for index in range(11):
                near_x = self.x + width * index / 10
                vanishing_x = cx + px + (near_x - cx) * 0.12
                Line(points=[vanishing_x, horizon, near_x + px, floor], width=0.75)
            for layer in range(8):
                depth = layer / 7.0
                points = []
                for step in range(33):
                    u = step / 32.0
                    x = self.x + width * (0.06 + 0.88 * u) + px * (0.25 + depth)
                    wave = math.sin(u * 8.0 + self.phase * 0.42 + layer * 0.55)
                    y = horizon - height * (0.025 + depth * 0.26) + wave * height * (0.009 + depth * 0.026) + py * depth
                    points.extend((x, y))
                Color(rgb[0], rgb[1], rgb[2], 0.13 + depth * 0.18)
                Line(points=points, width=0.7 + depth * 0.35)

            # A transparent light plane rises from the horizon toward the viewer.
            beam_top = horizon + height * 0.015
            beam_bottom = floor - height * 0.015
            beam_half = width * 0.24
            Color(rgb[0], rgb[1], rgb[2], 0.065 * pulse)
            Mesh(
                vertices=[
                    cx - width * 0.045 + px, beam_top + py, 0.0, 0.0,
                    cx + width * 0.045 + px, beam_top + py, 0.0, 0.0,
                    cx + beam_half + px, beam_bottom + py, 0.0, 0.0,
                    cx - beam_half + px, beam_bottom + py, 0.0, 0.0,
                ],
                indices=[0, 1, 2, 3], mode="triangle_fan",
            )

            # Flowing ribbons weave at different depths and phases.
            for band in range(5):
                points = []
                depth = 0.55 + band * 0.09
                for step in range(49):
                    u = step / 48.0
                    x = cx + px * depth + math.sin(u * 5.6 + self.phase * 0.63 + band * 1.14) * width * 0.28 * depth
                    x += (u - 0.5) * width * 0.12
                    y = cy + py * depth + (u - 0.5) * height * 0.34
                    y += math.sin(u * 9.0 - self.phase * 0.48 + band * 0.82) * height * 0.075 * depth
                    points.extend((x, y))
                Color(rgb[0], rgb[1], rgb[2], 0.11 * pulse)
                Line(points=points, width=dp(7.0), cap="round", joint="round")
                Color(rgb[0], rgb[1], rgb[2], 0.42 + 0.34 * pulse)
                Line(points=points, width=dp(1.0 + band * 0.12), cap="round", joint="round")

            # Drifting points move at different apparent depths for parallax.
            for index in range(23):
                seed = index * 2.399963
                depth = 0.35 + (index % 7) * 0.105
                x = cx + px * depth + math.sin(seed + self.phase * (0.16 + depth * 0.08)) * width * 0.39 * depth
                y = cy + py * depth + math.cos(seed * 1.7 + self.phase * 0.19) * height * 0.33 * depth
                radius = dp(0.8 + (index % 3) * 0.35) * (0.65 + depth)
                alpha = 0.28 + 0.42 * (0.5 + 0.5 * math.sin(self.phase + seed))
                Color(rgb[0], rgb[1], rgb[2], alpha)
                Ellipse(pos=(x - radius, y - radius), size=(radius * 2, radius * 2))

            # Fine perspective horizon and moving light horizon.
            Color(rgb[0], rgb[1], rgb[2], 0.42)
            Line(points=[self.x + width * 0.12 + px, horizon, cx + px, horizon + height * 0.012,
                         self.right - width * 0.12 + px, horizon], width=0.9)

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            self._parallax_target = (
                max(-1.0, min(1.0, (touch.x - self.center_x) / max(1.0, self.width * 0.5))),
                max(-1.0, min(1.0, (touch.y - self.center_y) / max(1.0, self.height * 0.5))),
            )
        return super().on_touch_down(touch)

    def on_touch_up(self, touch):
        if self.collide_point(*touch.pos):
            self._parallax_target = (0.0, 0.0)
        return super().on_touch_up(touch)


class HoloPanel(BoxLayout):
    """Architectural glass surface with chamfered corners and inner light."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        cut = min(dp(18), self.width * 0.08, self.height * 0.18)
        initial = [
            (self.x + cut, self.y), (self.right - cut, self.y),
            (self.right, self.y + cut), (self.right, self.top - cut),
            (self.right - cut, self.top), (self.x + cut, self.top),
            (self.x, self.top - cut), (self.x, self.y + cut),
        ]
        shadow = [(x + dp(3), y - dp(3)) for x, y in initial]
        with self.canvas.before:
            Color(0.08, 0.38, 0.62, 0.12)
            self._shadow = Mesh(
                vertices=[value for x, y in shadow for value in (x, y, 0.0, 0.0)],
                indices=list(range(8)), mode="triangle_fan",
            )
            Color(0.025, 0.11, 0.18, 0.43)
            self._surface = Mesh(
                vertices=[value for x, y in initial for value in (x, y, 0.0, 0.0)],
                indices=list(range(8)), mode="triangle_fan",
            )
        with self.canvas.after:
            Color(0.15, 0.72, 0.96, 0.55)
            self._edge = Line(points=[value for point in initial for value in point], close=True, width=1.1)
            Color(0.45, 0.9, 1.0, 0.55)
            self._highlight = Line(points=[self.x + cut, self.top - cut, self.right - cut, self.top - cut], width=1.0)
            Color(0.12, 0.54, 0.78, 0.28)
            self._inner_edge = Line(points=[value for point in initial for value in point], close=True, width=0.7)
            Color(0.32, 0.82, 1.0, 0.42)
            self._bevel = Line(points=[self.x, self.y, self.x + cut, self.y], width=1.0)
        self.bind(pos=self._sync_shape, size=self._sync_shape)
        self._sync_shape()

    def _sync_shape(self, *_):
        if self.width <= 1 or self.height <= 1:
            return
        cut = min(dp(18), self.width * 0.08, self.height * 0.18)
        corners = [
            (self.x + cut, self.y), (self.right - cut, self.y),
            (self.right, self.y + cut), (self.right, self.top - cut),
            (self.right - cut, self.top), (self.x + cut, self.top),
            (self.x, self.top - cut), (self.x, self.y + cut),
        ]
        shadow = [(x + dp(3), y - dp(3)) for x, y in corners]
        self._shadow.vertices = [value for x, y in shadow for value in (x, y, 0.0, 0.0)]
        self._surface.vertices = [value for x, y in corners for value in (x, y, 0.0, 0.0)]
        self._edge.points = [value for point in corners for value in point]
        inset = min(dp(7), self.width * 0.04, self.height * 0.08)
        inner = [
            (self.x + cut + inset, self.y + inset),
            (self.right - cut - inset, self.y + inset),
            (self.right - inset, self.y + cut + inset),
            (self.right - inset, self.top - cut - inset),
            (self.right - cut - inset, self.top - inset),
            (self.x + cut + inset, self.top - inset),
            (self.x + inset, self.top - cut - inset),
            (self.x + inset, self.y + cut + inset),
        ]
        self._inner_edge.points = [value for point in inner for value in point]
        self._highlight.points = [self.x + cut + inset, self.top - inset, self.right - cut - inset, self.top - inset]
        self._bevel.points = [
            self.x + inset, self.y + cut + inset,
            self.x + inset, self.y + inset,
            self.x + cut + inset, self.y + inset,
            self.right - cut - inset, self.top - inset,
            self.right - inset, self.top - cut - inset,
        ]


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
        self.visual_state = "idle"
        self._speech_return_event = None
        self._alert_return_event = None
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

        self.spatial_field = SpatialField(size_hint_y=None, height=dp(168))
        self.presence_label = Label(
            text="[b]PRONTO[/b]  //  JARVIS MOBILE", markup=True,
            size_hint_y=None, height=dp(20), font_size="9sp",
            color=SpatialField.STATES["idle"][1], halign="left",
        )
        presence = HoloPanel(
            orientation="vertical", padding=(dp(8), dp(6)), spacing=dp(1),
            size_hint_y=None, height=dp(200),
        )
        presence.add_widget(self.spatial_field)
        presence.add_widget(self.presence_label)
        self.presence_panel = presence
        root.add_widget(presence)

        self.quick_commands = (
            ("HORA", "que horas s\u00e3o"),
            ("DATA", "que dia \u00e9 hoje"),
            ("TAREFAS", "listar tarefas"),
            ("LEMBRETES", "listar lembretes"),
            ("BATERIA", "n\u00edvel da bateria"),
            ("NOVA NOTA", "__new_note__"),
        )
        self.command_category = "ESSENCIAIS"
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
        self.entry.bind(focus=self._on_entry_focus)

        self.view_host = FloatLayout()
        root.add_widget(self.view_host)
        self.nav = BoxLayout(size_hint_y=None, height=dp(58), spacing=dp(6), padding=(dp(2), dp(2)))
        self.nav_buttons = {}
        for key, title, glyph in (
            ("home", "INICIO", "01"),
            ("commands", "COMANDOS", "02"),
            ("chat", "CONVERSA", "03"),
            ("system", "SISTEMA", "04"),
        ):
            tab = Button(
                text=f"[size=19sp][color=48d9ff]{glyph}[/color][/size]\n[size=9sp]{title}[/size]",
                markup=True, background_normal="", background_down="",
                background_color=(0.022, 0.075, 0.12, 0.9),
                color=(0.56, 0.77, 0.86, 1), font_size="9sp",
            )
            tab.bind(on_release=lambda _button, view=key: self._show_view(view))
            self.nav.add_widget(tab)
            self.nav_buttons[key] = tab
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
        panel = HoloPanel(
            orientation="vertical", padding=dp(2),
            size_hint_y=None, height=height,
        )
        button = Button(
            text=f"[size=13sp][b]{title}[/b][/size]\n[size=10sp][color=83aebe]{subtitle}[/color][/size]",
            markup=True, size_hint=(1, 1),
            background_normal="", background_down="",
            background_color=(0.025, 0.13, 0.2, 0.46),
            color=(0.62, 0.93, 1, 1), font_size="12sp",
            halign="center", valign="middle",
        )
        button.bind(on_release=lambda *_: callback())
        panel.add_widget(button)
        return panel

    def _holo_input(self, **kwargs):
        field = TextInput(
            multiline=False, size_hint_y=None, height=dp(43),
            background_normal="", background_active="",
            background_color=(0.025, 0.09, 0.14, 1),
            foreground_color=(0.88, 0.97, 1, 1),
            hint_text_color=(0.38, 0.62, 0.74, 1),
            cursor_color=(0.24, 0.86, 1, 1), padding=(dp(12), dp(12)),
            **kwargs,
        )
        return field

    def _show_view(self, name):
        if not hasattr(self, "view_host"):
            return
        previous = getattr(self, "current_view", None)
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
        view = builders.get(name, self._build_home_view)()
        for key, tab in self.nav_buttons.items():
            tab.background_color = (
                (0.035, 0.20, 0.29, 0.96) if key == name
                else (0.022, 0.075, 0.12, 0.9)
            )
        view.opacity = 0.75
        self.view_host.add_widget(view)
        order = {"home": 0, "commands": 1, "chat": 2, "system": 3}
        direction = 1 if previous is None or order.get(name, 0) >= order.get(previous, 0) else -1
        view.x = self.view_host.x + direction * dp(18)
        view.y = self.view_host.y
        Animation(x=self.view_host.x, y=self.view_host.y, opacity=1, d=0.28, t="out_cubic").start(view)

    def _build_home_view(self):
        body = BoxLayout(orientation="vertical", spacing=dp(10), padding=(dp(1), dp(5)))
        body.add_widget(Label(
            text="[b]M\u00d3DULOS CONTEXTUAIS[/b]   [color=39718b]// PRONTOS PARA USO[/color]",
            markup=True, size_hint_y=None, height=dp(28), font_size="10sp",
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
        status_card = HoloPanel(
            orientation="vertical", padding=(dp(12), dp(7)), spacing=dp(2),
            size_hint_y=None, height=dp(76),
        )
        status_card.add_widget(Label(
            text="[color=56d9ff]LINKS[/color]   PC " + ("ONLINE" if self.desktop_link else "OFFLINE") + "   /   GEMINI " + ("PRONTO" if self.online_assistant else "DESLIGADO"),
            markup=True, size_hint_y=None, height=dp(27), font_size="9sp", halign="left",
        ))
        body.add_widget(status_card)
        return self._scroll_page(body)
    def _build_commands_view(self):
        body = BoxLayout(orientation="vertical", spacing=dp(9), padding=(dp(1), dp(4)))
        body.add_widget(Label(
            text="[b]CENTRAL DE COMANDO[/b]\n[color=5590a7]Escolha o m\u00f3dulo para revelar suas a\u00e7\u00f5es[/color]",
            markup=True, size_hint_y=None, height=dp(56), font_size="13sp", halign="left",
        ))
        self.command_sets = {
            "ESSENCIAIS": (
                ("HORA", "Relógio local", lambda: self._quick_command("que horas são")),
                ("DATA", "Calendário atual", lambda: self._quick_command("que dia é hoje")),
                ("BATERIA", "Estado do aparelho", lambda: self._quick_command("nível da bateria")),
            ),
            "ORGANIZAÇÃO": (
                ("TAREFAS", "Lista pessoal", lambda: self._quick_command("listar tarefas")),
                ("LEMBRETES", "Avisos do aparelho", lambda: self._quick_command("listar lembretes")),
                ("NOVA NOTA", "Salvar na memória", lambda: self._quick_command("__new_note__")),
            ),
            "CONEXÕES": (
                ("PC", "Parear com Windows", self._open_desktop_settings),
                ("GEMINI", "Configurar IA online", self._open_online_settings),
                ("CONVERSA", "Voz e mensagens", lambda: self._show_view("chat")),
            ),
        }
        filters = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(6))
        self.command_tabs = {}
        for category in self.command_sets:
            tab = Button(
                text=category, background_normal="", background_down="",
                background_color=(0.035, 0.20, 0.29, 0.96) if category == self.command_category else (0.022, 0.075, 0.12, 0.9),
                color=(0.62, 0.93, 1, 1), font_size="9sp",
            )
            tab.bind(on_release=lambda _button, selected=category: self._select_command_category(selected))
            filters.add_widget(tab)
            self.command_tabs[category] = tab
        body.add_widget(filters)
        self.command_grid = GridLayout(
            cols=2, spacing=dp(9), size_hint_y=None, height=dp(209),
            row_default_height=dp(100), row_force_default=True,
        )
        body.add_widget(self.command_grid)
        self._render_command_cards()
        body.add_widget(HoloPanel(
            orientation="vertical", padding=(dp(12), dp(10)), size_hint_y=None, height=dp(86),
        ))
        body.children[0].add_widget(Label(
            text="Comandos do Windows usam o link HTTPS com o PC.\nConversa aceita texto e reconhecimento de voz.",
            size_hint_y=None, height=dp(58), font_size="10sp", color=(0.54, 0.75, 0.84, 1),
        ))
        return self._scroll_page(body)

    def _select_command_category(self, category):
        if category not in self.command_sets:
            return
        self.command_category = category
        for name, tab in self.command_tabs.items():
            tab.background_color = (0.035, 0.20, 0.29, 0.96) if name == category else (0.022, 0.075, 0.12, 0.9)
        self._render_command_cards()

    def _render_command_cards(self):
        self.command_grid.clear_widgets()
        for title, subtitle, action in self.command_sets[self.command_category]:
            self.command_grid.add_widget(self._holo_button(title, subtitle, action, height=dp(100)))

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
        voice_row.add_widget(self._holo_button("INICIAR VOZ", "Reconhecimento de voz em português", self._start_listening, height=dp(46)))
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
        self.spatial_field.pause_animation()
        return True

    def on_resume(self):
        # Recreate the recognizer lazily on the next explicit VOZ tap.
        self.voice.resume()
        self.spatial_field.resume_animation()
        self._status("NÚCLEO LOCAL RETOMADO")

    def _sync_bg(self, widget, _value):
        # Use a rectangle so the background covers the complete responsive layout.
        self._bg.pos = widget.pos
        self._bg.size = widget.size

    def _status(self, value):
        message = str(value or "SISTEMA PRONTO")
        self.status.text = "\u25cf " + message
        normalized = message.upper()
        if any(term in normalized for term in ("OUVINDO", "CAPTANDO SUA VOZ", "INICIANDO MICROFONE")):
            self._set_visual_state("listening")
        elif any(term in normalized for term in ("CONSULTANDO", "PROCESSANDO VOZ")):
            self._set_visual_state("thinking")
        elif any(term in normalized for term in ("ENVIANDO", "PAREANDO", "EXECUTANDO")):
            self._set_visual_state("executing")
        elif any(term in normalized for term in ("INDISPONÍVEL", "FALHA", "ERRO", "NÃO ENTENDI", "PERMISSÃO", "NEGADA", "VAZIA")):
            self._set_visual_state("alert")
        elif any(term in normalized for term in ("PRONTO", "CONECTADO", "DESCONECTADO", "RETOMADO", "COMANDO ACEITO", "CONFIGURADA")):
            self._set_visual_state("idle")
        if hasattr(self, "pc_button"):
            if "PC CONECTADO" in normalized or "CANAL HTTPS ATIVO" in normalized:
                self.pc_button.text = "PC  /  ONLINE"
                self.pc_button.color = (0.35, 1.0, 0.72, 1)
            elif "PC DESCONECTADO" in normalized or "PC INDISPON\u00cdVEL" in normalized:
                self.pc_button.text = "PC  /  OFFLINE"
                self.pc_button.color = (0.35, 0.82, 0.95, 1)

    def _set_visual_state(self, state):
        if state not in SpatialField.STATES:
            state = "idle"
        if state != "speaking" and self._speech_return_event is not None:
            self._speech_return_event.cancel()
            self._speech_return_event = None
        if state != "alert" and self._alert_return_event is not None:
            self._alert_return_event.cancel()
            self._alert_return_event = None
        self.visual_state = state
        self.spatial_field.set_state(state)
        label, rgb, _speed = SpatialField.STATES[state]
        self.presence_label.text = f"[b]{label}[/b]  //  JARVIS MOBILE"
        self.presence_label.color = rgb
        if state == "alert":
            if self._alert_return_event is not None:
                self._alert_return_event.cancel()
            self._alert_return_event = Clock.schedule_once(self._clear_alert_state, 3.0)

    def _clear_alert_state(self, _dt):
        self._alert_return_event = None
        if self.visual_state == "alert":
            self._set_visual_state("idle")

    def _speak_response(self, response):
        self._set_visual_state("speaking")
        self.voice.speak(response)
        duration = max(1.8, min(12.0, len(str(response or "")) / 17.0))
        self._speech_return_event = Clock.schedule_once(
            lambda _dt: self._set_visual_state("idle") if self.visual_state == "speaking" else None,
            duration,
        )

    def _on_voice(self, value):
        self.entry.text = value
        self._send()

    def _on_entry_focus(self, _entry, focused):
        # Give the Android keyboard room without letting it cover the composer.
        visible = 0 if focused else 1
        Animation(
            height=0 if focused else dp(200), opacity=visible,
            d=0.16, t="out_quad",
        ).start(self.presence_panel)
        # The field and label have their own canvases, so fade them explicitly
        # while the parent panel makes room for the Android keyboard.
        Animation(opacity=visible, d=0.16, t="out_quad").start(self.spatial_field)
        Animation(opacity=visible, d=0.16, t="out_quad").start(self.presence_label)
        Animation(
            height=0 if focused else dp(58), d=0.16, t="out_quad"
        ).start(self.nav)

    def _start_listening(self):
        self._set_visual_state("listening")
        self.voice.listen()

    def _append_exchange(self, command, answer):
        self.feed.text += (
            f"\n\n[b][color=67dfff]VOCÊ[/color][/b]\n{command}"
            f"\n\n[b][color=42d9ff]JARVIS[/color][/b]\n{answer}"
        )
        Clock.schedule_once(lambda _dt: self._scroll_history(), 0.05)

    def _open_online_settings(self):
        panel = HoloPanel(orientation="vertical", padding=dp(12), spacing=dp(8))
        panel.add_widget(Label(
            text="CONFIGURAR GEMINI / IA ONLINE",
            size_hint_y=None, height=dp(30), color=(0.45, 0.9, 1, 1),
        ))
        endpoint = self._holo_input(
            text=self.online_endpoint, hint_text="URL HTTPS compativel com Gemini",
        )
        model = self._holo_input(
            text=self.online_model, hint_text="Nome do modelo",
        )
        api_key = self._holo_input(
            text="", password=True,
            hint_text="Chave Gemini (nao sera salva no aparelho)", input_type="text",
        )
        panel.add_widget(Label(text="ENDPOINT GEMINI / HTTPS", size_hint_y=None, height=dp(18)))
        panel.add_widget(endpoint)
        panel.add_widget(Label(text="MODELO", size_hint_y=None, height=dp(18)))
        panel.add_widget(model)
        panel.add_widget(Label(text="CHAVE GEMINI", size_hint_y=None, height=dp(18)))
        key_row = BoxLayout(size_hint_y=None, height=dp(43), spacing=dp(7))
        key_row.add_widget(api_key)
        paste_key = Button(
            text="COLAR", size_hint_x=None, width=dp(76),
            background_normal="", background_down="",
            background_color=(0.035, 0.24, 0.34, 1), color=(0.64, 0.94, 1, 1),
        )
        key_row.add_widget(paste_key)
        panel.add_widget(key_row)
        panel.add_widget(Label(
            text="A chave fica apenas na memória desta sessão. Use somente um provedor confiável.",
            size_hint_y=None, height=dp(34), font_size="10sp",
        ))
        buttons = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        cancel = Button(
            text="CANCELAR", background_normal="", background_down="",
            background_color=(0.04, 0.12, 0.18, 1), color=(0.65, 0.82, 0.9, 1),
        )
        activate = Button(
            text="CONECTAR", background_normal="", background_down="",
            background_color=(0.02, 0.38, 0.56, 1), color=(0.86, 0.98, 1, 1),
        )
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
            title_color=(0.58, 0.93, 1, 1), title_size="15sp",
            separator_color=(0.11, 0.67, 0.88, 0.75), separator_height=dp(1.5),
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
            if activate.disabled:
                return
            try:
                assistant = OnlineAssistant(endpoint.text, model.text, api_key.text)
            except OnlineAssistantError as exc:
                self._status(str(exc).upper())
                return

            activate.disabled = True
            activate.text = "TESTANDO..."
            self._status("TESTANDO INTERNET E CHAVE GEMINI 2.5…")

            def verify_connection():
                error = None
                try:
                    assistant.ask("Responda somente: conexão confirmada.")
                except OnlineAssistantError as exc:
                    error = str(exc)
                except Exception:
                    error = "Falha inesperada ao validar a conexão Gemini."

                def finish(_dt):
                    activate.disabled = False
                    activate.text = "CONECTAR"
                    if error:
                        assistant.close()
                        self._status(error.upper())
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
                    self._status("GEMINI 2.5 FLASH CONECTADO • CHAVE SOMENTE EM MEMÓRIA")

                Clock.schedule_once(finish, 0)

            threading.Thread(
                target=verify_connection,
                daemon=True,
                name="jarvis-gemini-connectivity-test",
            ).start()

        activate.bind(on_release=activate_online)
        popup.open()


    def _open_desktop_settings(self):
        panel = HoloPanel(orientation="vertical", padding=dp(12), spacing=dp(8))
        panel.add_widget(Label(
            text="CONECTAR AO JARVIS DESKTOP",
            size_hint_y=None, height=dp(30), color=(0.45, 0.9, 1, 1),
        ))
        address = self._holo_input(
            text=self.desktop_url, hint_text="http://IP-DO-PC:8000",
        )
        pin = self._holo_input(
            text="", password=True, hint_text="Codigo temporario de 8 caracteres",
        )
        panel.add_widget(Label(text="ENDEREÇO HTTPS DO PC", size_hint_y=None, height=dp(18)))
        panel.add_widget(address)
        panel.add_widget(Label(text="CÓDIGO DE PAREAMENTO", size_hint_y=None, height=dp(18)))
        panel.add_widget(pin)
        panel.add_widget(Label(
            text="Use o endereço exibido em Remote Control no PC. Celular e computador devem estar na mesma rede Wi-Fi.",
            size_hint_y=None, height=dp(48), font_size="10sp",
        ))
        buttons = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        cancel = Button(
            text="FECHAR", background_normal="", background_down="",
            background_color=(0.04, 0.12, 0.18, 1), color=(0.65, 0.82, 0.9, 1),
        )
        connect = Button(
            text="PAREAR", background_normal="", background_down="",
            background_color=(0.02, 0.38, 0.56, 1), color=(0.86, 0.98, 1, 1),
        )
        disconnect = Button(
            text="DESCONECTAR", background_normal="", background_down="",
            background_color=(0.28, 0.08, 0.12, 1), color=(1, 0.69, 0.72, 1),
        )
        buttons.add_widget(cancel)
        if self.desktop_link is not None:
            buttons.add_widget(disconnect)
        buttons.add_widget(connect)
        panel.add_widget(buttons)
        panel.size_hint_y = None
        panel.bind(minimum_height=panel.setter("height"))
        scroll = ScrollView(do_scroll_x=False, bar_width=dp(4))
        scroll.add_widget(panel)
        popup = Popup(
            title="JARVIS / LINK LOCAL", content=scroll,
            size_hint=(0.94, 0.82), auto_dismiss=False,
            title_color=(0.58, 0.93, 1, 1), title_size="15sp",
            separator_color=(0.11, 0.67, 0.88, 0.75), separator_height=dp(1.5),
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
        self._speak_response(response)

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
        self.entry.focus = False
        self._set_visual_state("executing")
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
        self._speak_response(result.message)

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