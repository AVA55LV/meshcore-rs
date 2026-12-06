"""Русский интерфейс прошивальщика для macOS и Linux."""
import contextlib
import io
import pathlib
import queue
import re
import sys
import threading
import time
import tkinter as tk
from argparse import Namespace
from tkinter import filedialog, font, messagebox, ttk

from serial.tools import list_ports

import firmware_catalog
import firmware_library
import operation_log
import wifi_ota_page
from desktop_fonts import register_noto


async def scan_bluetooth(*args, **kwargs):
    # Discovery stays import-free until the user actually chooses to scan.
    from desktop_connections import scan_bluetooth as scan
    return await scan(*args, **kwargs)


USB = "USB"
BLE = "Bluetooth"
TCP = "Wi-Fi / TCP"
WIFI_COMPANION = "companion"
WIFI_REPEATER = "repeater"
REPEATER_AP_PAGE = "http://192.168.4.1/update"
WEB_BOARDS = {label: board for board, label in firmware_catalog.WEB_REPEATER_BOARDS.items()}
DFU = "Загрузчик nRF52 (UF2)"
BOARD_NAMES = {"Heltec T096": "heltec-t096", "Heltec T114": "heltec-t114",
               "Pro Micro (FakeTec)": "promicro", "LilyGO T-Echo": "t-echo"}
ROLE_NAMES = {"Компаньон": "companion", "Репитер": "repeater"}
HINTS = {
    USB: "Подключите плату кабелем с передачей данных.",
    BLE: "Найдите работающую плату или её загрузчик nRF52 в одном списке.",
    TCP: "Адрес платы (TCP 5000) или ссылка /update из команды fw wifi.",
    DFU: "Откройте BLE OTA на плате. Если модель не определилась, выберите её вручную.",
}
HELP = {
    USB: "Подключите плату кабелем с передачей данных. Выберите порт и нажмите «Проверить устройство».\n\n"
         "Для обновления выберите .mcfw, .mcfd или .bin для вашей платы. BIN записывается только через загрузчик ESP по USB. Кнопка «Из GitHub» открывает каталог MeshCore-RS или OMCASM.\n\n"
         "Для .uf2 переведите плату в режим USB-загрузчика и через «Диск UF2…» выберите корень её диска. "
         "Выберите файл и нажмите «Прошить UF2 по USB».\n\n"
         "На поддерживаемых ESP можно прошить .mcfw или .bin через загрузчик. Галочка «Очистить память перед прошивкой» "
         "также удаляет ключ, настройки, контакты и каналы.\n\n"
         "Чтобы впервые установить MeshCore-RS, выберите .mcfw для своей модели, отметьте очистку и нажмите «Обновить прошивку». "
         "После подтверждения программа очистит память, запишет загрузчик и установит прошивку.\n\n"
         "Для установки с нуля на ESP32-S3 или ESP32-C6 выберите полный *-merged.bin для своей модели. "
         "Восстановление без полного стирания запишет образ в занимаемую им область. Установка со стиранием сначала очистит всю флеш-память.\n\n"
         "Обычный .bin Heltec V3 с flasher.meshcore.io можно записать через восстановление на плату со штатной разметкой MeshCore.\n\n"
         "«Резервная копия / восстановление» позволяет сохранить полную копию основной флеш-памяти ESP (.mcobak). Для MeshCore RS также доступны копии только ключа или только настроек. "
         "Для переноса подключите плату той же модели и ревизии, укажите её маркировку и выберите восстановление из копии. "
         "Программа сверит целостность архива, чип и объём памяти перед записью. Архив без пароля может содержать ключ ноды. "
         "Не публикуйте его и не подключайте одновременно две ноды с одним ключом.",
    BLE: "Включите Bluetooth и откройте на плате окно подключения. Для репитера MeshCore-RS используйте команду "
         "fw ble. Нажмите «Найти Bluetooth-устройства» и выберите плату. Подтвердите сопряжение в системе.\n\n"
         "Нажмите «Проверить устройство». Выберите файл для своей модели и роли или нажмите «Из GitHub». "
         "По Bluetooth доступно подписанное обновление. Для .uf2 переведите плату в BLE OTA и выберите загрузчик nRF52 в том же списке.",
    TCP: "Компаньон (TCP): в одной локальной сети введите адрес устройства и порт (по умолчанию 5000). "
         "Нажмите «Проверить устройство» и выберите совместимый подписанный .mcfw или .mcfd.\n\n"
         "Репитер (веб): выполните fw wifi, вставьте локальную ссылку без кода и вручную укажите модель. "
         "«Проверить веб-страницу» проверяет доступность, но не модель и не сборку. "
         "Прикрепите полный подписанный .mcfw для выбранной модели репитера и введите свежий код.",
    DFU: "Откройте BLE OTA на плате и нажмите «Найти Bluetooth-устройства». Выберите загрузчик nRF52 и проверьте модель. "
         "Если она не распознана, укажите её вручную.\n\n"
         "Выберите файл .uf2 для этой платы или укажите роль и нажмите «Из GitHub». Сверьте модель и имя файла перед запуском. "
         "«Сохранить DFU ZIP» упаковывает выбранный UF2 в архив для отдельного DFU-прошивальщика. "
         "«Перезагрузить плату» перезапускает выбранный загрузчик без записи прошивки.",
}

SCREEN = "#edf4ff"
PANEL = "#ffffff"
BRAND = "#102c54"
SUBTITLE = "#bdd5fa"
INK = "#172b47"
MUTED = "#405777"
BORDER = "#cbd9ed"
FIELD = "#f5f8fe"
ACCENT = "#1856B0"
ACCENT_LIGHT = "#e0ecff"
ACTION_EDGE = "#708fb8"
ACTION_HOVER = "#d0e3ff"
DISABLED = "#e8eff8"
DISABLED_INK = "#506784"


class Appearance:
    def __init__(self, root):
        self.root = root
        self.scale = max(1.0, root.winfo_fpixels("1i") / 96)
        self.style = ttk.Style(root)
        self.style.theme_use("clam")
        base = font.nametofont("TkDefaultFont", root=root)
        if "Noto Sans" in font.families(root):
            base.configure(family="Noto Sans")
        self.strong = base.copy()
        self.strong.configure(weight="bold")
        self.section = self.strong.copy()
        self.section.configure(size=base.cget("size") + 5)
        self.brand_font = self.strong.copy()
        self.brand_font.configure(size=base.cget("size") + 11)

        for name, background in (("Screen", SCREEN), ("Surface", PANEL), ("Field", FIELD),
                                 ("Brand", BRAND), ("Recommend", ACCENT_LIGHT)):
            self.style.configure(f"{name}.TFrame", background=background)
            self.style.configure(f"{name}.TLabel", background=background, foreground=MUTED)
        self.style.configure("BrandTitle.TLabel", background=BRAND, foreground=PANEL, font=self.brand_font)
        self.style.configure("BrandSubtitle.TLabel", background=BRAND, foreground=SUBTITLE)
        self.style.configure("Section.TLabel", background=PANEL, foreground=INK, font=self.section)
        self.style.configure("FieldTitle.TLabel", background=PANEL, foreground=INK, font=self.strong)
        self.style.configure("Summary.TLabel", background=FIELD, foreground=INK, padding=self.px(10))
        self.style.configure("RecommendTitle.TLabel", background=ACCENT_LIGHT, foreground=ACCENT, font=self.strong)
        self.style.configure("RecommendBuild.TLabel", background=ACCENT_LIGHT, foreground=INK, font=self.section)
        self.style.configure("ProgressPercent.TLabel", background=PANEL, foreground=ACCENT, font=self.strong)
        self.style.configure("Surface.TCheckbutton", background=PANEL, foreground=INK)
        self.style.map("Surface.TCheckbutton", background=[("disabled", PANEL), ("active", FIELD)],
                       foreground=[("disabled", DISABLED_INK)])

        self.style.configure("Card.TFrame", background=PANEL, bordercolor=BORDER, borderwidth=1, relief="solid")
        self.style.configure("Recommendation.TFrame", background=ACCENT_LIGHT, bordercolor=ACCENT,
                             borderwidth=1, relief="solid")
        self.button("", ACCENT_LIGHT, ACTION_HOVER, ACCENT)
        self.button("Primary", ACCENT, BRAND, PANEL, edge=ACCENT)
        self.button("Secondary", ACCENT_LIGHT, ACTION_HOVER, ACCENT)
        self.button("Outline", FIELD, ACCENT_LIGHT, ACCENT, vertical=6)
        self.button("Page", FIELD, ACCENT_LIGHT, ACCENT)
        self.button("RecommendAction", ACCENT, BRAND, PANEL, edge=ACCENT)

        # Radio semantics without an extra indicator: keyboard accessible segmented filters.
        self.style.layout("Catalog.TRadiobutton", self.style.layout("TButton"))
        self.style.configure("Catalog.TRadiobutton", background=FIELD, foreground=ACCENT,
                             bordercolor=ACTION_EDGE, lightcolor=ACTION_EDGE, darkcolor=ACTION_EDGE,
                             font=self.strong, relief="solid", borderwidth=1, focuscolor=ACCENT,
                             padding=(self.px(10), self.px(6)))
        edges = [("disabled", BORDER), ("pressed", BRAND), ("selected", ACCENT),
                 ("focus", ACCENT), ("active", ACCENT)]
        self.style.map("Catalog.TRadiobutton",
                       background=[("disabled", DISABLED), ("pressed", "selected", BRAND),
                                   ("selected", ACCENT), ("pressed", ACTION_HOVER), ("active", ACCENT_LIGHT)],
                       foreground=[("disabled", DISABLED_INK), ("selected", PANEL)],
                       focuscolor=[("selected", PANEL)],
                       relief=[("disabled", "solid"), ("pressed", "sunken"), ("active", "solid")],
                       bordercolor=edges, lightcolor=edges, darkcolor=edges)
        for widget in ("TEntry", "TCombobox"):
            name = f"Mesh.{widget}"
            self.style.configure(name, foreground=INK, fieldbackground=FIELD, background=FIELD,
                                 bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER,
                                 arrowcolor=ACCENT, insertcolor=INK, selectbackground=ACCENT,
                                 selectforeground=PANEL, padding=self.px(7))
            self.style.map(name, foreground=[("disabled", DISABLED_INK)],
                           fieldbackground=[("disabled", DISABLED), ("readonly", FIELD)],
                           bordercolor=[("focus", ACCENT), ("disabled", BORDER)])
        self.style.configure("Mesh.Horizontal.TProgressbar", background=ACCENT, troughcolor=ACCENT_LIGHT,
                             bordercolor=ACCENT_LIGHT, lightcolor=ACCENT, darkcolor=ACCENT,
                             thickness=self.px(9), borderwidth=0)
        self.style.configure("Mesh.Treeview", background=PANEL, fieldbackground=PANEL, foreground=INK,
                             bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER,
                             rowheight=max(self.px(30), base.metrics("linespace") + self.px(10)))
        self.style.configure("Mesh.Treeview.Heading", background=ACCENT_LIGHT, foreground=INK,
                             bordercolor=BORDER, relief="flat", padding=self.px(6), font=self.strong)
        self.style.map("Mesh.Treeview", background=[("selected", ACCENT)], foreground=[("selected", PANEL)])
        self.style.configure("Mesh.Vertical.TScrollbar", background=ACCENT_LIGHT, troughcolor=SCREEN,
                             bordercolor=BORDER, lightcolor=ACCENT_LIGHT, darkcolor=ACCENT_LIGHT,
                             arrowcolor=MUTED)
        for option, value in (("background", PANEL), ("foreground", INK),
                              ("selectBackground", ACCENT), ("selectForeground", PANEL)):
            root.option_add(f"*TCombobox*Listbox.{option}", value)

        self.icon = None
        self.header_icon = None
        icon_path = pathlib.Path(getattr(sys, "_MEIPASS", pathlib.Path(__file__).resolve().parent)) / "ommesh.png"
        try:
            self.icon = tk.PhotoImage(master=root, file=icon_path)
            step = max(1, (self.icon.width() + self.px(58) - 1) // self.px(58))
            self.header_icon = self.icon.subsample(step)
            root.iconphoto(True, self.icon)
        except (OSError, tk.TclError):
            pass

    def px(self, value):
        return round(value * self.scale)

    def button(self, name, fill, hover, foreground, edge=ACTION_EDGE, vertical=8):
        style = f"{name}.TButton" if name else "TButton"
        edges = [("disabled", BORDER), ("pressed", BRAND), ("focus", ACCENT), ("active", ACCENT)]
        # Clam omits the perimeter entirely for relief="flat", even with a border color.
        self.style.configure(style, background=fill, foreground=foreground, font=self.strong,
                             borderwidth=1, bordercolor=edge, lightcolor=edge, darkcolor=edge,
                             relief="solid", focuscolor=foreground, padding=(self.px(10), self.px(vertical)))
        self.style.map(style, background=[("disabled", DISABLED), ("pressed", hover), ("active", hover)],
                       foreground=[("disabled", DISABLED_INK)],
                       relief=[("disabled", "solid"), ("pressed", "sunken"), ("active", "solid")],
                       bordercolor=edges, lightcolor=edges, darkcolor=edges)

    def header(self, parent, title, subtitle, logo=False):
        header = ttk.Frame(parent, style="Brand.TFrame", padding=(self.px(20), self.px(10)))
        if logo and self.header_icon:
            ttk.Label(header, image=self.header_icon, style="BrandSubtitle.TLabel").grid(
                row=0, column=0, rowspan=2, sticky="w", padx=(0, self.px(14)), pady=self.px(2))
        ttk.Label(header, text=title, style="BrandTitle.TLabel").grid(row=0, column=1, sticky="sw", pady=(self.px(4), 0))
        ttk.Label(header, text=subtitle, style="BrandSubtitle.TLabel").grid(row=1, column=1, sticky="nw", pady=(0, self.px(4)))
        header.rowconfigure((0, 1), weight=1)
        return header


def usb_port_label(port):
    description = str(port.description or "").strip()
    if (getattr(port, "vid", None), getattr(port, "pid", None)) == (0x303A, 0x1001):
        description = "USB JTAG/serial debug unit"
    description = re.sub(r"\s*\(" + re.escape(port.device) + r"\)$", "", description, flags=re.I).strip()
    return f"{description} ({port.device})" if description and description != port.device else port.device


def file_formats(transport, disk=False):
    if transport == DFU or disk:
        return (".uf2",)
    formats = (".mcfw", ".mcfd")
    return formats + (".bin", ".uf2") if transport == USB else formats


def can_reset_app_bin(path, kind):
    return kind == "application" and pathlib.Path(path).name.casefold() != "heltec_v4.3_ui_0.22-update.bin"


def usb_bin_kind(path):
    """Classify a local BIN lazily with the same checks as the USB writer."""
    image = pathlib.Path(path)
    if image.suffix.casefold() != ".bin":
        return ""
    try:
        with image.open("rb") as stream:
            header = stream.read(36)
        if len(header) != 36 or header[0] != 0xe9 or int.from_bytes(header[12:14], "little") not in (9, 13):
            return ""
        from usb_flash import ESP_APP_DESCRIPTOR, has_full_bin_layout, is_direct_esp_file
        if not is_direct_esp_file(image):
            return ""
        if has_full_bin_layout(image):
            return "full"
        if not image.name.casefold().endswith("-merged.bin") and header[32:] == ESP_APP_DESCRIPTOR:
            return "application"
    except (OSError, ValueError, ImportError):
        return ""


def exact_catalog_board(data, device):
    """External catalog IDs are repo-local. Match exact model slugs, never prefixes."""
    if not device or device.get("role") not in data.get("roles", (1, 2)):
        return 0
    boards = {int(k): title for k, title in data["boards"].items()}
    if not data.get("external"):
        board = device.get("board", 0)
        return board if board in boards and not device.get("text_only") else 0
    model = device.get("model", "")
    if not model or device.get("text_only") or not device.get("board"):
        return 0
    def key(name):
        key = tuple(re.findall(r"[a-z0-9]+", name.casefold()))
        # SmartUI drops OLED from its asset label for this exact revision.
        return ("heltec", "v4", "3") if key == ("heltec", "v4", "3", "oled") else key
    matches = [board for board, title in boards.items() if key(model) == key(title)]
    return matches[0] if len(matches) == 1 else 0


class LogStream(io.TextIOBase):
    def __init__(self, events):
        self.events = events

    def write(self, text):
        if text:
            self.events.put(("log", text))
        return len(text)


class Flasher:
    def __init__(self, root):
        self.root = root
        root.title(f"MeshCore OTA {firmware_catalog.APP_VERSION}")
        self.events = queue.Queue()
        self.busy = False
        self.labels = {}
        self.usb_names = {}
        self.port_generation = 0
        self.port_search = None
        self.port_show_result = False
        self.ble = {}
        self.dfu = {}
        self.bt_scan_id = 0
        self.bt_scan_active = False
        self.bt_stop_event = None
        self.bt_scan_deadline = 0.0
        self.bt_resume = False
        self.bt_launch_after_scan = None
        self.bt_devices = {}
        self.disk = None
        self.download_target_revision = 0
        self.checked = None
        self.auto_checked = None
        self.pending_update = None
        self.pending_catalog = None
        self.pending_library = None
        self.pending_wifi = None
        self.journal_open = False
        self.appearance = Appearance(root)
        px = self.appearance.px
        root.configure(background=SCREEN)
        available_width = max(320, root.winfo_screenwidth() - px(64))
        available_height = max(260, root.winfo_screenheight() - px(92))
        root.geometry(f"{min(px(1016), available_width)}x{min(px(724), available_height)}")
        root.minsize(min(px(440), available_width), min(px(340), available_height))
        root.columnconfigure(0, weight=1)
        root.rowconfigure(1, weight=1)
        self.appearance.header(root, "MeshCore OTA", "Обновление и восстановление нод", logo=True).grid(row=0, column=0, sticky="ew")

        body = ttk.Frame(root, style="Screen.TFrame")
        body.grid(row=1, column=0, sticky="nsew")
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        self.body_view = tk.Canvas(body, background=SCREEN, borderwidth=0, highlightthickness=0, width=1, height=1)
        self.body_view.grid(row=0, column=0, sticky="nsew")
        self.body_bar = ttk.Scrollbar(body, orient="vertical", command=self.body_view.yview, style="Mesh.Vertical.TScrollbar")
        self.body_bar.grid(row=0, column=1, sticky="ns")
        self.body_view.configure(yscrollcommand=self.body_bar.set)
        self.panel = ttk.Frame(self.body_view, style="Screen.TFrame", padding=(px(20), px(18)))
        self.panel_window = self.body_view.create_window(0, 0, window=self.panel, anchor="nw")
        self.panel.columnconfigure((0, 1), weight=1, uniform="card")
        self.connection = ttk.Frame(self.panel, style="Card.TFrame", padding=px(16))
        self.firmware = ttk.Frame(self.panel, style="Card.TFrame", padding=px(16))
        self.connection.columnconfigure(0, weight=1)
        self.firmware.columnconfigure(0, weight=1)
        self.side_by_side = None
        self.body_width = 0
        self.body_view.bind("<Configure>", self.layout_cards)
        self.panel.bind("<Configure>", self.fit_body)
        root.bind("<MouseWheel>", self.scroll_body)
        root.bind("<Button-4>", self.scroll_body)
        root.bind("<Button-5>", self.scroll_body)
        root.bind("<FocusIn>", self.reveal_focus, add="+")

        connection = self.connection
        ttk.Label(connection, text="Подключение", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        self.method = tk.StringVar(value=USB)
        mode_row = ttk.Frame(connection, style="Surface.TFrame")
        mode_row.grid(row=1, column=0, sticky="ew", pady=(px(10), px(8)))
        mode_row.columnconfigure((0, 1, 2), weight=1, uniform="mode")
        self.mode_buttons = {}
        for column, mode in enumerate((USB, TCP, BLE)):
            button = ttk.Button(mode_row, text=mode, command=lambda mode=mode: self.pick_mode(mode))
            button.grid(row=0, column=column, sticky="nsew", padx=(0, px(4) if column < 2 else 0), ipady=px(5))
            self.mode_buttons[mode] = button
        self.hint = tk.StringVar()
        self.hint_label = ttk.Label(connection, textvariable=self.hint, style="Surface.TLabel", justify="left")
        self.hint_label.grid(row=2, column=0, sticky="ew", pady=(0, px(10)))
        self.wifi_choice = ""
        self.wifi_var = tk.StringVar(value=WIFI_COMPANION)
        self.wifi_modes = ttk.Frame(connection, style="Surface.TFrame")
        self.wifi_modes.grid(row=3, column=0, sticky="ew", pady=(0, px(8)))
        self.wifi_mode_buttons = []
        for i, (role, title) in enumerate(((WIFI_COMPANION, "Компаньон (TCP)"), (WIFI_REPEATER, "Репитер (веб)"))):
            choice = ttk.Radiobutton(self.wifi_modes, text=title, variable=self.wifi_var, value=role,
                                     command=lambda role=role: self.pick_wifi_role(role))
            choice.grid(row=0, column=i, sticky="w", padx=(0, px(6)))
            self.wifi_mode_buttons.append(choice)
        self.wifi_modes.grid_remove()
        self.target_label = ttk.Label(connection, style="FieldTitle.TLabel")
        self.target_label.grid(row=4, column=0, sticky="w", pady=(0, px(4)))
        self.address_text = tk.StringVar()
        self.address = ttk.Combobox(connection, textvariable=self.address_text, width=1, style="Mesh.TCombobox")
        self.address.grid(row=5, column=0, sticky="ew")
        self.nrf = ttk.Frame(connection, style="Surface.TFrame")
        self.nrf.grid(row=6, column=0, sticky="ew", pady=(px(10), 0))
        self.nrf.columnconfigure(0, weight=3)
        self.nrf.columnconfigure(1, weight=2)
        ttk.Label(self.nrf, text="Модель платы", style="FieldTitle.TLabel").grid(row=0, column=0, sticky="w")
        self.board = ttk.Combobox(self.nrf, values=tuple(BOARD_NAMES), state="readonly", width=1, style="Mesh.TCombobox")
        self.board.grid(row=1, column=0, sticky="ew", padx=(0, px(8)), pady=(px(4), 0))
        self.board.bind("<<ComboboxSelected>>", lambda _: self.controls())
        ttk.Label(self.nrf, text="Роль для GitHub", style="FieldTitle.TLabel").grid(row=0, column=1, sticky="w")
        self.role = ttk.Combobox(self.nrf, values=tuple(ROLE_NAMES), state="readonly", width=1, style="Mesh.TCombobox")
        self.role.grid(row=1, column=1, sticky="ew", pady=(px(4), 0))
        self.details = tk.StringVar()
        self.details_label = ttk.Label(connection, textvariable=self.details, style="Summary.TLabel", justify="left")
        self.details_label.grid(row=7, column=0, sticky="ew", pady=(px(10), 0))
        self.scan = ttk.Button(connection, text="Найти устройства", style="Secondary.TButton", command=lambda: self.start("scan"))
        self.scan.grid(row=8, column=0, sticky="ew", pady=(px(12), px(2)))
        actions = ttk.Frame(connection, style="Surface.TFrame")
        actions.grid(row=9, column=0, sticky="ew", pady=(px(3), 0))
        actions.columnconfigure(0, weight=1)
        actions.columnconfigure(1, weight=2)
        ttk.Button(actions, text="Справка", style="Outline.TButton", command=self.help).grid(
            row=0, column=0, sticky="ew", padx=(0, px(7)))
        self.info = ttk.Button(actions, text="Проверить устройство", style="Outline.TButton", command=lambda: self.start("info"))
        self.info.grid(row=0, column=1, sticky="ew")
        self.restart_loader = ttk.Button(actions, text="Перезагрузить плату",
                                         style="Outline.TButton", command=self.confirm_dfu_reset)
        self.restart_loader.grid(row=0, column=1, sticky="ew")
        self.restart_loader.grid_remove()
        self.disk_button = ttk.Button(connection, text="Диск UF2…", style="Outline.TButton", command=self.pick_disk)
        self.disk_button.grid(row=10, column=0, sticky="ew", pady=(px(6), 0))
        self.usb_console = ttk.Button(connection, text="USB-консоль…", style="Outline.TButton", command=self.open_usb_console)
        self.usb_console.grid(row=11, column=0, sticky="ew", pady=(px(6), 0))

        firmware = self.firmware
        ttk.Label(firmware, text="Прошивка", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        self.formats = tk.StringVar()
        self.format_label = ttk.Label(firmware, textvariable=self.formats, style="Surface.TLabel", justify="left")
        self.format_label.grid(row=1, column=0, sticky="w", pady=(px(10), px(5)))
        file_line = ttk.Frame(firmware, style="Surface.TFrame")
        file_line.grid(row=2, column=0, sticky="ew")
        file_line.columnconfigure(0, weight=1)
        self.file = tk.StringVar()
        self.file_entry = ttk.Entry(file_line, textvariable=self.file, width=1, state="readonly", style="Mesh.TEntry")
        self.file_entry.grid(row=0, column=0, sticky="nsew")
        self.clear = ttk.Button(file_line, text="Снять", style="Outline.TButton", command=lambda: self.file.set(""))
        self.clear.grid(row=0, column=1, padx=(px(4), 0))
        files = ttk.Frame(firmware, style="Surface.TFrame")
        files.grid(row=3, column=0, sticky="ew", pady=(px(10), px(10)))
        files.columnconfigure((0, 1, 2), weight=1, uniform="browse")
        self.browse = ttk.Button(files, text="Выбрать файл", style="Secondary.TButton", command=self.choose)
        self.browse.grid(row=0, column=0, sticky="ew", padx=(0, px(4)))
        self.github = ttk.Button(files, text="Из GitHub", style="Secondary.TButton", command=self.select_catalog_source)
        self.github.grid(row=0, column=1, sticky="ew", padx=px(4))
        self.offline = ttk.Button(files, text="Офлайн", style="Secondary.TButton", command=self.open_library)
        self.offline.grid(row=0, column=2, sticky="ew", padx=(px(4), 0))
        self.file_hint = ttk.Label(firmware, style="Surface.TLabel", foreground="#B3261E", justify="left")
        self.file_hint.grid(row=4, column=0, sticky="ew", pady=(0, px(6)))
        self.file_hint.grid_remove()
        self.web_form = ttk.Frame(firmware, style="Surface.TFrame")
        self.web_form.grid(row=5, column=0, sticky="ew", pady=(0, px(8)))
        self.web_form.columnconfigure(0, weight=1)
        ttk.Label(self.web_form, text="Модель репитера (вручную)", style="FieldTitle.TLabel").grid(sticky="w")
        self.web_board = ttk.Combobox(self.web_form, values=tuple(WEB_BOARDS), state="readonly", width=1, style="Mesh.TCombobox")
        self.web_board.grid(sticky="ew", pady=(px(4), px(7)))
        self.web_board.bind("<<ComboboxSelected>>", self.web_board_changed)
        ttk.Label(self.web_form, text="Свежий шестизначный код", style="FieldTitle.TLabel").grid(sticky="w")
        self.web_code = tk.StringVar()
        self.web_code_entry = ttk.Entry(self.web_form, textvariable=self.web_code, width=1,
                                        validate="key", validatecommand=(root.register(self.web_code_edit), "%P"),
                                        style="Mesh.TEntry")
        self.web_code_entry.grid(sticky="ew", pady=(px(4), 0))
        self.web_form.grid_remove()
        self.web_url_seen = None
        self.console_window = None
        self.console_pending = False
        self.erase_flash = tk.BooleanVar(value=False)
        self.erase_key = None
        self.erase_toggle = ttk.Checkbutton(firmware, text="Очистить память перед прошивкой",
                                          variable=self.erase_flash, style="Surface.TCheckbutton",
                                          command=self.controls)
        self.erase_toggle.grid(row=6, column=0, sticky="w", pady=(0, px(4)))
        self.buttons = {}
        for row, (name, label, action) in enumerate((
                ("update", "Обновить прошивку", lambda: self.start("update")),
                ("recovery", "Резервная копия / восстановление", self.open_recovery),
                ("export", "Сохранить DFU ZIP", lambda: self.start("export")))):
            button = ttk.Button(connection if name == "recovery" else firmware, text=label, style="Primary.TButton" if name == "update" else "Secondary.TButton" if name == "recovery" else "Outline.TButton",
                                command=action)
            button.grid(row=12 if name == "recovery" else row + 7, column=0, sticky="ew", pady=(px(6), 0))
            self.buttons[name] = button

        self.status = tk.StringVar(value="Готово к работе")
        self.percent = tk.StringVar()
        meter = ttk.Frame(root, style="Surface.TFrame", padding=(px(20), px(9), px(20), px(4)))
        meter.grid(row=2, column=0, sticky="ew")
        meter.columnconfigure(0, weight=1)
        self.status_label = ttk.Label(meter, textvariable=self.status, style="FieldTitle.TLabel", justify="left")
        self.status_label.grid(row=0, column=0, sticky="ew")
        ttk.Label(meter, textvariable=self.percent, style="ProgressPercent.TLabel").grid(
            row=0, column=1, sticky="e", padx=(px(12), 0))
        self.progress = ttk.Progressbar(meter, mode="determinate", maximum=100, style="Mesh.Horizontal.TProgressbar")
        self.progress.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(px(6), 0))
        self.progress.grid_remove()

        journal = ttk.Frame(root, style="Surface.TFrame", padding=(px(20), 0, px(20), px(10)))
        journal.grid(row=3, column=0, sticky="ew")
        journal.columnconfigure(0, weight=1)
        handle = tk.Frame(journal, width=px(32), height=px(3), background=BORDER, cursor="hand2")
        handle.grid(row=1, column=0, pady=(px(6), 0))
        handle.bind("<ButtonRelease-1>", lambda _: self.toggle_journal())
        journal_header = ttk.Frame(journal, style="Surface.TFrame")
        journal_header.grid(row=2, column=0, sticky="ew")
        journal_header.columnconfigure(0, weight=1)
        ttk.Label(journal_header, text="Журнал", style="FieldTitle.TLabel").grid(row=0, column=0, sticky="w")
        self.toggle = ttk.Button(journal_header, text="Развернуть", style="Outline.TButton", command=self.toggle_journal)
        self.toggle.grid(row=0, column=2, sticky="e")
        self.save_logs = tk.BooleanVar(value=False)
        self.save_logs_check = ttk.Checkbutton(journal_header, text="Сохранять журнал в Загрузки",
                                             variable=self.save_logs, style="Surface.TCheckbutton")
        self.save_logs_check.grid(row=0, column=1, sticky="e", padx=(px(6), px(12)))
        self.save_logs_check.grid_remove()
        self.log_area = ttk.Frame(journal, style="Field.TFrame")
        self.log_area.grid(row=4, column=0, sticky="ew", pady=(px(6), 0))
        self.log_area.columnconfigure(0, weight=1)
        self.log = tk.Text(self.log_area, wrap="word", width=1, height=7, state="disabled",
                           background=FIELD, foreground=INK, selectbackground=ACCENT, selectforeground=PANEL,
                           borderwidth=0, highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT,
                           padx=px(10), pady=px(8), font="TkFixedFont")
        self.log.grid(row=0, column=0, sticky="ew")
        scroll = ttk.Scrollbar(self.log_area, orient="vertical", command=self.log.yview, style="Mesh.Vertical.TScrollbar")
        scroll.grid(row=0, column=1, sticky="ns")
        self.log.configure(yscrollcommand=scroll.set)
        self.log_area.grid_remove()
        self.log_lines = tk.StringVar()
        self.preview = ttk.Label(journal, textvariable=self.log_lines, style="Surface.TLabel", justify="left")
        self.preview.grid(row=3, column=0, sticky="ew")
        self.preview.grid_remove()

        self.address.bind("<<ComboboxSelected>>", self.target_changed)
        self.address.bind("<Return>", self.target_changed)
        self.address_text.trace_add("write", self.address_changed)
        self.file.trace_add("write", self.file_changed)
        self.web_code.trace_add("write", lambda *_: self.controls())
        self.changed()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(100, self.poll)
        root.after(1500, self.refresh)

    def layout_cards(self, event):
        px = self.appearance.px
        wide = event.width >= px(796)
        if event.width != self.body_width:
            self.body_width = event.width
            self.body_view.itemconfigure(self.panel_window, width=event.width)
            card_width = (event.width - px(54)) // 2 if wide else event.width - px(40)
            self.wrap_labels(card_width - px(32), self.hint_label, self.format_label, self.file_hint)
            self.wrap_labels(card_width - px(54), self.details_label)
            self.wrap_labels(event.width - px(40), self.preview)
            self.wrap_labels(event.width - px(96), self.status_label)
        if self.side_by_side != wide:
            self.side_by_side = wide
            self.connection.grid(row=0, column=0, columnspan=1 if wide else 2, sticky="new",
                                 padx=(0, px(7) if wide else 0))
            self.firmware.grid(row=0 if wide else 1, column=1 if wide else 0, columnspan=1 if wide else 2,
                               sticky="new", padx=(px(7) if wide else 0, 0), pady=(0 if wide else px(14), 0))
        self.fit_body()

    def fit_body(self, _=None):
        width = self.body_view.winfo_width()
        region = f"0 0 {width} {self.panel.winfo_reqheight()}"
        if self.body_view.cget("scrollregion") != region:
            self.body_view.configure(scrollregion=region)

    def wrap_labels(self, width, *labels):
        width = max(self.appearance.px(80), width)
        for label in labels:
            label.configure(wraplength=width)

    def contains_body(self, widget):
        return str(widget).startswith(str(self.body_view) + ".") or widget == self.body_view

    def scroll_body(self, event):
        if not self.contains_body(event.widget) or self.body_view.yview() == (0.0, 1.0):
            return
        if event.num in (4, 5):
            step = -3 if event.num == 4 else 3
        else:
            delta = event.delta
            if not delta:
                return
            step = -delta if sys.platform == "darwin" else (-1 if delta > 0 else 1) * max(1, abs(delta) // 40)
        self.body_view.yview_scroll(step, "units")

    def reveal_focus(self, event):
        widget = event.widget
        if not self.contains_body(widget) or not widget.winfo_ismapped():
            return
        view = self.body_view
        top = widget.winfo_rooty() - view.winfo_rooty()
        bottom = top + widget.winfo_height()
        height = view.winfo_height()
        content_height = self.panel.winfo_reqheight()
        if top < 0:
            view.yview_moveto(max(0, (view.canvasy(0) + top) / content_height))
        elif bottom > height:
            view.yview_moveto((view.canvasy(0) + bottom - height) / content_height)

    def file_changed(self, *_):
        self.file_entry.xview_moveto(1)
        self.controls()

    def help(self):
        transport = self.method.get()
        message = HELP[transport]
        if transport == BLE:
            message += "\n\n" + HELP[DFU]
        dialog = tk.Toplevel(self.root)
        dialog.title("Справка")
        dialog.transient(self.root)
        dialog.grab_set()
        frame = ttk.Frame(dialog, padding=self.appearance.px(14))
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, wraplength=self.appearance.px(520), justify="left",
                  text=message + "\n\nКаталог показывает релизные и тестовые прошивки отдельно. Сверьте исходную и целевую сборки дельты. "
                                "Скачайте подходящий набор для офлайна заранее. Для Wi-Fi / TCP нужен доверенный ключ. "
                                "Ход работы виден в журнале.\n\nВсе действия по прошивке выполняются на свой страх и риск. "
                                "Сделайте резервную копию и обеспечьте стабильное питание.").pack(anchor="w")
        footer = ttk.Frame(frame)
        footer.pack(fill="x", pady=(8, 0))

        def check():
            if not self.busy:
                dialog.destroy()
                self.launch("app-version", self.method.get(), "", "")

        button = ttk.Button(footer, text="Проверить версию приложения", command=check)
        button.pack(side="left")
        if self.busy:
            button.state(["disabled"])
        ttk.Button(footer, text="Закрыть", command=dialog.destroy).pack(side="right")

    def open_usb_console(self, *, refresh_ports=True):
        if self.busy or self.disk or self.method.get() != USB or self.console_window:
            return
        if self.port_search is not None:
            self.console_pending = True
            return
        if refresh_ports and not self.labels:
            self.console_pending = True
            self.ports()
            return
        self.console_pending = False
        from usb_text_console import BAUDS, ENDINGS, TextSerial, console_help, console_hints

        modal = self.console_window = tk.Toplevel(self.root)
        modal.title("USB-консоль")
        modal.transient(self.root)
        modal.minsize(630, 405)
        modal.grab_set()
        body = ttk.Frame(modal, padding=12)
        body.pack(fill="both", expand=True)
        actions = ttk.Frame(body)
        actions.pack(fill="x")
        ports = dict(self.labels)
        # Keep the OS port list, not the set of devices that answered OTA.
        selected = next((name for name, path in ports.items() if path == self.target()), "")
        if not selected and len(ports) == 1:
            selected = next(iter(ports))
        port_var = tk.StringVar(value=selected)
        selector = ttk.Combobox(actions, textvariable=port_var, state="readonly", values=list(ports), width=27)
        selector.pack(side="left", padx=(0, 4))
        speed = ttk.Combobox(actions, state="readonly", values=BAUDS, width=8)
        speed.set("115200")
        speed.pack(side="left", padx=4)
        endings = ttk.Combobox(actions, state="readonly", values=list(ENDINGS), width=6)
        endings.set("CRLF")
        endings.pack(side="left", padx=4)
        dtr = tk.BooleanVar(value=bool(re.search("JTAG|TinyUSB|Nordic|nRF52|Adafruit", selected, re.I)))
        dtr_button = ttk.Checkbutton(actions, text="DTR", variable=dtr)
        dtr_button.pack(side="left", padx=4)
        status = tk.StringVar(value="" if selected else "Выберите USB-порт." if ports else "USB-порты не найдены.")
        ttk.Label(body, textvariable=status, wraplength=600).pack(anchor="w", pady=6)
        log = tk.Text(body, height=13, width=65, wrap="word", state="disabled", font="TkFixedFont")
        log.pack(fill="both", expand=True)
        edit = ttk.Frame(body)
        edit.pack(fill="x", pady=6)
        command_value = tk.StringVar()
        command = ttk.Entry(edit, state="disabled", textvariable=command_value)
        command.pack(side="left", fill="x", expand=True)
        suggestion_box = tk.Listbox(body, exportselection=False, height=6)
        hints = []
        filling_hint = False
        roles = ("Все роли", "Репитер", "Компаньон")
        role = tk.StringVar(value=roles[0])

        def role_key():
            return ("both", "rep", "comp")[roles.index(role.get())]

        def refresh_hints(*_):
            hints[:] = [] if filling_hint or command.instate(["disabled"]) else console_hints(command.get(), role_key())
            suggestion_box.delete(0, "end")
            if not hints:
                suggestion_box.place_forget()
                return
            for where, kind, _, syntax, _ in hints:
                name = {"both": "Обе роли", "rep": "Репитер", "comp": "Компаньон"}[where]
                suffix = " · Действие" if kind == "action" else ""
                suggestion_box.insert("end", f"{syntax}  [{name}{suffix}]")
            suggestion_box.selection_set(0)
            suggestion_box.place(in_=edit, relx=0, rely=0, relwidth=0.86, anchor="sw")
            suggestion_box.lift()

        def apply_hint(index):
            nonlocal filling_hint
            if not 0 <= index < len(hints):
                return "break"
            _, _, base, syntax, _ = hints[index]
            filling_hint = True
            try:
                command_value.set(base + (" " if syntax != base else ""))
                command.icursor("end")
                command.focus_set()
            finally:
                filling_hint = False
            return "break"

        def choose_hint(_=None):
            selected_hint = suggestion_box.curselection()
            return apply_hint(selected_hint[0]) if hints and selected_hint else None

        def click_hint(event):
            if hints:
                return apply_hint(suggestion_box.nearest(event.y))

        def hide_hints():
            hints.clear()
            suggestion_box.place_forget()

        def show_commands():
            guide = tk.Toplevel(modal)
            guide.title("Команды MeshCore RS")
            guide.transient(modal)
            guide.geometry("630x465")
            panel = ttk.Frame(guide, padding=12)
            panel.pack(fill="both", expand=True)
            ttk.Label(panel, text="Роль указана у каждой команды. Набор зависит от версии и платы.", wraplength=590).pack(anchor="w", pady=(0, 7))
            ttk.Button(panel, text="Закрыть", command=guide.destroy).pack(side="bottom", anchor="e", pady=(7, 0))
            scrollbar = ttk.Scrollbar(panel)
            scrollbar.pack(side="right", fill="y")
            contents = tk.Text(panel, wrap="word", yscrollcommand=scrollbar.set)
            contents.pack(side="left", fill="both", expand=True)
            scrollbar.configure(command=contents.yview)
            contents.insert("1.0", console_help(role_key()))
            contents.configure(state="disabled")

        session = None
        timer = None
        closing = False
        history = []
        cursor = 0

        def append(chunk):
            log.configure(state="normal")
            log.insert("end", chunk)
            count = int(log.count("1.0", "end-1c", "chars")[0])
            if count > 64000:
                log.delete("1.0", f"1.0 + {count - 48000} chars")
            log.see("end")
            log.configure(state="disabled")

        def controls(online=False):
            mode = "disabled" if session is not None else "readonly"
            for widget in (selector, speed, endings):
                widget.configure(state=mode)
            dtr_button.configure(state="disabled" if session is not None else "normal")
            connect.configure(text="Отключить" if session is not None else "Подключить",
                              state="normal" if session is not None or port_var.get() in ports else "disabled")
            for widget in (command, send):
                widget.configure(state="normal" if online else "disabled")
            if not online:
                hide_hints()

        def poll():
            nonlocal session, timer
            timer = None
            if session is None:
                return
            for _ in range(32):
                try:
                    kind, value = session.events.get_nowait()
                except queue.Empty:
                    break
                if kind == "connected":
                    if not closing and not session.stop.is_set():
                        status.set("")
                        controls(online=True)
                        command.focus_set()
                elif kind == "data":
                    append(value)
                elif kind == "error":
                    status.set("Порт недоступен. Закройте веб-консоль или другую программу, использующую его.")
                    append(f"\n{value}\n")
                elif kind == "closed":
                    session = None
                    if closing:
                        self.console_window = None
                        modal.destroy()
                        return
                    if not status.get().startswith("Порт недоступен"):
                        status.set("Порт закрыт.")
                    controls()
                    return
            timer = modal.after(50, poll)

        def toggle():
            nonlocal session, timer
            if session is not None:
                session.close()
                controls()
                return
            path = ports.get(port_var.get())
            if not path:
                return
            session = TextSerial(path, int(speed.get()), dtr.get())
            controls()
            status.set("Подключение…")
            session.start()
            timer = modal.after(50, poll)

        def send_line(event=None):
            nonlocal cursor
            if event is not None and hints:
                choose_hint()
                return "break"
            if session is None or command.instate(["disabled"]):
                return "break"
            text = command.get().strip()
            if text:
                try:
                    session.send(text, endings.get())
                except (queue.Full, ValueError) as exc:
                    status.set(str(exc) or "Подождите отправки предыдущей команды.")
                    return "break"
                if re.fullmatch(r"ver|mcrs|board|get name|get radio|get wifi[.]status|stats-radio|neighbors", text):
                    history.append(text)
                    del history[:-30]
                cursor = len(history)
                command.delete(0, "end")
            return "break"

        def recall(step):
            nonlocal cursor
            if hints:
                current = suggestion_box.curselection()
                at = max(0, min(len(hints) - 1, (current[0] if current else 0) + step))
                suggestion_box.selection_clear(0, "end")
                suggestion_box.selection_set(at)
                suggestion_box.see(at)
                return "break"
            if history:
                cursor = max(0, min(len(history), cursor + step))
                command.delete(0, "end")
                if cursor < len(history):
                    command.insert(0, history[cursor])
            return "break"

        def close():
            nonlocal closing
            if session is not None:
                closing = True
                modal.title("Закрытие USB-консоли…")
                session.close()
                controls()
            else:
                if timer is not None:
                    modal.after_cancel(timer)
                self.console_window = None
                modal.destroy()

        def fill(text):
            if not command.instate(["disabled"]):
                command.delete(0, "end")
                command.insert(0, text)
                command.focus_set()

        def clear():
            log.configure(state="normal")
            log.delete("1.0", "end")
            log.configure(state="disabled")

        def copy():
            modal.clipboard_clear()
            modal.clipboard_append(log.get("1.0", "end-1c"))

        def select_port(_=None):
            dtr.set(bool(re.search("JTAG|TinyUSB|Nordic|nRF52|Adafruit", port_var.get(), re.I)))
            controls()

        connect = ttk.Button(actions, text="Подключить", command=toggle)
        connect.pack(side="right")
        send = ttk.Button(edit, text="Отправить", command=send_line, style="Primary.TButton")
        send.pack(side="right", padx=(6, 0))
        shortcuts = ttk.Frame(body)
        shortcuts.pack(fill="x", pady=4)
        for text in ("ver", "mcrs", "board", "get name", "get radio", "neighbors", "stats-radio"):
            ttk.Button(shortcuts, text=text, command=lambda t=text: fill(t)).pack(side="left", padx=(0, 3))
        footer = ttk.Frame(body)
        footer.pack(fill="x")
        ttk.Button(footer, text="Очистить", command=clear).pack(side="left")
        ttk.Button(footer, text="Скопировать", command=copy).pack(side="left", padx=4)
        ttk.Button(footer, text="Закрыть", command=close).pack(side="right")
        ttk.Combobox(footer, textvariable=role, state="readonly", values=roles, width=14).pack(side="left", padx=4)
        ttk.Button(footer, text="Команды…", command=show_commands).pack(side="left")
        command_value.trace_add("write", refresh_hints)
        role.trace_add("write", refresh_hints)
        suggestion_box.bind("<Button-1>", click_hint)
        command.bind("<Tab>", choose_hint)
        selector.bind("<<ComboboxSelected>>", select_port)
        command.bind("<Return>", send_line)
        command.bind("<Up>", lambda _: recall(-1))
        command.bind("<Down>", lambda _: recall(1))
        modal.protocol("WM_DELETE_WINDOW", close)
        def escape(_):
            if hints:
                hide_hints()
            else:
                close()
            return "break"

        modal.bind("<Escape>", escape)
        controls()
        if selected:
            modal.after_idle(lambda: toggle() if self.console_window is modal and session is None else None)

    def open_recovery(self):
        if self.busy or self.method.get() != USB or self.disk:
            return
        dialog = tk.Toplevel(self.root)
        dialog.title("Резервная копия / восстановление")
        dialog.transient(self.root)
        dialog.configure(background=SCREEN)
        px = self.appearance.px
        self.appearance.header(dialog, "Резервная копия", "USB · ESP").pack(fill="x")
        body = ttk.Frame(dialog, style="Surface.TFrame", padding=px(16))
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Полная копия содержит прошивку, настройки и ключ ноды. "
                   "Восстанавливайте её на плате той же модели и ревизии.",
                   style="Surface.TLabel", wraplength=px(510), justify="left").pack(anchor="w", pady=(0, px(10)))

        def run(action):
            dialog.destroy()
            action()

        categories = ttk.Frame(body, style="Surface.TFrame")
        categories.pack(fill="x", pady=(0, px(10)))
        for col, (title, restore, labels) in enumerate((
            ("Сохранение", False, ("Сохранить ключ", "Сохранить настройки", "Сохранить полную копию")),
            ("Восстановление", True, ("Восстановить ключ", "Восстановить настройки", "Восстановить полную копию")),
        )):
            categories.columnconfigure(col, weight=1, uniform="backup")
            section = ttk.Frame(categories, style="Surface.TFrame")
            section.grid(row=0, column=col, sticky="nsew", padx=((0, px(5)) if not col else (px(5), 0)))
            ttk.Label(section, text=title, style="Surface.TLabel", font=self.appearance.strong).pack(
                anchor="w", pady=(0, px(4)))
            for label, scope in zip(labels, ("key-only", "settings-only", "full")):
                ttk.Button(section, text=label, style="Secondary.TButton",
                           command=lambda r=restore, s=scope: run(
                               lambda: self.open_esp_backup(r, scope=s))).pack(fill="x", pady=(0, px(4)))

        ttk.Separator(body).pack(fill="x", pady=(0, px(8)))
        ttk.Label(body, text="Обслуживание прошивки", style="Surface.TLabel",
                  font=self.appearance.strong).pack(anchor="w", pady=(0, px(4)))
        for label, action in (
            ("Восстановить прошивку без полной очистки", lambda: self.start("usb")),
            ("Выбрать модель вручную…", self.open_manual_usb),
        ):
            ttk.Button(body, text=label, style="Link.TButton", command=lambda a=action: run(a)).pack(
                fill="x", pady=(0, px(4)))
        ttk.Button(body, text="Закрыть", style="Page.TButton", command=dialog.destroy).pack(anchor="e", pady=(px(7), 0))
        dialog.grab_set()
        dialog.bind("<Escape>", lambda _: dialog.destroy())

    def open_esp_backup(self, restore, *, scope):
        from tkinter import simpledialog
        if self.busy or self.method.get() != USB or self.disk:
            return
        target = self.target()
        if not target:
            self.notice("Сначала выберите USB-порт ESP.")
            return
        detected = self.selected_device() or {}
        if detected.get("board") in (4, 5, 7, 9, 10):
            self.notice("Эта плата на nRF52. Резервные копии в этом разделе доступны только для ESP.")
            return
        files = [("Копия MeshCore OTA", "*.mcobak")]
        folder = firmware_library.downloads_dir() / "ota-app" / "Backups"
        try:
            if not restore:
                folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            self.notice("Не удалось создать папку копий в «Загрузках». Выберите другую папку.")
        where = str(folder) if folder.is_dir() else str(firmware_library.downloads_dir())
        if restore:
            path = filedialog.askopenfilename(parent=self.root, initialdir=where, filetypes=files)
            if not path:
                return
            prompt = ("Введите модель и ревизию платы назначения точно как при создании копии. "
                      "Сверьте её с маркировкой, а не только с чипом.")
        else:
            path = filedialog.asksaveasfilename(parent=self.root, defaultextension=".mcobak",
                         initialdir=where, initialfile=firmware_catalog.backup_file_stem(
                             detected, scope, time.strftime("%Y%m%d-%H%M%S")) + ".mcobak", filetypes=files)
            if not path:
                return
            prompt = "Введите модель и ревизию платы по маркировке."
        board = simpledialog.askstring("Модель и ревизия ESP", prompt, parent=self.root,
                                       initialvalue="" if restore else (detected.get("model") or ""))
        if not board:
            return
        separate = scope in ("settings-only", "key-only")
        role = {1: "repeater", 2: "companion"}.get(detected.get("role")) if not detected.get("text_only") else None
        if separate and not restore and role is None:
            selection = messagebox.askyesnocancel(
                "Роль MeshCore RS", "Эта плата работает компаньоном?\n\nДа: Компаньон. Нет: Репитер.",
                default="cancel", parent=self.root)
            if selection is None:
                return
            role = "companion" if selection else "repeater"
        if restore and separate:
            warning = (f"На порту {target} будут восстановлены " +
                       ("только настройки. Ключ и прошивка останутся прежними." if scope == "settings-only"
                        else "только ключ ноды. Настройки и прошивка останутся прежними. Выключите исходную ноду.") +
                       " Проверьте модель, ревизию и что активная прошивка совпадает.")
        elif restore and scope == "settings":
            warning = (f"На плате {target} будут заменены ключи и данные: nvs, meshcore, companion. "
                       "Прошивка и выбор загрузочного слота останутся прежними. "
                       "Исходную ноду нужно выключить. Платы должны иметь одинаковую активную прошивку.")
        elif restore:
            warning = (f"Плата на порту {target} будет полностью перезаписана. "
                       "Настройки и ключ ноды будут взяты из копии. Отключите исходную ноду "
                       "от сети, чтобы две ноды не использовали одну личность.")
        elif separate:
            title = "Только настройки, без ключа" if scope == "settings-only" else "Только ключ ноды, без настроек"
            warning = (f"{title} · {role}. Плата на порту {target} временно перезапустится в загрузчик. "
                       "Записи не будет. Копия не защищена паролем.")
        else:
            warning = (f"Плата на порту {target} временно перезапустится в загрузчик. "
                       "Записи не будет. Копия хранится без пароля и может содержать секреты.")
        if not messagebox.askokcancel("Восстановить ESP?" if restore else "Сохранить копию ESP?",
                                      warning, icon="warning", default="cancel", parent=self.root):
            return
        if self.busy or self.method.get() != USB or self.disk or target != self.target():
            self.notice("USB-порт изменился. Начните заново.")
            return
        if separate:
            op = ("esp-restore-" if restore else "esp-backup-") + scope
        else:
            op = ("esp-restore-settings" if scope == "settings" else "esp-restore") if restore else "esp-backup"
        self.launch(op, USB, target, path, (board, role) if separate else board)

    def open_manual_usb(self):
        if self.busy or self.method.get() != USB or self.disk:
            return
        target, path = self.target(), self.file.get()
        if not target or pathlib.Path(path).suffix.lower() != ".mcfw":
            self.notice("Выберите USB-порт и полный .mcfw из GitHub, офлайн-библиотеки или с диска. Дельта не подходит.")
            return
        import usb_flash
        dialog = tk.Toplevel(self.root)
        dialog.title("Модель не определилась / выбрать вручную")
        dialog.transient(self.root)
        body = ttk.Frame(dialog, padding=16)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Сверьте маркировку платы и выберите текущую роль.").grid(row=0, columnspan=2, sticky="w")
        models = {title: slug for slug, title in usb_flash.BOARD_TITLES.items()}
        roles = {title: code for code, title in usb_flash.FACTORY_ROLES.items()}
        plate = ttk.Combobox(body, state="readonly", values=list(models), width=27)
        kind = ttk.Combobox(body, state="readonly", values=list(roles), width=14)
        plate.grid(row=1, column=0, padx=(0, 6), pady=10, sticky="ew")
        kind.grid(row=1, column=1, pady=10, sticky="ew")

        def submit():
            slug, role = models.get(plate.get()), roles.get(kind.get())
            if not slug or not role:
                return
            try:
                with pathlib.Path(path).open("rb") as stream:
                    usb_flash.require_manual_target(path, stream.read(7), slug, role)
            except (OSError, ValueError) as exc:
                messagebox.showerror("Ручной выбор платы", str(exc), parent=dialog)
                return
            msg = (f"Записать {pathlib.Path(path).name} на {target}?\n{plate.get()} · {kind.get()}"
                   "\n\nЗагрузчик проверит чип, разметку и активный слот. Запись только в свободный слот, без стирания данных."
                   " Сверьте маркировку и не меняйте текущую роль. Все действия на свой страх и риск.")
            if not messagebox.askyesno("Подтвердите прошивку", msg, default="no", parent=dialog):
                return
            dialog.destroy()
            if self.busy or self.method.get() != USB or self.disk or self.target() != target or self.file.get() != path:
                self.notice("Устройство или файл изменились. Подтвердите прошивку заново.")
                return
            self.launch("usb-manual", USB, target, path, (slug, role))

        go = ttk.Button(body, text="Продолжить", command=submit)
        go.grid(row=2, column=1, sticky="e")
        go.state(["disabled"])
        def changed(_):
            go.state(["!disabled"] if plate.get() in models and kind.get() in roles else ["disabled"])
        plate.bind("<<ComboboxSelected>>", changed)
        kind.bind("<<ComboboxSelected>>", changed)
        ttk.Button(body, text="Отмена", command=dialog.destroy).grid(row=2, column=0, sticky="e", padx=6)
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        dialog.grab_set()

    def open_factory_files(self, catalog_only=False, library_only=False):
        if self.busy or self.method.get() != USB or self.disk:
            return
        dialog = tk.Toplevel(self.root)
        dialog.title("Роль и модель прошивки" if catalog_only or library_only else "Установить со стиранием данных")
        dialog.transient(self.root)
        dialog.grab_set()
        frame = ttk.Frame(dialog, padding=self.appearance.px(14))
        frame.pack(fill="both", expand=True)
        has_image = pathlib.Path(self.file.get()).suffix.lower() in (".mcfw", ".bin")
        boards = firmware_catalog.WEB_REPEATER_BOARDS
        roles = firmware_catalog.ROLE_LABELS
        ttk.Label(frame, text="Модель ESP и роль нужны для выбора из GitHub или офлайн.").pack(anchor="w")
        model = ttk.Combobox(frame, values=list(boards.values()), state="readonly")
        model.pack(fill="x", pady=4)
        role = ttk.Combobox(frame, values=list(roles.values()), state="readonly")
        role.pack(fill="x", pady=4)
        source = ttk.Combobox(frame, values=list(firmware_catalog.SOURCE_LABELS.values()), state="readonly")
        source.current(0)
        source.pack(fill="x", pady=4)
        def select(kind):
            if self.busy or self.method.get() != USB or self.disk:
                dialog.destroy()
                return
            if kind == "current":
                dialog.destroy()
                self.start("new")
                return
            if kind == "local":
                dialog.destroy()
                self.choose((".mcfw", ".bin"))
                return
            if model.current() < 0 or role.current() < 0:
                messagebox.showinfo("Установка по USB", "Выберите модель ESP и роль.", parent=dialog)
                return
            board_id = list(boards)[model.current()]
            role_id = list(roles)[role.current()]
            repo = list(firmware_catalog.SOURCE_LABELS)[source.current()]
            dialog.destroy()
            if kind == "online":
                self.launch("catalog-factory", USB, firmware_catalog.factory_target(board_id, role_id), repo)
            else:
                self.launch("library", USB, dict(board=board_id, role=role_id, formats=(".mcfw",),
                                                 usb=True, source=repo), "")
        for label, kind in (("Использовать выбранный файл", "current"), ("Выбрать файл с диска", "local"),
                            ("Из GitHub", "online"), ("Офлайн", "offline")):
            if (catalog_only and kind != "online") or (library_only and kind != "offline"):
                continue
            button = ttk.Button(frame, text=label, command=lambda kind=kind: select(kind))
            button.pack(fill="x", pady=3)
            if kind == "current" and not has_image:
                button.state(["disabled"])
        ttk.Label(frame, text="Выбор другой роли не запускает прошивку.\n" if catalog_only or library_only else
                             "После выбора из GitHub или офлайн снова откройте установку\n"
                             "со стиранием, чтобы проверить файл и подтвердить запись.").pack(anchor="w")
        ttk.Button(frame, text="Отмена", command=dialog.destroy).pack(anchor="e", pady=(5, 0))

    def choose(self, formats=None):
        formats = formats if formats is not None else ((".mcfw",) if self.is_wifi_web() else file_formats(self.method.get(), self.disk is not None))
        patterns = tuple(pattern for ext in formats for pattern in ("*" + ext, "*" + ext.upper()))
        path = filedialog.askopenfilename(parent=self.root, filetypes=[("Прошивка", patterns)])
        if path and pathlib.Path(path).suffix.lower() in formats:
            self.file.set(path)
            return path
        if path:
            self.notice("Выберите прошивку с расширением " + ", ".join(formats) + ".")
        return ""

    def notice(self, message):
        messagebox.showinfo("MeshCore OTA", message, parent=self.root)

    def toggle_journal(self):
        self.journal_open = not self.journal_open
        if self.journal_open:
            self.save_logs_check.grid()
            self.log_area.grid()
            self.log.see("end")
        else:
            focused = self.root.focus_get()
            if focused and str(focused).startswith(str(self.log_area) + "."):
                self.toggle.focus_set()
            self.log_area.grid_remove()
            self.save_logs_check.grid_remove()
        self.toggle.configure(text="Свернуть" if self.journal_open else "Развернуть")
        self.update_preview()

    def update_preview(self):
        if self.journal_open or not self.log_lines.get():
            self.preview.grid_remove()
        else:
            self.preview.grid()

    def ports(self, show_result=False):
        if self.disk or self.method.get() != USB or getattr(self,"console_window",None):
            return
        self.port_show_result |= show_result
        if show_result:
            self.status.set("Поиск USB-портов…")
        if self.port_search is not None:
            return
        token = self.port_generation
        self.port_search = token
        selection = self.target()
        previously = frozenset(self.labels.values())

        def run():
            try:
                ports = sorted(list_ports.comports())
                labels = {usb_port_label(port): port.device for port in ports}
            except Exception as exc:
                self.events.put(("ports", (token, None, str(exc) or type(exc).__name__)))
            else:
                nodes = None
                if show_result or (not selection and frozenset(labels.values()) != previously):
                    try:
                        import asyncio
                        from ota_app import usb_nodes
                        nodes = asyncio.run(usb_nodes(ports))
                        if nodes:
                            def identity(p):
                                return p.device, getattr(p,"vid",None), getattr(p,"pid",None), getattr(p,"serial_number",None)
                            fresh = sorted(list_ports.comports())
                            if list(map(identity,ports)) != list(map(identity,fresh)):
                                nodes = []
                                labels = {usb_port_label(port): port.device for port in fresh}
                    except (OSError, RuntimeError, ImportError) as exc:
                        self.events.put(("log", f"Проверка USB-ноды: {exc}\n"))
                self.events.put(("ports", (token, labels, None, nodes)))

        try:
            threading.Thread(target=run, daemon=True).start()
        except RuntimeError as exc:
            self.ports_finished(token, None, str(exc))

    def ports_finished(self, token, labels, error, nodes=None):
        self.port_search = None
        if self.busy or self.disk or self.method.get() != USB or getattr(self,"console_window",None):
            return
        if token != self.port_generation:
            self.ports()
            return
        report, self.port_show_result = self.port_show_result, False
        if error is not None:
            if report and not self.busy:
                self.status.set("Не удалось прочитать список USB-портов.")
                self.save_operation_log("scan", self.status.get(), error)
            if self.console_pending:
                self.root.after_idle(lambda: self.open_usb_console(refresh_ports=False))
            return
        active = frozenset(labels.values())
        found = [n for n in (nodes or ()) if n["port"] in active]
        self.usb_names = {k:v for k,v in self.usb_names.items() if k in active}
        if nodes is not None:
            self.usb_names = {n["port"]: " ".join(n["device"]["model"].split()) for n in found}
        labels = {(self.usb_names[port] + " · " + label if port in self.usb_names else label): port
                  for label, port in labels.items()}
        # Do not restyle/revalidate the form while probing an unchanged list.
        current = self.labels.get(self.address.get(), self.address.get())
        if self.checked and self.checked[0] == USB and self.checked[1] not in active:
            self.checked = self.auto_checked = None
        if labels != self.labels or tuple(self.address["values"]) != tuple(labels):
            self.labels = labels
            self.address.configure(values=tuple(self.labels))
            selected = next((label for label, device in self.labels.items() if device == current), "")
            if selected != self.address.get():
                self.address.set(selected)
                self.queue_device_check()
        if not current and len(found) == 1 and not self.target():
            row = found[0]
            self.address.set(next(label for label, port in labels.items() if port == row["port"]))
            self.checked = USB, row["port"], row["device"]
            self.auto_checked = USB, row["port"]
            self.controls()
            self.status.set("USB-нода выбрана автоматически.")
        elif not current and len(found) > 1:
            self.status.set(f"Найдено USB-нод: {len(found)}. Выберите устройство.")
        if report and not self.busy:
            if not found:
                self.status.set(f"Портов найдено: {len(self.labels)}. Без ответа MeshCore нужен ручной выбор.")
            self.save_operation_log("scan", self.status.get(), "\n".join(self.labels))
        if self.console_pending:
            self.root.after_idle(lambda: self.open_usb_console(refresh_ports=False))

    def target(self):
        transport, value = self.method.get(), self.address.get().strip()
        if transport == USB:
            return self.disk[0] if self.disk else self.labels.get(value, value)
        if transport == BLE:
            return self.ble.get(value, "")
        if transport == DFU:
            return self.dfu.get(value, {}).get("address", "")
        if re.fullmatch(r"[^:\s]+", value):
            return value + ":5000"
        return value

    def pick_mode(self, mode):
        current = BLE if self.method.get() == DFU else self.method.get()
        if self.busy or mode == current:
            return
        if current == BLE:
            if self.bt_stop_event is not None:
                self.bt_stop_event.set()
            self.bt_scan_id += 1
            self.bt_scan_active = False
            self.bt_resume = False
            self.bt_launch_after_scan = None
            self.bt_scan_deadline = 0.0
        self.method.set(mode)
        self.changed()

    def changed(self, event=None):
        self.console_pending = False
        self.port_generation += 1
        self.port_show_result = False
        self.disk = None
        self.checked = None
        self.auto_checked = None
        self.address.set("")
        self.address.configure(values=())
        transport = self.method.get()
        if transport == USB:
            self.ports()
        elif transport in (BLE, DFU):
            self.address.configure(values=tuple(self.ble) + tuple(self.dfu))
        self.target_changed()

    def target_changed(self, event=None):
        if self.method.get() in (BLE, DFU):
            next_mode = DFU if self.address.get() in self.dfu else BLE
            if self.method.get() != next_mode:
                self.method.set(next_mode)
                self.checked = None
                self.auto_checked = None
        self.board.set("")
        detected = self.nrf_detected_board()
        if detected:
            self.board.set(next((title for title, slug in BOARD_NAMES.items() if slug == detected), ""))
        path = self.file.get()
        if path and pathlib.Path(path).suffix.lower() not in file_formats(self.method.get(), self.disk is not None):
            self.file.set("")
        self.controls()
        if event is not None and getattr(event, "keysym", None) == "Return" and self.is_wifi_web():
            self.start("info")
            return "break"
        self.queue_device_check()

    def start_bluetooth_scan(self, resume=False):
        if self.busy or self.bt_scan_active or self.method.get() not in (BLE, DFU):
            return
        if not resume:
            self.bt_scan_deadline = time.monotonic() + 10
            self.bt_resume = False
            previous = self.target()
            self.bt_devices.clear()
            self.ble.clear()
            self.dfu.clear()
            self.address.configure(values=())
            self.address.set("")
            if previous:
                self.target_changed()
            self.auto_checked = None
        time_left = self.bt_scan_deadline - time.monotonic()
        if time_left <= 0:
            return
        self.bt_scan_id += 1
        token = self.bt_scan_id
        stop = threading.Event()
        self.bt_stop_event = stop
        self.bt_scan_active = True
        self.status.set("Поиск Bluetooth-устройств…")
        self.controls()

        def run_scan():
            error = None
            try:
                import asyncio
                asyncio.run(scan_bluetooth(
                    lambda record: self.events.put(("bt-record", (token, record.copy()))),
                    timeout=time_left, stop_event=stop))
            except Exception as exc:
                error = str(exc) or type(exc).__name__
            self.events.put(("bt-finished", (token, error)))

        threading.Thread(target=run_scan, daemon=True).start()

    def bluetooth_record(self, record):
        current = self.target()
        previous = self.bt_devices.get(record["address"])
        if previous is not None and previous["kind"] == "ambiguous":
            return
        self.bt_devices[record["address"]] = record
        selected = ""
        ble, dfu = {}, {}
        for address, item in self.bt_devices.items():
            kind = item["kind"]
            if kind not in ("meshcore", "dfu"):
                continue
            description = "загрузчик nRF52" if kind == "dfu" else "MeshCore"
            label = f"{item['name'] or description} · {description} ({address})"
            if kind == "meshcore":
                ble[label] = address
            else:
                dfu[label] = item
            if address == current:
                selected = label
        self.ble, self.dfu = ble, dfu
        options = tuple(ble) + tuple(dfu)
        self.address.configure(values=options)
        if not current and not self.busy and len(options) == 1:
            selected = options[0]
        if self.address.get() != selected:
            self.address.set(selected)
            self.target_changed()
        elif self.method.get() == DFU and selected and record["address"] == current:
            self.target_changed()

    @staticmethod
    def web_code_edit(text):
        return bool(re.fullmatch(r"[0-9]{0,6}", text))

    def web_board_id(self):
        return WEB_BOARDS.get(self.web_board.get(), 0)

    def web_board_changed(self, *_):
        self.file.set("")
        self.controls()

    def address_changed(self, *_):
        self.download_target_revision += 1
        if self.checked and self.checked[:2] != (self.method.get(), self.target()):
            self.checked = self.auto_checked = None
        url = wifi_ota_page.validated(self.address.get()) if self.is_wifi_web() else None
        if self.web_url_seen and url != self.web_url_seen:
            self.web_code.set("")
        self.web_url_seen = url
        self.controls()

    def pick_wifi_role(self, role):
        if self.busy or self.method.get() != TCP:
            return
        before = self.is_wifi_web()
        self.wifi_choice = role
        self.checked = self.auto_checked = None
        self.pending_update = self.pending_catalog = self.pending_library = None
        if before != self.is_wifi_web():
            self.file.set("")
            self.web_code.set("")
        self.controls()

    def is_wifi_web(self):
        if self.method.get() != TCP:
            return False
        choice = getattr(self, "wifi_choice", "")
        return choice == WIFI_REPEATER or not choice and wifi_ota_page.looks_like_web(self.address.get())

    def queue_device_check(self):
        if self.is_wifi_web() or (self.method.get() == TCP and wifi_ota_page.looks_like_web(self.address.get())):
            return
        transport, target = self.method.get(), self.target()
        key = transport, target
        if not target:
            self.auto_checked = None
            return
        if self.disk or transport == DFU or key == self.auto_checked:
            return

        def check():
            if (not self.busy and not self.disk and not self.is_wifi_web()
                    and not self.console_pending and not self.console_window
                    and key == (self.method.get(), self.target()) and key != self.auto_checked):
                if transport == BLE and self.bt_scan_active:
                    # Some Bluetooth backends cannot connect while scanning. Resume after the read.
                    self.bt_resume = True
                    self.bt_stop_event.set()
                    return
                self.auto_checked = key
                self.start("info")

        self.root.after_idle(check)

    def download_context(self):
        transport = self.method.get()
        web = self.is_wifi_web()
        target = wifi_ota_page.validated(self.address.get()) if web else self.target()
        device = self.selected_device()
        return (transport, target, web, self.wifi_choice if transport == TCP else None,
                self.disk[0] if self.disk else None, self.nrf_detected_board(),
                self.board.get(), self.role.get(), self.web_board_id() if web else None,
                self.file.get(), self.download_target_revision,
                dict(device) if device else None)

    def attach_download(self, path, asset, context, target_present=True):
        """Selecting a verified download never starts or approves installation."""
        if context != self.download_context() or not target_present:
            return
        suffix = pathlib.Path(path).suffix.casefold()
        transport = self.method.get()
        web = self.is_wifi_web()
        if suffix not in ((".mcfw",) if web else file_formats(transport, self.disk is not None)):
            return
        if asset.get("issue") or asset.get("export_only") or (suffix == ".bin" and (transport != USB or self.disk)):
            return
        if suffix == ".bin" and asset.get("source") == firmware_catalog.OMCASM:
            if firmware_library.selectable_omcasm_esp_bin(dict(asset, format=".bin"), transport == USB and not self.disk) \
                    and usb_bin_kind(path) == "application":
                self.file.set(path)
            return
        device = self.selected_device() or {}
        if suffix == ".bin" and (not device or device.get("text_only")) and not usb_bin_kind(path):
            return
        external = asset.get("source") in firmware_library.EXTERNAL_SOURCES
        board, role = asset.get("board"), asset.get("role")
        nrf = transport == DFU or self.disk is not None
        detected = self.nrf_detected_board() or (BOARD_NAMES.get(self.board.get()) if nrf else None)
        requested_role = firmware_library.ROLE_IDS.get(ROLE_NAMES.get(self.role.get()), 0) if nrf else 0
        if requested_role and role and requested_role != role:
            return
        if external:
            # Repo-local board IDs cannot establish compatibility across catalogs.
            # Match a checked device exactly, but the ESP ROM loader may work
            # with a selected USB port that cannot answer the MeshCore API.
            if (not context[1] or role not in (1, 2, 3) or
                    (device and not device.get("text_only") and not exact_catalog_board(
                        dict(external=True, boards={1: asset.get("model", "")}, roles=(role,)), device)) or
                    (suffix != ".bin" and (not device or device.get("text_only")))):
                return
            if suffix not in (".bin", ".uf2"):
                return
        else:
            if suffix == ".bin" and (not context[1] or not board or not role):
                return
            if detected and board and firmware_library.BOARD_IDS.get(detected) != board:
                return
            if (web and (board != self.web_board_id() or role != 1)
                    or device.get("board") and board and device["board"] != board
                    or device.get("role") and role and device["role"] != role):
                return
        self.file.set(path)

    def selected_device(self):
        if self.checked and self.checked[:2] == (self.method.get(), self.target()):
            return self.checked[2]
        return None

    def firmware_fit(self):
        device = self.selected_device()
        path = self.file.get()
        if self.method.get() not in (BLE, TCP) or not path or device is None:
            return "", ""
        try:
            return firmware_catalog.ota_file_fit(path, device)
        except (OSError, ValueError) as exc:
            return str(exc), ""

    def nrf_detected_board(self):
        if self.disk:
            return self.disk[1].get("board")
        if self.method.get() == DFU:
            return self.dfu.get(self.address.get(), {}).get("board")
        return None

    def update_summary(self, *_):
        if self.is_wifi_web():
            self.details.set("")
        elif self.disk:
            info = self.disk[1]
            self.details.set(" · ".join(info[k] for k in ("model", "version", "softdevice") if info.get(k)))
        elif self.selected_device() is not None:
            self.details.set(self.selected_device()["summary"])
        else:
            self.details.set("")
        if self.details.get():
            self.details_label.grid()
        else:
            self.details_label.grid_remove()

    def selected_dfu_loader(self):
        if self.method.get() == DFU:
            loader = self.dfu.get(self.address.get())
            if loader and loader.get("kind") == "dfu" and loader.get("address"):
                return loader
        return None

    def confirm_dfu_reset(self):
        loader = self.selected_dfu_loader()
        if self.busy or self.bt_launch_after_scan is not None or not loader:
            return
        target = loader["address"]
        name = loader.get("name") or "Nordic Legacy DFU"
        prompt = (
            f"Перезагрузить {name} ({target})?\n\n"
            "Файл и прошивка не записываются. Запуск рабочей прошивки проверьте на плате."
        )
        if not messagebox.askyesno("Перезагрузить плату?", prompt, default="no", parent=self.root):
            return
        if self.busy or self.bt_launch_after_scan is not None or self.selected_dfu_loader() != loader:
            self.notice("Загрузчик изменился. Подтвердите перезагрузку заново.")
            return
        self.launch("dfu-reset", DFU, target, "")

    def controls(self):
        transport = self.method.get()
        self.update_summary()
        is_uf2 = pathlib.Path(self.file.get()).suffix.lower() == ".uf2"
        nrf = transport == DFU or self.disk is not None
        web = self.is_wifi_web()
        if transport == TCP:
            self.wifi_modes.grid()
            self.wifi_var.set(WIFI_REPEATER if web else WIFI_COMPANION)
            for button in self.wifi_mode_buttons:
                button.configure(state="disabled" if self.busy else "normal")
        else:
            self.wifi_modes.grid_remove()
        if web:
            self.web_form.grid()
            self.web_board.configure(state="disabled" if self.busy else "readonly")
            self.web_code_entry.configure(state="disabled" if self.busy else "normal")
        else:
            self.web_form.grid_remove()
        self.hint.set("Репитер: вставьте ссылку из fw wifi. Модель платы подтверждайте вручную."
                      if web else "Компаньон с сервисом TCP: введите IP, порт по умолчанию 5000."
                      if transport == TCP else HINTS[transport])
        self.target_label.configure(text="Ссылка http://…/update" if web else "Загрузчик" if transport == DFU else "Адрес платы" if transport == TCP else "Устройство")
        self.formats.set("Файл прошивки  " + ", ".join((".mcfw",) if web else file_formats(transport, self.disk is not None)))
        selected_mode = BLE if transport == DFU else transport
        for mode, button in self.mode_buttons.items():
            button.configure(style="Primary.TButton" if selected_mode == mode else "Secondary.TButton",
                             state="disabled" if self.busy else "normal")
        self.address.configure(state="disabled" if self.busy or self.disk else "normal" if transport == TCP else "readonly")
        scan_label = ("Найти страницу" if web else "Найти компаньона" if transport == TCP else
                      "Найти USB-устройства" if transport == USB else "Найти Bluetooth-устройства")
        self.scan.configure(state="disabled" if self.busy or self.bt_scan_active else "normal", text=scan_label)
        self.scan.grid()
        self.info.configure(state="disabled" if self.busy or transport == DFU else "normal",
                            text="Проверить веб-страницу" if web else "Проверить устройство")
        loader = self.selected_dfu_loader()
        if transport == DFU:
            self.info.grid_remove()
        else:
            self.info.grid()
        if loader:
            self.restart_loader.grid()
            self.restart_loader.configure(state="disabled" if self.busy or self.bt_launch_after_scan else "normal")
        else:
            self.restart_loader.grid_remove()
        self.disk_button.configure(state="normal" if transport == USB and not self.busy else "disabled")
        self.disk_button.configure(text="Закрыть диск UF2" if self.disk else "Диск UF2…")
        if transport == USB:
            self.disk_button.grid()
        else:
            self.disk_button.grid_remove()
        self.browse.configure(state="disabled" if self.busy else "normal")
        self.github.configure(state="disabled" if self.busy else "normal")
        self.offline.configure(state="disabled" if self.busy else "normal")
        self.clear.configure(state="disabled" if self.busy or not self.file.get() else "normal")
        if nrf:
            self.nrf.grid()
        else:
            self.nrf.grid_remove()
        self.board.configure(state="disabled" if self.busy or self.nrf_detected_board() else "readonly")
        self.role.configure(state="disabled" if self.busy else "readonly")
        caption = ("Установить UF2 по Bluetooth" if transport == DFU else "Установить UF2 по USB"
                   if transport == USB and (self.disk or is_uf2) else "Обновить и сохранить настройки"
                   if transport == USB else "Обновить прошивку")
        issue, warning = self.firmware_fit()
        ext = pathlib.Path(self.file.get()).suffix.lower()
        show_erase = transport == USB and not (self.disk or is_uf2)
        bin_kind = usb_bin_kind(self.file.get()) if ext == ".bin" and show_erase else ""
        if ext == ".bin":
            issue = ("BIN прошивается только через физический загрузчик ESP по USB." if not show_erase else
                     "" if bin_kind else "BIN выбран, но его формат записи не подтверждён.")
        if bin_kind=="full" and not self.erase_flash.get():
            warning="Переход с MeshCore-RS? Сделайте резервную копию и прошейте полный BIN с очисткой."
        reset_app = show_erase and can_reset_app_bin(self.file.get(), bin_kind)
        if bin_kind=="application":
            warning=("Полное стирание недоступно. Сброс настроек и ключа возможен на известной разметке."
                     if reset_app else "BIN приложения без очистки. Для полной очистки нужен полный BIN.")
        self.file_hint.configure(text=issue or warning, foreground="#B3261E" if issue else MUTED)
        if issue or warning:
            self.file_hint.grid()
        else:
            self.file_hint.grid_remove()
        key = (transport, self.target(), self.file.get()) if show_erase else None
        if key != self.erase_key:
            self.erase_key = key
            self.erase_flash.set(False)
        can_erase = show_erase and (ext == ".mcfw" or bin_kind == "full" or reset_app)
        self.erase_toggle.configure(text="Сбросить настройки и ключ" if reset_app else "Очистить память перед прошивкой")
        if not can_erase:
            self.erase_flash.set(False)
        if show_erase:
            self.erase_toggle.grid()
        else:
            self.erase_toggle.grid_remove()
        self.erase_toggle.configure(state="normal" if can_erase and not self.busy else "disabled")
        if self.erase_flash.get():
            caption = "Прошить со сбросом данных" if reset_app else "Прошить с очисткой"
        elif bin_kind:
            caption = "Прошить через USB"
        selected = ext in ((".mcfw",) if web else file_formats(transport, self.disk is not None))
        ready = selected and (bool(wifi_ota_page.validated(self.address.get()) and self.web_board_id() and wifi_ota_page.code_valid(self.web_code.get()))
                              if web else not issue and (ext != ".bin" or bool(bin_kind)))
        self.buttons["update"].configure(text="Прошить репитер по Wi-Fi" if web else caption,
                                         state="normal" if not self.busy and ready else "disabled")
        if transport == USB and not (self.disk or is_uf2):
            self.buttons["recovery"].grid()
            self.buttons["recovery"].configure(state="disabled" if self.busy else "normal")
        else:
            self.buttons["recovery"].grid_remove()
        if transport == USB and not self.disk:
            self.usb_console.grid()
            self.usb_console.configure(state="disabled" if self.busy else "normal")
        else:
            self.usb_console.grid_remove()
        if transport == DFU or (transport == USB and is_uf2):
            self.buttons["export"].grid()
            self.buttons["export"].configure(state="normal" if not self.busy and is_uf2 else "disabled")
        else:
            self.buttons["export"].grid_remove()

    def refresh(self):
        if not self.busy and self.method.get() == USB and not self.disk:
            self.ports()
        self.root.after(1500, self.refresh)

    def close(self):
        if self.busy:
            self.notice("Дождитесь завершения операции.")
        else:
            if self.bt_stop_event is not None:
                self.bt_stop_event.set()
            self.root.destroy()

    def pick_disk(self, select_only=False):
        if self.disk and not select_only:
            self.port_generation += 1
            self.disk = None
            self.address.set("")
            self.ports()
            self.target_changed()
            return True
        path = filedialog.askdirectory(parent=self.root, mustexist=True, title="Выберите корень диска UF2")
        if not path:
            return False
        try:
            from nrf_flash import inspect_uf2_drive
            info = inspect_uf2_drive(path)
        except (OSError, ValueError) as exc:
            self.notice(str(exc))
            return False
        self.port_generation += 1
        self.port_show_result = False
        self.disk = (path, info)
        self.address.set(info.get("model") or path)
        self.target_changed()
        if pathlib.Path(self.file.get()).suffix.lower() != ".uf2":
            self.file.set("")
        return True

    def source_menu(self, widget, callback):
        if self.busy or self.console_window:
            return
        menus = getattr(self, "_source_menus", None)
        if menus is None:
            self._source_menus = menus = {}
        menu = menus.get(widget)
        if menu is None:
            menus[widget] = menu = tk.Menu(self.root, tearoff=False)
            for repo, title in firmware_catalog.GITHUB_SOURCE_LABELS.items():
                menu.add_command(label=title, command=lambda src=repo: callback(src))
        try:
            menu.tk_popup(widget.winfo_rootx(), widget.winfo_rooty() + widget.winfo_height())
        finally:
            menu.grab_release()

    def browse_catalog(self, source):
        if not self.busy and not self.console_window:
            self.launch("catalog-usb-index", self.method.get(), source, "")

    def select_catalog_source(self):
        self.source_menu(self.github, self.browse_catalog)

    def start(self, op, *, catalog_source=firmware_catalog.MESHCORE_RS):
        if self.busy or getattr(self,"console_window",None):
            return
        transport = self.method.get()
        if Flasher.is_wifi_web(self):
            if op == "scan":
                current = self.address.get().strip()
                url = wifi_ota_page.validated(current) if current else REPEATER_AP_PAGE
                if not url:
                    self.notice("Вставьте локальную ссылку из fw wifi, без кода.")
                    return
                self.launch("wifi-web-find", TCP, url, current)
                return
            if op in ("info", "update"):
                url = wifi_ota_page.validated(self.address.get())
                if not url:
                    self.notice("Вставьте локальный адрес http://…/update из команды fw wifi, без кода.")
                    return
                if op == "info":
                    self.launch("wifi-web-check", TCP, url, "")
                    return
                board = self.web_board_id()
                if not board:
                    self.notice("Укажите модель репитера перед прошивкой.")
                    return
                path = self.file.get()
                if not path or pathlib.Path(path).suffix.lower() != ".mcfw":
                    self.notice("Прикрепите полный подписанный .mcfw из офлайна, GitHub или с диска.")
                    return
                code = self.web_code.get()
                if not wifi_ota_page.code_valid(code):
                    self.notice("Введите свежий шестизначный код из fw wifi.")
                    return
                label = firmware_catalog.WEB_REPEATER_BOARDS[board]
                prompt = (f"{url}\n{label} · репитер · {pathlib.Path(path).name}\n\n"
                          "Модель выбрана вручную. Сверьте её и адрес с ответом именно своего репитера. "
                          "Используйте доверенную локальную сеть. Все действия выполняются на свой страх и риск. "
                          "Не отключайте питание.")
                if not messagebox.askyesno("Подтвердите прошивку репитера", prompt, parent=self.root, default="no"):
                    return
                if (self.busy or not Flasher.is_wifi_web(self) or wifi_ota_page.validated(self.address.get()) != url
                        or self.file.get() != path or self.web_board_id() != board or self.web_code.get() != code):
                    self.notice("Адрес, модель, код или файл изменились. Подтвердите прошивку заново.")
                    return
                self.web_code.set("")
                self.launch("wifi-web", TCP, (url, code, board), path)
            elif op == "catalog":
                board = self.web_board_id()
                if not board:
                    self.notice("Укажите модель репитера для поиска прошивки.")
                    return
                self.launch("catalog-web", TCP, board, catalog_source)
            return
        if op == "scan" and transport == TCP:
            self.launch("wifi-discover", TCP, "", "")
            return
        if transport == TCP and wifi_ota_page.looks_like_web(self.address.get()):
            self.notice("Для ссылки /update переключитесь на «Репитер (веб)». Для компаньона нужен адрес TCP.")
            return
        path = self.file.get()
        if op == "scan" and transport == USB:
            if self.disk:
                self.update_summary()
            else:
                self.ports(show_result=True)
            return
        if op == "scan" and transport in (BLE, DFU):
            self.start_bluetooth_scan()
            return
        if op in ("update", "usb", "new", "export"):
            path = path or self.choose()
            if not path:
                return
            extension = pathlib.Path(path).suffix.lower()
            bin_kind = ""
            if extension == ".bin":
                if transport != USB or self.disk:
                    self.notice("BIN прошивается только через физический загрузчик ESP по USB.")
                    return
                bin_kind = usb_bin_kind(path)
                if not bin_kind:
                    self.notice("Для этого BIN не подтверждены модель и формат записи. Память не изменена.")
                    return
            if op == "update" and transport == USB and not self.disk and self.erase_flash.get():
                self.erase_flash.set(False)
                self.controls()
                op = "usb-reset-data" if can_reset_app_bin(path, bin_kind) else "new"
            elif op == "update" and bin_kind:
                op = "usb"
            if op == "new" and not (transport == USB and not self.disk and
                                    (extension == ".mcfw" or bin_kind == "full")):
                self.notice("Для очистки нужен полный образ ESP .mcfw или полный BIN.")
                return
            if op == "export" and extension != ".uf2":
                self.notice("Для сохранения DFU ZIP выберите файл .uf2.")
                return
            if extension not in file_formats(transport, self.disk is not None):
                self.notice("Формат файла не подходит для этого подключения.")
                return
            if op in ("usb", "new") and extension not in (".mcfw", ".bin"):
                self.notice("Для дельты .mcfd нажмите «Обновить прошивку».")
                return
            if op == "update" and transport == USB and extension == ".uf2" and not self.disk:
                if not self.pick_disk(select_only=True):
                    return
        target = self.target()
        nrf = transport == DFU or self.disk is not None
        board = BOARD_NAMES.get(self.board.get())
        if op == "info" and self.disk:
            try:
                from nrf_flash import inspect_uf2_drive
                self.disk = (target, inspect_uf2_drive(target))
                self.target_changed()
            except (OSError, ValueError) as exc:
                self.notice(str(exc))
            return
        if op == "export":
            output = filedialog.asksaveasfilename(parent=self.root, defaultextension=".zip",
                                                  initialfile=pathlib.Path(path).stem + "-dfu.zip",
                                                  filetypes=[("Архив DFU", "*.zip")])
            if output:
                self.launch(op, transport, output, path, board)
            return
        if op == "catalog" and nrf:
            role = ROLE_NAMES.get(self.role.get())
            if not board or not role:
                self.notice("Для поиска UF2 выберите модель платы и роль прошивки.")
                return
            self.launch("catalog-uf2", transport, role, catalog_source, board)
            return
        if op == "catalog" and transport == USB:
            self.launch("catalog-usb-index", USB, catalog_source, "")
            return
        if op != "scan" and not target:
            self.notice("Выберите порт или устройство либо укажите адрес платы.")
            return
        if transport == TCP and not re.fullmatch(r"(?:\[[^]]+\]|[^:\s]+):[0-9]{1,5}", target):
            self.notice("Укажите адрес и порт, например 192.168.1.50:5000.")
            return
        dev = self.selected_device()
        if op == "update" and transport == USB and not self.disk and dev and dev.get("text_only"):
            self.open_manual_usb()
            return
        if op in ("update", "usb", "new", "usb-reset-data"):
            warning = ""
            if op == "update" and transport in (BLE, TCP):
                if self.selected_device() is None:
                    self.pending_update = transport, target, path
                    self.launch("info", transport, target, "")
                    return
                issue, warning = self.firmware_fit()
                if issue:
                    self.notice(issue)
                    return
            if nrf and not board:
                self.notice("Укажите точную модель платы перед прошивкой UF2.")
                return
            label = self.board.get() if nrf else self.address.get()
            message = f"Установить {pathlib.Path(path).name} на {label}?"
            if warning:
                message += "\n\n" + warning
            if op == "new" and pathlib.Path(path).suffix.lower() == ".mcfw":
                try:
                    with pathlib.Path(path).open("rb") as stream:
                        import usb_flash
                        esp_board, role = usb_flash.factory_target(stream.read(7))
                except (OSError, ValueError, ImportError) as exc:
                    self.notice(str(exc))
                    return
                message += f"\n\n{usb_flash.BOARD_TITLES[esp_board]} · {role}. Сверьте маркировку платы."
                message += "\n\nВся флеш-память будет очищена. Ключ, настройки и данные будут удалены."
            elif bin_kind == "full":
                message += "\n\nСверьте модель на самой плате. Образ содержит загрузчик и таблицу разделов."
                if op == "new":
                    message += "\n\nВся флеш-память будет очищена перед записью. Настройки и данные будут удалены."
                else:
                    message += "\n\nОбраз перезапишет данные в занимаемой им области флеш-памяти."
                    message += ("\n\nПри переходе с MeshCore-RS старые настройки могут мешать работе. "
                                "Сначала сохраните ключ и настройки, затем включите «Очистить память перед прошивкой».")
            elif bin_kind=="application":
                message += ("\n\nЭто BIN приложения. Загрузчик и таблица разделов сохраняются. "
                            "Сверьте маркировку платы и роль прошивки.")
                if op == "usb-reset-data":
                    message += ("\n\nСброс удалит ключ ноды, настройки, каналы, контакты и сопряжения. "
                                "Сначала сделайте резервную копию. При неизвестной разметке записи не будет.")
            elif op == "new":
                message += "\n\nПрежний ключ, контакты, каналы, настройки и сопряжения обеих ролей будут удалены."
            message += "\n\nВсе действия выполняются на свой страх и риск. Скорректируйте выбор файла при сомнениях. Не отключайте плату во время записи."
            if not messagebox.askyesno("Подтвердите прошивку", message, default="no", parent=self.root):
                return
            if (self.busy or self.method.get() != transport or self.target() != target or self.file.get() != path
                    or (nrf and BOARD_NAMES.get(self.board.get()) != board)):
                self.notice("Устройство или файл изменились. Подтвердите прошивку заново.")
                return
        self.launch(op, transport, target, catalog_source if op == "catalog" else path, board)

    def launch(self, op, transport, target, path, board=None):
        if (transport in (BLE, DFU) and op in ("update", "info", "catalog", "dfu-reset")
                and self.bt_scan_active and self.bt_stop_event is not None):
            if self.bt_launch_after_scan is None:
                self.bt_launch_after_scan = (op, transport, target, path, board)
                self.bt_resume = op == "info"
                self.bt_stop_event.set()
                if op == "dfu-reset":
                    self.controls()
            return
        if op == "scan":
            self.auto_checked = None
        elif op == "info":
            self.auto_checked = transport, target
            self.checked = None
        self.busy = True
        self.controls()
        status = {"info": "Проверка устройства…", "wifi-web-check": "Проверка веб-страницы…", "wifi-web-find": "Поиск веб-страницы…",
                  "wifi-discover": "Поиск компаньонов в локальной сети…", "dfu-reset": "Подключение для перезагрузки…"}
        self.status.set(status.get(op, "Выполняется операция…"))
        self.percent.set("")
        self.progress.configure(value=0)
        if op == "dfu-reset":
            self.progress.grid_remove()
        else:
            self.progress.grid()
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self.log_lines.set("")
        self.update_preview()
        disk = self.disk[0] if self.disk else None
        args = (op, transport, target, path, board, disk)
        if op in ("download", "library-external", "library-check"):
            args += (self.download_context(),)
        threading.Thread(target=self.worker, args=args, daemon=True).start()

    def library_context(self):
        transport = self.method.get()
        if self.is_wifi_web():
            return dict(formats=(".mcfw",), device=None, usb=False, board=self.web_board_id(), role=1)
        device = self.selected_device()
        if self.disk or transport == DFU:
            device = None
        slug = BOARD_NAMES.get(self.board.get()) or self.nrf_detected_board()
        return dict(formats=file_formats(transport, self.disk is not None), device=device,
                    usb=transport == USB and not self.disk, board=firmware_library.BOARD_IDS.get(slug, 0))

    def open_library(self, source=None):
        if self.busy or self.console_window:
            return
        if source is not None:
            self.launch("library", self.method.get(), dict(self.library_context(), source=source, browse_all=True), "")
            return
        self.source_menu(self.offline, self.open_library)

    @staticmethod
    def download_usb_identity(context):
        if context is None or context[0] != USB or not context[1] or context[4]:
            return None
        try:
            return next(((p.device, getattr(p, "vid", None), getattr(p, "pid", None),
                          getattr(p, "serial_number", None), getattr(p, "location", None))
                         for p in list_ports.comports() if p.device == context[1]), None)
        except Exception:
            return None

    @staticmethod
    def download_target_present(context, usb_before):
        if context is None:
            return False
        if context[4]:
            try:
                from nrf_flash import inspect_uf2_drive
                return inspect_uf2_drive(context[4]).get("board") == context[5]
            except (OSError, ValueError, ImportError):
                return False
        if context[0] == USB and context[1]:
            return usb_before is not None and usb_before == Flasher.download_usb_identity(context)
        return True

    def worker(self, op, transport, target, path, board, disk, download_context=None):
        stream = LogStream(self.events)

        def progress(done, total):
            self.events.put(("progress", (done, total)))

        reset_unconfirmed = ota_unconfirmed = ()
        try:
            with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
                if op == "catalog-uf2":
                    self.events.put(("catalog", firmware_catalog.catalog(firmware_catalog.uf2_target(board, target), path)))
                elif op == "app-version":
                    self.events.put(("app-version", firmware_catalog.check_app_version()))
                elif op == "catalog-factory":
                    self.events.put(("catalog", firmware_catalog.catalog(target, path)))
                elif op == "catalog-web":
                    self.events.put(("catalog", firmware_catalog.catalog(firmware_catalog.web_repeater_target(target), path)))
                elif op == "download":
                    usb_before = self.download_usb_identity(download_context)
                    file, _ = firmware_library.store(target, progress=progress)
                    self.events.put(("downloaded", (str(file), target, download_context,
                                                    self.download_target_present(download_context, usb_before))))
                elif op == "library":
                    self.events.put(("library", ("saved", firmware_library.saved(target))))
                elif op == "catalog-usb-index":
                    self.events.put(("library",("usb-catalog",firmware_library.github_catalog_index(target))))
                elif op == "library-external":
                    usb_before = self.download_usb_identity(download_context)
                    dest=firmware_library.store_external(target,target["source"],progress=progress)
                    print(f"Скачано: {dest}")
                    self.events.put(("downloaded", (str(dest), target, download_context,
                                                    self.download_target_present(download_context, usb_before))))
                elif op == "library-index":
                    self.events.put(("library",("index",firmware_library.index(source=target))))
                elif op == "library-sync":
                    result = firmware_library.sync(*target, source=path["source"], progress=progress)
                    print(f"Скачано: {result['downloaded']}. Уже в библиотеке: {result['existing']}.")
                    self.events.put(("library", ("saved", firmware_library.saved(path))))
                elif op in ("wifi-web-check", "wifi-web-find"):
                    print(wifi_ota_page.check(target))
                    if op == "wifi-web-find":
                        self.events.put(("wifi-page", (target, path)))
                elif op == "wifi-discover":
                    from wifi_discovery import discover
                    try:
                        self.events.put(("wifi-discovered", discover()))
                    except OSError as exc:
                        raise ValueError("Поиск по Wi-Fi недоступен. Укажите адрес компаньона вручную.") from exc
                elif op == "wifi-web":
                    url, code, board = target
                    print(wifi_ota_page.upload(url, code, path, progress, board=board))
                elif op == "library-check":
                    usb_before = self.download_usb_identity(download_context)
                    verified = firmware_library.verify(target["path"], target["digest"], source=target["source"])
                    if target["source"] == firmware_catalog.OMCASM and target["format"] == ".bin":
                        self.events.put(("downloaded", (str(verified), target, download_context,
                                                        self.download_target_present(download_context, usb_before))))
                    else:
                        self.events.put(("file", str(verified)))
                elif op == "export":
                    import nrf_flash
                    nrf_flash.export_dfu_zip(path, target)
                elif op == "update" and disk:
                    import nrf_flash
                    nrf_flash.write_uf2(path, disk, board, progress=progress)
                elif op == "dfu-reset" and transport == DFU:
                    import asyncio
                    import nrf_flash
                    reset_unconfirmed = nrf_flash.DfuResetUnconfirmed
                    asyncio.run(nrf_flash.reset_dfu(target))
                elif op == "update" and transport == DFU:
                    import asyncio
                    import nrf_flash
                    asyncio.run(nrf_flash.install_dfu(target, path, board, progress=progress))
                elif op.startswith(("esp-backup", "esp-restore")):
                    from esp_backup import backup, restore
                    selection = "settings-only" if op.endswith("settings-only") else "key-only" if op.endswith("key-only") else None
                    if op.startswith("esp-backup"):
                        if selection:
                            model, role = board
                            meta = backup(target, path, model, progress=progress, scope=selection, role=role)
                        else:
                            meta = backup(target, path, board, progress=progress)
                    else:
                        model, role = board if selection else (board, None)
                        meta = restore(target, path, model, acknowledge_replacement=True, role=role,
                                       scope=selection or ("settings" if op == "esp-restore-settings" else "full"),
                                       progress=progress)
                    print(f"{meta['board']} · {meta['chip']} · {meta['size']} байт · SHA-256 {meta['sha256']}")
                elif op in ("usb", "new", "usb-manual", "usb-reset-data"):
                    import usb_flash
                    image = pathlib.Path(path)
                    factory = op == "new" and image.suffix.lower() == ".mcfw"
                    args = Namespace(port=target, image=image, check=False, factory=factory,
                                     new_node=op == "new" and not factory, reset_app_data=op == "usb-reset-data")
                    if op == "usb-manual":
                        args.manual_board, args.manual_role = board
                    usb_flash.install(args, progress=progress)
                else:
                    import asyncio
                    import ota_app
                    ota_unconfirmed = ota_app.OtaVerificationUnconfirmed
                    flag = {USB: "port", BLE: "ble", TCP: "tcp"}[transport]
                    if op in ("info", "catalog"):
                        args = dict(port=None, ble=None, tcp=None, pin=None)
                        args[flag] = target
                        probe = ota_app.probe_usb_details if transport == USB and op == "info" else ota_app.probe
                        device = asyncio.run(probe(Namespace(**args)))
                        self.events.put(("device", (transport, target, device)))
                        print(device["summary"])
                        if op == "catalog":
                            self.events.put(("catalog", firmware_catalog.catalog(device, path)))
                    else:
                        asyncio.run(ota_app.main(["--" + flag, target, path], progress=progress))
            self.events.put(("done", (True, op)))
        except reset_unconfirmed as exc:
            self.events.put(("log", f"\n{exc}\n"))
            self.events.put(("dfu-reset-unconfirmed", str(exc)))
        except ota_unconfirmed as exc:
            self.events.put(("log", f"\n{exc}\n"))
            self.events.put(("unconfirmed", op))
        except (Exception, SystemExit) as exc:
            self.events.put(("log", f"\n{exc or type(exc).__name__}\n"))
            self.events.put(("done", (False, op)))

    def save_operation_log(self, operation, result, transcript):
        if not self.save_logs.get():
            return
        try:
            saved = operation_log.save_log(operation, self.method.get(), result, transcript)
            self.events.put(("log", f"Журнал сохранён в Загрузки · {saved.name}\n"))
        except OSError as exc:
            self.events.put(("log", f"Не удалось сохранить журнал в Загрузки · {exc}\n"))

    def poll(self):
        while not self.events.empty():
            kind, value = self.events.get_nowait()
            if kind == "ports":
                self.ports_finished(*value)
            elif kind == "log":
                following = self.log.yview()[1] >= 0.999
                self.log.configure(state="normal")
                self.log.insert("end", value)
                if following:
                    self.log.see("end")
                self.log.configure(state="disabled")
                last_lines = self.log.get("end-5lines", "end-1c").splitlines()
                visible_lines = [line.strip()[:170] for line in last_lines if line.strip()]
                self.log_lines.set("\n".join(visible_lines[-2:]))
                self.update_preview()
            elif kind == "progress":
                self.show_progress(*value)
            elif kind == "bt-record":
                token, record = value
                if token == self.bt_scan_id and self.method.get() in (BLE, DFU):
                    self.bluetooth_record(record)
            elif kind == "bt-finished":
                token, error = value
                if token != self.bt_scan_id:
                    continue
                self.bt_scan_active = False
                self.bt_stop_event = None
                if error:
                    self.bt_resume = False
                    if not self.busy:
                        self.status.set("Не удалось выполнить поиск Bluetooth.")
                        self.notice(error)
                elif not self.busy:
                    self.status.set(f"Найдено устройств: {len(self.ble) + len(self.dfu)}")
                pending, self.bt_launch_after_scan = self.bt_launch_after_scan, None
                self.controls()
                if not error and not self.busy and pending is not None:
                    op, transport, target, path, board = pending
                    if ((transport, target) == (self.method.get(), self.target())
                            and (op != "dfu-reset" or self.selected_dfu_loader() is not None)
                            and (op != "update" or self.file.get() == path
                                 and (transport != DFU or BOARD_NAMES.get(self.board.get()) == board))):
                        self.launch(*pending)
                    elif op == "update":
                        self.notice("Устройство или файл изменились. Подтвердите прошивку заново.")
                    elif op == "dfu-reset":
                        self.notice("Загрузчик изменился. Подтвердите перезагрузку заново.")
                if not error and not self.busy:
                    self.queue_device_check()
            elif kind == "device":
                self.checked = value
                self.update_summary()
            elif kind == "catalog":
                self.pending_catalog = value
            elif kind == "app-version":
                message = firmware_catalog.app_version_message(value)
                if value["relation"] == "newer":
                    if messagebox.askyesno("Версия MeshCore OTA", message + "\n\nОткрыть выпуск на GitHub?",
                                           parent=self.root, default="no"):
                        import webbrowser
                        webbrowser.open(value["url"])
                else:
                    messagebox.showinfo("Версия MeshCore OTA", message, parent=self.root)
            elif kind == "folder-error":
                messagebox.showwarning("Папка прошивок", value, parent=self.root)
            elif kind == "library":
                self.pending_library = value
            elif kind == "file":
                self.file.set(value)
            elif kind == "downloaded":
                self.attach_download(*value)
            elif kind == "wifi-discovered":
                self.pending_wifi = value
            elif kind == "wifi-page":
                target, original = value
                if self.is_wifi_web() and not original and not self.address.get().strip():
                    self.address.set(target)
            elif kind == "dfu-reset-unconfirmed":
                self.busy = False
                self.finish_progress(False)
                self.status.set(value)
                self.save_operation_log("dfu-reset", value, self.log.get("1.0", "end-1c"))
                self.controls()
            elif kind == "unconfirmed":
                self.busy = False
                self.checked = self.auto_checked = None
                self.finish_progress(False)
                self.status.set("Результат не подтверждён. Проверьте устройство, не повторяйте прошивку.")
                self.save_operation_log(value, self.status.get(), self.log.get("1.0", "end-1c"))
                self.controls()
            elif kind == "done":
                success, operation = value
                self.busy = False
                self.finish_progress(success)
                if success and operation in ("update", "usb", "new"):
                    self.checked = None
                    if self.disk:
                        self.disk = None
                        self.address.set("")
                        self.ports()
                    self.file.set("")
                    self.update_summary()
                if success and operation in ("wifi-web-check", "wifi-web-find"):
                    self.status.set(wifi_ota_page.AVAILABLE)
                elif success and operation == "wifi-web":
                    self.status.set(wifi_ota_page.ACCEPTED)
                elif operation.startswith(("esp-backup", "esp-restore")):
                    self.checked = self.auto_checked = None
                    if operation.startswith("esp-backup"):
                        self.status.set("Копия ESP сохранена и проверена." if success else "Копия ESP не создана.")
                    elif success and operation.endswith(("settings-only", "key-only")):
                        self.status.set("Настройки восстановлены. Ключ и прошивка не менялись."
                                        if operation.endswith("settings-only") else
                                        "Ключ восстановлен. Настройки и прошивка не менялись.")
                    elif success and operation == "esp-restore-settings":
                        self.status.set("Ключ и настройки восстановлены. Прошивка не менялась.")
                    else:
                        self.status.set("Запись проверена. Запуск платы проверьте отдельно." if success else
                                        "Восстановление не подтверждено. Подробности в журнале.")
                    self.update_summary()
                elif success and operation == "dfu-reset":
                    self.status.set("Команда отправлена. Проверьте запуск платы и повторите поиск Bluetooth.")
                else:
                    self.status.set("Операция завершена." if success else "Ошибка. Подробности в журнале.")
                self.save_operation_log(operation, self.status.get(), self.log.get("1.0", "end-1c"))
                self.controls()
                if operation == "info":
                    pending, self.pending_update = self.pending_update, None
                    if success and pending == (self.method.get(), self.target(), self.file.get()):
                        self.start("update")
                    if self.bt_resume and not self.busy:
                        self.bt_resume = False
                        self.root.after_idle(lambda: self.start_bluetooth_scan(resume=True))
                if operation == "wifi-discover":
                    devices, self.pending_wifi = self.pending_wifi, None
                    if success and self.method.get() == TCP and not self.is_wifi_web():
                        self.show_wifi_companions(devices or [])
                if self.pending_catalog is not None:
                    catalog, self.pending_catalog = self.pending_catalog, None
                    self.show_catalog(catalog)
                if self.pending_library is not None:
                    page, data = self.pending_library
                    self.pending_library = None
                    if page == "saved":
                        self.show_library(data)
                    elif page == "usb-catalog":
                        self.show_usb_catalog(data)
                    elif page == "index":
                        self.show_library_index(data)
        self.root.after(100 if self.busy or self.bt_scan_active or self.port_search is not None else 400, self.poll)

    def show_progress(self, done, total):
        if not total or not self.busy:
            return
        percent = max(0, min(99, int(100 * done / total)))
        self.progress.configure(value=percent)
        self.percent.set(f"{percent}%")
        self.status.set("Завершение операции…" if done >= total else "Передача файла…")

    def finish_progress(self, success):
        if not self.percent.get():
            self.progress.grid_remove()
        elif success:
            self.progress.configure(value=100)
            self.percent.set("100%")

    def library_window(self, title, source):
        px = self.appearance.px
        dialog = tk.Toplevel(self.root)
        dialog.title(title)
        dialog.transient(self.root)
        dialog.configure(background=SCREEN)
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        self.appearance.header(dialog, title, firmware_catalog.GITHUB_SOURCE_LABELS[source]).pack(fill="x")
        panel = ttk.Frame(dialog, padding=px(16), style="Surface.TFrame")
        panel.pack(fill="both", expand=True)
        dialog.grab_set()
        return dialog, panel

    def show_library(self, data):
        dialog, panel = self.library_window("Офлайн-библиотека", data["source"])
        px = self.appearance.px
        assets = data["files"]
        panel.columnconfigure(0, weight=1)
        ttk.Label(panel, text=f"Сохранено {data['total']} · Показано {len(assets)}",
                  style="FieldTitle.TLabel").grid(sticky="w")
        note = data["device"] or "Проверьте устройство, чтобы подобрать прошивку по модели и сборке."
        ttk.Label(panel, text=note, style="Surface.TLabel", wraplength=px(560), justify="left").grid(
            sticky="w", pady=(px(5), px(10)))
        deltas = [asset for asset in assets if asset["format"] == ".mcfd"]
        visible = assets
        only_delta = tk.BooleanVar()
        filter_button = ttk.Checkbutton(panel, text=f"Только дельты .mcfd ({len(deltas)})", variable=only_delta)
        filter_button.grid(row=2, column=0, sticky="w", pady=(0, px(6)))
        def open_folder():
            def work():
                try:
                    firmware_library.open_folder(data["source"])
                except (OSError, ValueError) as exc:
                    self.events.put(("folder-error", str(exc)))
            threading.Thread(target=work, daemon=True).start()

        ttk.Button(panel, text="Открыть папку", style="Secondary.TButton", command=open_folder).grid(
            row=2, column=0, columnspan=2, sticky="e", pady=(0, px(6)))
        if not deltas:
            filter_button.state(["disabled"])
        rows = tk.Listbox(panel, height=10, width=24, activestyle="none", background=FIELD,
                          foreground=INK, selectbackground=ACCENT, selectforeground=PANEL)
        rows.grid(row=3, column=0, sticky="nsew")
        bar = ttk.Scrollbar(panel, orient="vertical", command=rows.yview, style="Mesh.Vertical.TScrollbar")
        bar.grid(row=3, column=1, sticky="ns")
        rows.configure(yscrollcommand=bar.set)
        panel.rowconfigure(3, weight=1)
        empty = "Нет сохранённых файлов для выбранных фильтров." if data["total"] else (
            "Скачайте файлы заранее, чтобы они были доступны без интернета.")
        description = tk.StringVar(value=empty)
        ttk.Label(panel, textvariable=description, style="Surface.TLabel", wraplength=px(555), justify="left").grid(
            row=4, column=0, columnspan=2, sticky="w", pady=px(10))
        footer = ttk.Frame(panel, style="Surface.TFrame")
        footer.grid(row=5, column=0, columnspan=2, sticky="ew")

        def start(op, value=None):
            dialog.destroy()
            self.launch(op, self.method.get(), value, "")

        def choose():
            selection = rows.curselection()
            if selection:
                asset = visible[selection[0]]
                if asset.get("enabled") and not asset.get("export_only"):
                    start("library-check", asset)

        use = ttk.Button(footer, text="Выбрать", style="Primary.TButton", command=choose, state="disabled")
        use.pack(side="right")
        ttk.Button(footer, text="Закрыть", style="Outline.TButton", command=dialog.destroy).pack(side="right", padx=px(6))
        ttk.Button(footer, text="Скачать набор…", style="Secondary.TButton",
                   command=lambda: start("library-index", data["source"])).pack(side="left")

        def update(_=None):
            selection = rows.curselection()
            if selection:
                asset = visible[selection[0]]
                details = [asset["name"], f"Выпуск {asset['tag']}"]
                if asset.get("export_only"):
                    details.append("Только для скачивания. Файл доступен в папке библиотеки.")
                if asset.get("issue"):
                    details.append(asset["issue"])
                description.set("\n".join(details))
                use.configure(state="normal" if asset.get("enabled") and not asset.get("export_only") else "disabled")
            else:
                description.set(empty)
                use.configure(state="disabled")

        def refresh():
            nonlocal visible
            selection = rows.curselection()
            previous = visible[selection[0]] if selection else None
            visible = deltas if only_delta.get() else assets
            rows.delete(0, "end")
            for asset in visible:
                rows.insert("end", asset["label"])
            if visible:
                index = visible.index(previous) if previous in visible else 0
                rows.selection_set(index)
                rows.see(index)
            update()

        filter_button.configure(command=refresh)
        rows.bind("<<ListboxSelect>>", update)
        rows.bind("<Double-1>", lambda _: choose())
        rows.bind("<Return>", lambda _: choose())
        refresh()
        height = min(px(470), self.root.winfo_screenheight() - px(75))
        dialog.geometry(f"{min(px(640), self.root.winfo_screenwidth()-px(36))}x{height}")

    def show_usb_catalog(self, data):
        dialog, panel = self.library_window("Прошивки из GitHub", data["source"])
        px = self.appearance.px
        external = data.get("external",False)
        info = "Можно скачать без подключения платы. BIN устанавливается только через USB-загрузчик ESP."
        ttk.Label(panel, text=info, style="Surface.TLabel", wraplength=px(620)).pack(anchor="w", pady=(0, px(10)))
        known = self.selected_device() or {}
        default_board = exact_catalog_board(data, known)
        options = [(0,"Все модели")] + sorted(((int(k),v) for k,v in data["boards"].items()),key=lambda row:row[1])
        toolbar = ttk.Frame(panel,style="Surface.TFrame")
        toolbar.pack(fill="x")
        ttk.Label(toolbar,text="Роль",style="FieldTitle.TLabel").grid(row=0,column=0,sticky="w")
        ttk.Label(toolbar,text="Модель",style="FieldTitle.TLabel").grid(row=0,column=1,sticky="w",padx=(px(14),0))
        choices = ttk.Frame(toolbar,style="Surface.TFrame")
        choices.grid(row=1,column=0,sticky="w",pady=(px(4),px(9)))
        role = tk.IntVar(value=0)
        for code in (0, *data.get("roles",(2,1))):
            label = {0:"Все",1:"Репитер",2:"SmartUI" if data["source"]=="YaziAranea/MeshCore" else "Компаньон",3:"Сервер комнат"}[code]
            ttk.Radiobutton(choices,text=label,style="Catalog.TRadiobutton",variable=role,value=code,command=lambda:refresh()).pack(side="left",padx=(0,px(7)))
        model = ttk.Combobox(toolbar,state="readonly",values=[title for _,title in options],style="Mesh.TCombobox",width=22)
        model.grid(row=1,column=1,sticky="ew",pady=(px(4),px(9)),padx=(px(14),0))
        toolbar.columnconfigure(1,weight=1)
        model.current(0)
        row = ttk.Frame(panel,style="Surface.TFrame")
        row.pack(fill="x",pady=(0,px(6)))
        ttk.Label(row,text="Выпуски",style="FieldTitle.TLabel").pack(side="left",padx=(0,px(9)))
        recommendations = tk.BooleanVar(value=True)
        ttk.Checkbutton(row,text="Рекомендации",variable=recommendations,
                        command=lambda:refresh()).pack(side="right")
        testing = tk.BooleanVar(value=bool(data["versions"]) and all(v["prerelease"] for v in data["versions"]))
        for label, code in (("Релизные",False),("Тестовые",True)):
            ttk.Radiobutton(row,text=label,style="Catalog.TRadiobutton",variable=testing,value=code,command=lambda:refresh()).pack(side="left",padx=(0,px(8)))
        listing = ttk.Frame(panel,style="Surface.TFrame")
        listing.pack(fill="both",expand=True,pady=(0,px(5)))
        scrollbar = ttk.Scrollbar(listing,orient="vertical")
        scrollbar.pack(side="right",fill="y")
        files = tk.Listbox(listing,exportselection=False,height=7,yscrollcommand=scrollbar.set,relief="flat",activestyle="none",highlightthickness=1,
                           background=FIELD,foreground=INK,selectbackground=ACCENT,selectforeground=PANEL,
                           highlightbackground=BORDER,highlightcolor=ACCENT)
        files.pack(side="left",fill="both",expand=True)
        scrollbar.configure(command=files.yview)
        hint = tk.StringVar(value="")
        ttk.Label(panel,textvariable=hint,style="Surface.TLabel",wraplength=px(618)).pack(anchor="w",pady=(px(3),px(6)))
        footer = ttk.Frame(panel,style="Surface.TFrame")
        footer.pack(fill="x")
        visible = []

        def choose():
            indexes = files.curselection()
            if indexes and not self.busy:
                chosen = visible[indexes[0]]
                dialog.destroy()
                self.launch("library-external" if external else "download", self.method.get(), chosen, "")

        def recommend():
            if self.busy:
                return
            dialog.destroy()
            if self.method.get() == USB and not self.disk and self.target():
                self.launch("catalog", USB, self.target(), data["source"])
            else:
                self.start("catalog", catalog_source=data["source"])

        use = ttk.Button(footer,text="Скачать",command=choose,style="Primary.TButton")
        use.pack(side="right")
        ttk.Button(footer,text="Закрыть",command=dialog.destroy).pack(side="right",padx=px(8))
        if not external and ((known.get("build") and default_board) or
                             self.is_wifi_web() and self.web_board_id() or
                             self.method.get() == DFU and self.nrf_detected_board()):
            ttk.Button(footer,text="Подобрать для платы",command=recommend,style="Outline.TButton").pack(side="left")

        def refresh(_=None):
            picked = options[model.current()][0]
            active = (recommendations.get() and default_board and self.selected_device() == known
                      and any(a["board"] == default_board and a["role"] == known["role"]
                              for version in data["versions"] for a in version["assets"]))
            visible[:] = firmware_library.usb_catalog_files(
                data, default_board if active else picked, known["role"] if active else role.get(), testing.get())
            model.configure(state="disabled" if active else "readonly")
            for button in choices.winfo_children():
                button.configure(state="disabled" if active else "normal")
            files.delete(0,"end")
            for asset in visible:
                note = "   ·   только скачивание" if asset.get("export_only") else ""
                files.insert("end", f"{asset['tag']}   ·   {asset['name']}{note}")
            if visible:
                files.selection_set(0)
            use.configure(state="normal" if visible else "disabled")
            hint.set((("Модель и роль совпадают. " if active else "") + f"Файлов: {len(visible)}."
                      if visible else ("Нет тестовых файлов для выбранных фильтров." if testing.get()
                                       else "Нет релизных файлов. Можно посмотреть вкладку «Тестовые».")))
        model.bind("<<ComboboxSelected>>",refresh)
        files.bind("<Double-1>",lambda _:choose())
        files.bind("<Return>",lambda _:choose())
        refresh()
        dialog.minsize(px(560),px(450))
        dialog.geometry(f"{px(660)}x{px(510)}")
        return dialog

    def show_library_index(self, data):
        dialog, panel = self.library_window("Скачать набор", data["source"])
        px = self.appearance.px
        versions = data["versions"]
        boards = [(0, "Все платы")] + sorted(data["boards"].items(), key=lambda pair: pair[1])
        roles = [(0, "Все роли")] + [(code, {1: "Репитер", 2: "Компаньон", 3: "Сервер комнат"}[code])
                                     for code in data.get("roles", (2, 1))]
        if not versions:
            ttk.Label(panel, text="Нет доступных файлов.", style="Surface.TLabel").pack(anchor="w")
            return
        selectors = []
        for label, values in (
            ("Выпуск", [v["tag"] + (" · предварительный" if v["prerelease"] else "") for v in versions]),
            ("Модель", [label for _, label in boards]),
            ("Роль", [label for _, label in roles]),
        ):
            ttk.Label(panel, text=label, style="FieldTitle.TLabel").pack(anchor="w")
            box = ttk.Combobox(panel, values=values, state="readonly", style="Mesh.TCombobox", width=1)
            box.pack(fill="x", pady=(px(3), px(10)))
            box.current(0)
            selectors.append(box)
        version, model, role = selectors
        device = self.selected_device()
        board_id = (exact_catalog_board(data, device) if device else
                    (self.web_board_id() if self.is_wifi_web() else
                     firmware_library.BOARD_IDS.get(self.nrf_detected_board(), 0)) if not data.get("external") else 0)
        role_id = device.get("role", 0) if board_id and device else (
            1 if self.is_wifi_web() and not data.get("external") else ROLE_NAMES.get(self.role.get()))
        if isinstance(role_id, str):
            role_id = firmware_library.ROLE_IDS.get(role_id, 0)
        model.current(next((i for i, (key, _) in enumerate(boards) if int(key) == board_id), 0))
        role.current(next((i for i, (key, _) in enumerate(roles) if key == role_id), 0))
        summary = tk.StringVar()
        ttk.Label(panel, textvariable=summary, style="Surface.TLabel").pack(anchor="w", pady=(px(3), px(12)))
        footer = ttk.Frame(panel, style="Surface.TFrame")
        footer.pack(fill="x")

        def selection():
            return versions[version.current()], int(boards[model.current()][0]), roles[role.current()][0]

        def refresh(_=None):
            release, board_id, role_id = selection()
            plan = [a for a in release["assets"] if (not board_id or a["board"] == board_id)
                    and (not role_id or a["role"] == role_id)]
            size = sum(a["size"] for a in plan) / (1024 * 1024)
            summary.set(f"Файлов: {len(plan)} · {size:.1f} МиБ" if plan else "Для выбранной модели и роли файлов нет.")
            download.configure(state="normal" if plan else "disabled")

        def download_set():
            release, board_id, role_id = selection()
            dialog.destroy()
            self.launch("library-sync", self.method.get(), (release["tag"], board_id, role_id),
                        dict(self.library_context(), source=data["source"], browse_all=True))

        download = ttk.Button(footer, text="Скачать", style="Primary.TButton", command=download_set)
        download.pack(side="right")
        ttk.Button(footer, text="Назад", style="Outline.TButton",
                   command=lambda: (dialog.destroy(), self.open_library(data["source"]))).pack(side="right", padx=px(6))
        for box in selectors:
            box.bind("<<ComboboxSelected>>", refresh)
        refresh()
        dialog.minsize(px(420), 1)

    def show_wifi_companions(self, devices):
        if not devices:
            self.notice("Компаньоны, объявляющие себя по mDNS, не найдены. Проверьте сеть или введите IP и порт вручную.")
            return
        dialog = tk.Toplevel(self.root)
        dialog.title("Компаньоны Wi-Fi")
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        px = self.appearance.px
        panel = ttk.Frame(dialog, padding=px(14))
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text="Выберите компаньон. Проверка устройства выполняется отдельно.").pack(anchor="w")
        rows = tk.Listbox(panel, height=min(len(devices), 8), width=48)
        rows.pack(fill="both", expand=True, pady=px(8))
        for d in devices:
            rows.insert("end", f"{d['name']}  ·  {d['host']}:{d['port']}")
        rows.selection_set(0)
        footer = ttk.Frame(panel)
        footer.pack(fill="x")

        def choose(*_):
            selected = rows.curselection()
            if selected and not self.busy and self.method.get() == TCP and not self.is_wifi_web():
                d = devices[selected[0]]
                self.checked = self.auto_checked = None
                self.address.set(f"{d['host']}:{d['port']}")
                self.status.set("Адрес подставлен. Нажмите «Проверить устройство».")
                dialog.destroy()

        ttk.Button(footer, text="Выбрать", command=choose).pack(side="right")
        ttk.Button(footer, text="Закрыть", command=dialog.destroy).pack(side="right")
        rows.bind("<Double-1>", choose)
        rows.bind("<Return>", choose)
        rows.focus_set()

    def show_catalog(self, catalog):
        assets = catalog["assets"]
        dialog = tk.Toplevel(self.root)
        dialog.title("Прошивки из GitHub")
        dialog.transient(self.root)
        dialog.configure(background=SCREEN)
        px = self.appearance.px
        width = min(px(740), self.root.winfo_screenwidth() - px(48))
        max_height = self.root.winfo_screenheight() - px(96)

        def resize():
            dialog.update_idletasks()
            dialog.geometry(f"{max(width, dialog.winfo_width()) if dialog.winfo_ismapped() else width}x"
                            f"{min(dialog.winfo_reqheight(), max_height)}")

        source = firmware_catalog.SOURCE_LABELS.get(catalog.get("source"), "MeshCore-RS")
        self.appearance.header(dialog, "Прошивки из GitHub", source).pack(fill="x")
        frame = ttk.Frame(dialog, style="Screen.TFrame", padding=px(16))
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=catalog["device"]["summary"], wraplength=width - px(34),
                  style="Screen.TLabel").pack(anchor="w", pady=(0, px(10)))

        if self.method.get() == USB and not self.disk:
            def roles():
                dialog.destroy()
                self.open_factory_files(catalog_only=True)
            ttk.Button(frame, text="Репитер / Компаньон…", command=roles).pack(anchor="w", pady=(0, px(8)))
        channels = ttk.Frame(frame, style="Screen.TFrame")
        channels.pack(fill="x", pady=(0, px(12)))
        channels.columnconfigure((0, 1), weight=1, uniform="channel")
        buttons = []
        for column, label in enumerate(("Релизные", "Тестовые")):
            button = ttk.Button(channels, text=label, command=lambda test=bool(column): render(test))
            button.grid(row=0, column=column, sticky="ew", padx=(0, px(4) if not column else 0))
            buttons.append(button)
        recommendation = tk.BooleanVar(value=True)
        selected_channel = False
        ttk.Checkbutton(channels, text="Рекомендации", variable=recommendation,
                        command=lambda: render(selected_channel)).grid(row=1,column=0,columnspan=2,sticky="w")
        content = ttk.Frame(frame, style="Screen.TFrame")
        content.pack(fill="both", expand=True)

        def download(asset):
            if self.busy or (asset["issue"] and not messagebox.askyesno(
                    "Скачать из архива", asset["issue"] + ". Скачать файл?", parent=dialog)):
                return
            dialog.destroy()
            self.launch("download", self.method.get(), asset, "")

        def file_kind(asset):
            if asset["format"] == ".mcfd":
                return f"Дельта: r{asset['base']} → r{asset['build']} · .mcfd"
            return asset["format"]

        def file_size(asset):
            size = asset["size"]
            return f"{size / 1024:.1f} КиБ" if size >= 1024 else f"{size} Б"

        def render(test):
            nonlocal selected_channel
            selected_channel = test
            for mode, button in enumerate(buttons):
                button.configure(style="Primary.TButton" if bool(mode) == test else "Secondary.TButton")
            for child in content.winfo_children():
                child.destroy()
            matches = [asset for asset in assets if bool(asset.get("prerelease")) == test]
            device = catalog["device"]
            exact = device.get("board") and device.get("role") in (1, 2) and not any(
                device.get(k) for k in ("factory", "uf2", "web_repeater", "text_only"))
            recommended = next((i for i, asset in enumerate(matches)
                                if not asset["issue"] and asset.get("board") == device["board"]
                                and asset.get("role") == device["role"]), None) if recommendation.get() and exact else None
            if recommended is None and (not matches or recommendation.get() and exact):
                if not matches:
                    message = ("Для этой модели и роли нет тестовых файлов." if test else
                               "Для этой модели и роли нет релизных файлов.")
                    if catalog.get("latest_installed"):
                        message = "Установлена последняя версия.\n" + message
                else:
                    message = ("Установлена последняя версия." if catalog.get("latest_installed") else
                               "Подходящих обновлений для этой сборки нет.")
                ttk.Label(content, text=message, style="Screen.TLabel", wraplength=width - px(34)).pack(
                    anchor="w", pady=(0, px(6)))
            elif recommended is not None:
                choice = matches[recommended]
                featured = ttk.Frame(content, style="Recommendation.TFrame", padding=px(14))
                featured.pack(fill="x")
                featured.columnconfigure(0, weight=1)
                ttk.Label(featured, text="Для выбранной модели и роли" if catalog["device"].get("factory")
                          else "Подходит для вашего устройства", style="RecommendTitle.TLabel").grid(
                    row=0, column=0, sticky="w")
                ttk.Label(featured, text=choice["tag"], style="RecommendBuild.TLabel", wraplength=width - px(72)).grid(
                    row=1, column=0, sticky="w", pady=(px(4), 0))
                details = f"{file_kind(choice)} · {file_size(choice)}"
                if test:
                    details += " · тестовый выпуск"
                ttk.Label(featured, text=details, style="Recommend.TLabel", wraplength=width - px(72)).grid(
                    row=2, column=0, sticky="w", pady=(px(4), px(10)))
                ttk.Button(featured, text="Скачать", style="RecommendAction.TButton",
                           command=lambda: download(choice)).grid(row=3, column=0, sticky="ew")

            footer = ttk.Frame(content, style="Screen.TFrame")
            footer.pack(side="bottom", fill="x", pady=(px(10), 0))
            ttk.Button(footer, text="Закрыть", style="Page.TButton", command=dialog.destroy).pack(side="right")
            others = [asset for i, asset in enumerate(matches) if i != recommended]
            if others:
                archive = ttk.Frame(content, style="Screen.TFrame")
                archive.columnconfigure(0, weight=1)
                archive.rowconfigure(0, weight=1)
                columns = ("release", "format", "size", "status")
                tree = ttk.Treeview(archive, columns=columns, show="headings", selectmode="browse", style="Mesh.Treeview",
                                    height=4 if self.root.winfo_screenheight() < px(650) else 6)
                tree.grid(row=0, column=0, sticky="nsew")
                vertical = ttk.Scrollbar(archive, orient="vertical", style="Mesh.Vertical.TScrollbar", command=tree.yview)
                vertical.grid(row=0, column=1, sticky="ns")
                across = ttk.Scrollbar(archive, orient="horizontal", command=tree.xview)
                across.grid(row=1, column=0, sticky="ew")
                tree.configure(yscrollcommand=vertical.set, xscrollcommand=across.set)
                for name, label, col in zip(columns, ("Выпуск", "Формат", "Размер", "Состояние"), (150, 155, 80, 275)):
                    tree.heading(name, text=label)
                    tree.column(name, width=px(col), minwidth=px(col), stretch=name == "status")
                for i, asset in enumerate(others):
                    state = asset["issue"] or "Подходит"
                    tree.insert("", "end", iid=str(i), values=(asset["tag"], file_kind(asset), file_size(asset), state))

                def download_selected(event=None):
                    selected = tree.identify_row(event.y) if event and event.type == tk.EventType.ButtonPress else None
                    if not selected:
                        selection = tree.selection()
                        selected = selection[0] if selection else None
                    if selected:
                        download(others[int(selected)])

                archive_download = ttk.Button(footer, text="Скачать выбранное", style="Page.TButton", command=download_selected)
                archive_download.state(["disabled"])
                tree.bind("<<TreeviewSelect>>", lambda _: archive_download.state(["!disabled"] if tree.selection() else ["disabled"]))
                tree.bind("<Return>", download_selected)
                tree.bind("<Double-1>", lambda event: tree.identify_row(event.y) and download_selected(event))

                def toggle_archive():
                    if archive.winfo_manager():
                        archive.pack_forget()
                        archive_download.pack_forget()
                        toggle.configure(text=f"Другие файлы ({len(others)})")
                    else:
                        archive.pack(fill="both", expand=True, pady=(px(10), 0))
                        archive_download.pack(side="right")
                        toggle.configure(text="Скрыть список")
                    resize()

                toggle = ttk.Button(footer, text=f"Другие файлы ({len(others)})", style="Page.TButton", command=toggle_archive)
                toggle.pack(side="left")
                if recommended is None:
                    toggle_archive()
            resize()

        dialog.bind("<Escape>", lambda _: dialog.destroy())
        dialog.minsize(min(px(420), width), px(220))
        render(False)
        dialog.update_idletasks()
        dialog.grab_set()


if __name__ == "__main__":
    if getattr(sys, "frozen", False):
        from multiprocessing import freeze_support
        freeze_support()
    frozen_dir = getattr(sys, "_MEIPASS", None)
    fonts_dir = (pathlib.Path(frozen_dir) / "fonts" if frozen_dir else
                 pathlib.Path(__file__).resolve().parent.parent / "android-flasher" / "assets" / "fonts")
    register_noto(fonts_dir)
    root = tk.Tk()
    ui = Flasher(root)
    if "--smoke-test" in sys.argv:
        assert ui.method.get() == USB and set(ui.buttons) == {"update", "recovery", "export"}
        assert (pathlib.Path(__file__).parent / "t3s3.csv").is_file()
        ui.layout_cards(Namespace(width=ui.appearance.px(490)))
        assert ui.side_by_side is False and ui.firmware.grid_info()["row"] == 1
        ui.layout_cards(Namespace(width=ui.appearance.px(900)))
        assert ui.side_by_side is True and ui.firmware.grid_info()["column"] == 1
        ui.busy = True
        ui.progress.grid()
        for done, expected in ((0, "0%"), (25, "25%"), (100, "99%")):
            ui.events.put(("progress", (done, 100)))
            ui.poll()
            assert ui.percent.get() == expected
        ui.events.put(("done", (True, "download")))
        ui.poll()
        assert ui.percent.get() == "100%" and float(ui.progress["value"]) == 100
        ui.percent.set("")
        ui.finish_progress(success=True)
        assert not ui.progress.winfo_manager()
        assert tuple(ui.mode_buttons) == (USB, TCP, BLE)
        ui.mode_buttons[TCP].invoke()
        assert ".bin" not in file_formats(ui.method.get())
        ui.toggle_journal()
        assert ui.log_area.winfo_manager() == "grid"
        ui.toggle_journal()
        assert not ui.log_area.winfo_manager()
        ui.mode_buttons[BLE].invoke()
        ui.bluetooth_record({"kind": "dfu", "address": "test-address", "name": "T114 OTA", "board": "heltec-t114"})
        assert ui.method.get() == DFU and ui.target() == "test-address"
        assert file_formats(ui.method.get()) == (".uf2",)
        assert ui.buttons["export"].winfo_manager() == "grid"
        assert ui.restart_loader.winfo_manager() == "grid" and not ui.file.get()
        ui.show_catalog({"device": {"summary": "Heltec T114 · Компаньон", "board": 7, "role": 2}, "recommended": 0,
                         "assets": [{"tag": "v0.9.0-r194", "format": ".uf2", "base": 0,
                                     "size": 549888, "issue": "", "prerelease": False}]})
        dialog = root.grab_current()
        assert isinstance(dialog, tk.Toplevel)
        dialog.destroy()
        ui.show_catalog({"device": {"summary": "Heltec T114 · Компаньон", "board": 7, "role": 2}, "recommended": 0,
                         "assets": [{"tag": "v0.9.0-dev.22-r194", "format": ".mcfd", "base": 192,
                                     "build": 194, "size": 24576, "issue": "", "prerelease": False, "board": 7, "role": 2}]})
        dialog = root.grab_current()
        pending = [dialog]
        labels = []
        while pending:
            widget = pending.pop()
            pending.extend(widget.winfo_children())
            if isinstance(widget, ttk.Label):
                labels.append(widget.cget("text"))
        assert "v0.9.0-dev.22-r194" in labels
        assert any("Дельта: r192 → r194 · .mcfd" in label for label in labels)
        dialog.destroy()
        ui.show_catalog({"device": {"summary": "Heltec T114 · Компаньон", "board": 7, "role": 2}, "latest_installed": True,
                         "assets": [{"tag": "preview-r195", "format": ".mcfd", "base": 194, "build": 195,
                                     "size": 54218, "issue": "", "prerelease": True, "board": 7, "role": 2}]})
        dialog = root.grab_current()
        pending = [dialog]
        channel = None
        while pending:
            widget = pending.pop()
            pending.extend(widget.winfo_children())
            if isinstance(widget, ttk.Button) and widget.cget("text") == "Тестовые":
                channel = widget
        assert channel is not None
        channel.invoke()
        pending = [dialog]
        while pending:
            widget = pending.pop()
            pending.extend(widget.winfo_children())
            if isinstance(widget, ttk.Label) and widget.cget("text") == "preview-r195":
                break
        else:
            raise AssertionError("Тестовый выпуск не появился в выбранном списке.")
        dialog.destroy()
        root.destroy()
    else:
        root.mainloop()
