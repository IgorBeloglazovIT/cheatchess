import tkinter as tk
import customtkinter as ctk
import chess
import chess.engine
import threading
import keyboard
import cv2
import numpy as np
import mss
import os
import random
import ctypes

# === ГЛОБАЛЬНАЯ ТЕМА ===
ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

# === НАСТРОЙКИ ===
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STOCKFISH_PATH = os.path.join(BASE_DIR, "stockfish.exe")
TEMPLATE_DIR = os.path.join(BASE_DIR, "templates")

# Точные координаты игрового поля 8x8 (752x752, шаг клетки ровно 94px)
BOARD_COORDS = {"top": 152, "left": 560, "width": 752, "height": 752}

STRATEGIES = {
    "Классический": [],
    "Коготь Бобра": ["e2e4", "e7e5", "g1f3", "b8c6", "f1c4", "d8g5", "f3g5", "c6d4"],
    "Берсерк (Гамбит)": ["e2e4", "e7e5", "f2f4"],
    "Дебют Гроба": [
        # Главный гамбит Гроба: 1. g4 d5 2. Bg2 Bxg4 3. c4 c6 4. cxd5 cxd5 5. Qb3
        ["g2g4", "d7d5", "f1g2", "c8g4", "c2c4", "c7c6", "c4d5", "c6d5", "d1b3"],
        # Ловушка с выигрышем ладьи: 1. g4 d5 2. Bg2 Bxg4 3. c4 dxc4 4. Bxb7
        ["g2g4", "d7d5", "f1g2", "c8g4", "c2c4", "d5c4", "g2b7"],
        # Если черные укрепляют центр: 1. g4 d5 2. Bg2 c6 3. h3 e5 4. d4
        ["g2g4", "d7d5", "f1g2", "c7c6", "h2h3", "e7e5", "d2d4"],
        # Если черные отвечают 1... e5: 1. g4 e5 2. Bg2 d5 3. h3
        ["g2g4", "e7e5", "f1g2", "d7d5", "h2h3"]
    ],
    "Хаос": []
}

STRATEGY_DESCRIPTIONS = {
    "Классический": "Чистый анализ Stockfish с первого хода",
    "Коготь Бобра": "Острая ловушечная линия в открытых дебютах",
    "Берсерк (Гамбит)": "Агрессивный Королевский гамбит (1. e4 e5 2. f4)",
    "Дебют Гроба": "Дерзкий фланговый удар 1. g4 с гамбитом пешки",
    "Хаос": "Случайный легальный ход для максимальной непредсказуемости"
}


class ChessOverlay(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("ASTRION • Chess Vision")
        self.geometry("430x740")
        self.minsize(420, 720)
        self.configure(fg_color="#0f1117")
        self.attributes("-topmost", True)

        self.current_strategy = "Классический"
        self.my_color = "white"
        self.skill_level = 20
        self.overlay_window = None
        self.engine = None
        self.engine_lock = threading.Lock()
        self.is_scanning = False

        self.setup_ui()
        self.init_engine()

        self.protocol("WM_DELETE_WINDOW", self.on_close)

        try:
            keyboard.add_hotkey('space', self.trigger_scan)
        except Exception as e:
            print(f"Ошибка регистрации горячей клавиши Пробел: {e}")

    def setup_ui(self):
        # Основной контейнер с отступами
        main = ctk.CTkFrame(self, fg_color="transparent")
        main.pack(fill="both", expand=True, padx=16, pady=14)

        # === ШАПКА ===
        header = ctk.CTkFrame(main, fg_color="#181b24", corner_radius=14, border_width=1, border_color="#262b38")
        header.pack(fill="x", pady=(0, 12))

        header_top = ctk.CTkFrame(header, fg_color="transparent")
        header_top.pack(fill="x", padx=16, pady=(12, 4))

        title_lbl = ctk.CTkLabel(
            header_top,
            text="⚡ ASTRION",
            font=ctk.CTkFont(family="Segoe UI", size=22, weight="bold"),
            text_color="#ffffff"
        )
        title_lbl.pack(side="left")

        self.engine_badge = ctk.CTkLabel(
            header_top,
            text="● ENGINE READY",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color="#10b981",
            fg_color="#112924",
            corner_radius=8,
            padx=10,
            pady=3
        )
        self.engine_badge.pack(side="right")

        subtitle_lbl = ctk.CTkLabel(
            header,
            text="Computer Vision & Stockfish Assistant • Hotkey: [ПРОБЕЛ]",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color="#8b949e"
        )
        subtitle_lbl.pack(anchor="w", padx=16, pady=(0, 12))

        # === ТАБЛО РЕЗУЛЬТАТА И СТАТУСА ===
        hud = ctk.CTkFrame(main, fg_color="#161922", corner_radius=14, border_width=1, border_color="#2a3040")
        hud.pack(fill="x", pady=(0, 12))

        hud_inner = ctk.CTkFrame(hud, fg_color="transparent")
        hud_inner.pack(fill="x", padx=16, pady=12)

        left_hud = ctk.CTkFrame(hud_inner, fg_color="transparent")
        left_hud.pack(side="left", fill="both", expand=True)

        ctk.CTkLabel(
            left_hud,
            text="РЕКОМЕНДУЕМЫЙ ХОД",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color="#6e7681"
        ).pack(anchor="w")

        self.move_display = ctk.CTkLabel(
            left_hud,
            text="— → —",
            font=ctk.CTkFont(family="Consolas", size=28, weight="bold"),
            text_color="#38bdf8"
        )
        self.move_display.pack(anchor="w", pady=(2, 2))

        self.status_label = ctk.CTkLabel(
            left_hud,
            text="Ожидание команды (нажми Пробел)...",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color="#e2e8f0",
            wraplength=360,
            justify="left"
        )
        self.status_label.pack(anchor="w")

        # Главная кнопка запуска анализа
        self.scan_btn = ctk.CTkButton(
            hud,
            text="🎯  АНАЛИЗИРОВАТЬ ХОД  [ПРОБЕЛ]",
            command=self.trigger_scan,
            height=42,
            corner_radius=10,
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            fg_color="#2563eb",
            hover_color="#1d4ed8",
            text_color="#ffffff"
        )
        self.scan_btn.pack(fill="x", padx=16, pady=(0, 14))

        # === КАРТОЧКА 1: НАСТРОЙКИ ПАРТИИ ===
        settings_card = ctk.CTkFrame(main, fg_color="#181b24", corner_radius=14, border_width=1, border_color="#262b38")
        settings_card.pack(fill="x", pady=(0, 12))

        ctk.CTkLabel(
            settings_card,
            text="⚙  НАСТРОЙКИ ПАРТИИ",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color="#94a3b8"
        ).pack(anchor="w", padx=16, pady=(12, 8))

        self.color_switch = ctk.CTkSegmentedButton(
            settings_card,
            values=["Белые", "Черные"],
            command=self.change_color,
            height=36,
            corner_radius=10,
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            fg_color="#101218",
            selected_color="#3b82f6",
            selected_hover_color="#2563eb",
            unselected_color="#101218",
            unselected_hover_color="#1f2430"
        )
        self.color_switch.set("Белые")
        self.color_switch.pack(fill="x", padx=16, pady=(0, 10))

        # Слайдер уровня Stockfish
        skill_row = ctk.CTkFrame(settings_card, fg_color="transparent")
        skill_row.pack(fill="x", padx=16, pady=(0, 4))

        ctk.CTkLabel(
            skill_row,
            text="Сила Stockfish (Skill Level):",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color="#cbd5e1"
        ).pack(side="left")

        self.skill_val_lbl = ctk.CTkLabel(
            skill_row,
            text="20 / 20 (Макс.)",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color="#38bdf8"
        )
        self.skill_val_lbl.pack(side="right")

        self.skill_slider = ctk.CTkSlider(
            settings_card,
            from_=1,
            to=20,
            number_of_steps=19,
            command=self.change_skill_level,
            progress_color="#3b82f6",
            button_color="#60a5fa",
            button_hover_color="#93c5fd"
        )
        self.skill_slider.set(20)
        self.skill_slider.pack(fill="x", padx=16, pady=(0, 14))

        # === КАРТОЧКА 2: ДЕБЮТНЫЕ СТРАТЕГИИ ===
        strat_card = ctk.CTkFrame(main, fg_color="#181b24", corner_radius=14, border_width=1, border_color="#262b38")
        strat_card.pack(fill="x", pady=(0, 12))

        ctk.CTkLabel(
            strat_card,
            text="♟  ДЕБЮТНАЯ СТРАТЕГИЯ",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color="#94a3b8"
        ).pack(anchor="w", padx=16, pady=(12, 4))

        self.strat_desc_lbl = ctk.CTkLabel(
            strat_card,
            text=STRATEGY_DESCRIPTIONS[self.current_strategy],
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color="#64748b"
        )
        self.strat_desc_lbl.pack(anchor="w", padx=16, pady=(0, 8))

        strat_grid = ctk.CTkFrame(strat_card, fg_color="transparent")
        strat_grid.pack(fill="x", padx=16, pady=(0, 14))
        strat_grid.grid_columnconfigure((0, 1), weight=1)

        self.strategy_buttons = {}
        names = list(STRATEGIES.keys())
        for idx, name in enumerate(names):
            row = idx // 2
            col = idx % 2
            colspan = 2 if (idx == len(names) - 1 and len(names) % 2 == 1) else 1

            btn = ctk.CTkButton(
                strat_grid,
                text=name,
                command=lambda n=name: self.select_strategy(n),
                height=34,
                corner_radius=8,
                font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
                border_width=1
            )
            btn.grid(row=row, column=col, columnspan=colspan, padx=4, pady=4, sticky="ew")
            self.strategy_buttons[name] = btn

        self.select_strategy(self.current_strategy)

        # === КАРТОЧКА 3: КАЛИБРОВКА И ЗРЕНИЕ (CV) ===
        cv_card = ctk.CTkFrame(main, fg_color="#181b24", corner_radius=14, border_width=1, border_color="#262b38")
        cv_card.pack(fill="x")

        ctk.CTkLabel(
            cv_card,
            text="📷  КАЛИБРОВКА ЗРЕНИЯ (CV)",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            text_color="#94a3b8"
        ).pack(anchor="w", padx=16, pady=(12, 8))

        cv_btns = ctk.CTkFrame(cv_card, fg_color="transparent")
        cv_btns.pack(fill="x", padx=16, pady=(0, 14))
        cv_btns.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkButton(
            cv_btns,
            text="Обучить (Старт. поз.)",
            command=self.train_templates,
            height=34,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            fg_color="#059669",
            hover_color="#047857"
        ).grid(row=0, column=0, padx=(0, 5), sticky="ew")

        ctk.CTkButton(
            cv_btns,
            text="Проверить скриншот",
            command=self.debug_screen,
            height=34,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            fg_color="#334155",
            hover_color="#475569"
        ).grid(row=0, column=1, padx=(5, 0), sticky="ew")

    def init_engine(self):
        try:
            self.engine = chess.engine.SimpleEngine.popen_uci(STOCKFISH_PATH)
            self.engine.configure({"Skill Level": self.skill_level})
        except Exception as e:
            print(f"Ошибка Stockfish: {e}")
            self.engine_badge.configure(text="● ENGINE ERROR", text_color="#ef4444", fg_color="#2c1518")
            self.set_status(f"Ошибка запуска Stockfish: {e}", "#ef4444")

    def change_skill_level(self, val):
        level = int(round(val))
        self.skill_level = level
        suffix = " (Макс.)" if level == 20 else (" (Новичок)" if level <= 5 else "")
        self.skill_val_lbl.configure(text=f"{level} / 20{suffix}")
        if self.engine:
            try:
                with self.engine_lock:
                    self.engine.configure({"Skill Level": level})
            except Exception:
                pass

    def set_status(self, text, color="#e2e8f0", move_text=None):
        def _update():
            self.status_label.configure(text=text, text_color=color)
            if move_text is not None:
                self.move_display.configure(text=move_text)

        try:
            self.after(0, _update)
        except Exception:
            pass

    def change_color(self, value):
        self.my_color = "white" if value == "Белые" else "black"
        self.set_status(f"Активная сторона: {value}", "#38bdf8")

    def select_strategy(self, strategy_name):
        self.current_strategy = strategy_name
        desc = STRATEGY_DESCRIPTIONS.get(strategy_name, "")
        self.strat_desc_lbl.configure(text=desc)

        for name, btn in self.strategy_buttons.items():
            if name == strategy_name:
                btn.configure(
                    fg_color="#10b981",
                    hover_color="#059669",
                    border_color="#34d399",
                    text_color="#ffffff"
                )
            else:
                btn.configure(
                    fg_color="#101218",
                    hover_color="#1f2430",
                    border_color="#262b38",
                    text_color="#cbd5e1"
                )

    def trigger_scan(self, event=None):
        if self.is_scanning:
            return
        self.is_scanning = True
        self.set_status("Сканирование доски и расчет хода...", "#38bdf8", "⏳ ...")
        threading.Thread(target=self.process_board, daemon=True).start()

    def grab_screen(self):
        with mss.mss() as sct:
            monitor = {
                "top": BOARD_COORDS["top"],
                "left": BOARD_COORDS["left"],
                "width": BOARD_COORDS["width"],
                "height": BOARD_COORDS["height"]
            }
            img = np.array(sct.grab(monitor))
            return cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)

    @staticmethod
    def extract_square_roi(img_gray, row, col, sq_w, sq_h):
        """Вырезает центральную область клетки (без краев и букв/цифр координат)."""
        y1, y2 = int(round(row * sq_h)), int(round((row + 1) * sq_h))
        x1, x2 = int(round(col * sq_w)), int(round((col + 1) * sq_w))
        square = img_gray[y1:y2, x1:x2]

        margin_y = max(1, int(square.shape[0] * 0.11))
        margin_x = max(1, int(square.shape[1] * 0.11))
        roi = square[margin_y:-margin_y, margin_x:-margin_x]
        return cv2.resize(roi, (64, 64), interpolation=cv2.INTER_AREA)

    @staticmethod
    def normalize_piece(roi_gray):
        """
        Удаляет фон клетки (светлый, темный или подсвеченный), оставляя только
        чистую маску фигуры:
        - 0: темные пиксели (черные фигуры и контуры белых фигур)
        - 255: светлые пиксели (внутренняя заливка белых фигур)
        - 128: фон любой клетки (диапазон яркости 85..235)
        """
        if roi_gray.shape != (64, 64):
            roi_gray = cv2.resize(roi_gray, (64, 64), interpolation=cv2.INTER_AREA)
        norm = np.full_like(roi_gray, 128, dtype=np.uint8)
        norm[roi_gray < 85] = 0
        norm[roi_gray > 235] = 255
        return cv2.GaussianBlur(norm, (3, 3), 0)

    def debug_screen(self):
        img = self.grab_screen()
        sq_w = BOARD_COORDS["width"] / 8.0
        sq_h = BOARD_COORDS["height"] / 8.0
        for i in range(1, 8):
            x = int(round(i * sq_w))
            y = int(round(i * sq_h))
            cv2.line(img, (x, 0), (x, BOARD_COORDS["height"]), (0, 0, 255), 2)
            cv2.line(img, (0, y), (BOARD_COORDS["width"], y), (0, 0, 255), 2)

        debug_path = os.path.join(BASE_DIR, "debug_board.png")
        cv2.imwrite(debug_path, img)
        self.set_status("Сетка сохранена в debug_board.png!", "#e2e8f0")

    def train_templates(self):
        os.makedirs(TEMPLATE_DIR, exist_ok=True)
        img = self.grab_screen()
        img_gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

        start_board = [
            'r', 'n', 'b', 'q', 'k', 'b', 'n', 'r',
            'p', 'p', 'p', 'p', 'p', 'p', 'p', 'p',
            '', '', '', '', '', '', '', '',
            '', '', '', '', '', '', '', '',
            '', '', '', '', '', '', '', '',
            '', '', '', '', '', '', '', '',
            'P', 'P', 'P', 'P', 'P', 'P', 'P', 'P',
            'R', 'N', 'B', 'Q', 'K', 'B', 'N', 'R'
        ]

        if self.my_color == "black":
            start_board = start_board[::-1]

        sq_w = BOARD_COORDS["width"] / 8.0
        sq_h = BOARD_COORDS["height"] / 8.0

        for i, piece in enumerate(start_board):
            if piece:
                row, col = i // 8, i % 8
                roi = self.extract_square_roi(img_gray, row, col, sq_w, sq_h)
                prefix = 'w' if piece.isupper() else 'b'
                out_path = os.path.join(TEMPLATE_DIR, f"{prefix}{piece.lower()}.png")
                cv2.imwrite(out_path, roi)

        self.set_status("Шаблоны успешно обучены! Жми Пробел.", "#10b981")

    def load_templates(self):
        templates = {}
        if not os.path.exists(TEMPLATE_DIR):
            return templates

        for file in os.listdir(TEMPLATE_DIR):
            if file.endswith(".png"):
                name = file.replace(".png", "")
                if len(name) == 2 and name[0] in ('w', 'b') and name[1] in "prnbqk":
                    path = os.path.join(TEMPLATE_DIR, file)
                    t_img = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
                    if t_img is not None:
                        if t_img.shape != (64, 64):
                            margin_y = max(1, int(t_img.shape[0] * 0.11))
                            margin_x = max(1, int(t_img.shape[1] * 0.11))
                            t_img = t_img[margin_y:-margin_y, margin_x:-margin_x]
                            t_img = cv2.resize(t_img, (64, 64), interpolation=cv2.INTER_AREA)
                        templates[name] = self.normalize_piece(t_img)
        return templates

    def recognize_board(self):
        templates = self.load_templates()
        if not templates:
            print("Ошибка: Нет папки templates или она пуста!")
            return None

        img = self.grab_screen()
        img_gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

        sq_w = BOARD_COORDS["width"] / 8.0
        sq_h = BOARD_COORDS["height"] / 8.0

        grid = []
        for row in range(8):
            grid_row = []
            for col in range(8):
                roi = self.extract_square_roi(img_gray, row, col, sq_w, sq_h)

                dark_ratio = float(np.mean(roi < 85))
                bright_ratio = float(np.mean(roi > 235))

                # Пустая клетка: нет ни темного контура, ни белой заливки фигуры
                if dark_ratio < 0.04 and bright_ratio < 0.04:
                    grid_row.append("1")
                    continue

                # У белых фигур есть яркая белая заливка (> 235), у черных её нет
                piece_color = 'w' if bright_ratio > 0.08 else 'b'
                norm_roi = self.normalize_piece(roi)

                best_match = None
                max_val = -1.0
                for t_name, t_norm in templates.items():
                    if t_name[0] != piece_color:
                        continue
                    res = cv2.matchTemplate(norm_roi, t_norm, cv2.TM_CCOEFF_NORMED)
                    _, val, _, _ = cv2.minMaxLoc(res)
                    if val > max_val:
                        max_val = val
                        best_match = t_name

                if best_match and max_val > 0.55:
                    piece_char = best_match[1]
                    if piece_color == 'w':
                        piece_char = piece_char.upper()
                    grid_row.append(piece_char)
                else:
                    grid_row.append("1")
            grid.append(grid_row)

        # Если играем за черных, доска на экране перевернута
        if self.my_color == "black":
            grid = [row[::-1] for row in reversed(grid)]

        board_fen_rows = []
        for grid_row in grid:
            compressed = ""
            count = 0
            for char in grid_row:
                if char == '1':
                    count += 1
                else:
                    if count > 0:
                        compressed += str(count)
                        count = 0
                    compressed += char
            if count > 0:
                compressed += str(count)
            board_fen_rows.append(compressed)

        turn = "w" if self.my_color == "white" else "b"
        piece_placement = "/".join(board_fen_rows)

        # Права на рокировку, если короли и ладьи стоят на стартовых полях
        castling = ""
        if grid[7][4] == 'K':
            if grid[7][7] == 'R':
                castling += 'K'
            if grid[7][0] == 'R':
                castling += 'Q'
        if grid[0][4] == 'k':
            if grid[0][7] == 'r':
                castling += 'k'
            if grid[0][0] == 'r':
                castling += 'q'
        if not castling:
            castling = "-"

        full_fen = f"{piece_placement} {turn} {castling} - 0 1"
        print(f"\n[CV FEN]: {full_fen}")

        try:
            board = chess.Board(full_fen)
            if board.is_valid():
                return board
            else:
                fallback_fen = f"{piece_placement} {turn} - - 0 1"
                board_fallback = chess.Board(fallback_fen)
                if board_fallback.is_valid():
                    return board_fallback
                print(f"Ошибка: FEN невалиден (код статуса: {board.status()}).")
        except Exception as e:
            print(f"Ошибка парсинга FEN: {e}")

        return None

    def get_strategy_move(self, board):
        """Ищет текущую позицию в дебютных линиях выбранной стратегии."""
        opening_data = STRATEGIES.get(self.current_strategy, [])
        if not opening_data:
            return None

        lines = opening_data if isinstance(opening_data[0], list) else [opening_data]
        target_pieces = board.board_fen()

        for line in lines:
            sim_board = chess.Board()
            for uci_move in line:
                move = chess.Move.from_uci(uci_move)
                if sim_board.board_fen() == target_pieces and sim_board.turn == board.turn:
                    if move in board.legal_moves:
                        return move
                    break
                if move in sim_board.legal_moves:
                    sim_board.push(move)
                else:
                    break

        return None

    def process_board(self):
        try:
            board = self.recognize_board()
            if not board:
                self.set_status("Ошибка распознавания! Проверь доску на экране.", "#ef4444", "ОШИБКА")
                return

            best_move = None
            source_label = "Stockfish"

            if self.current_strategy == "Хаос":
                legal = list(board.legal_moves)
                if legal:
                    best_move = random.choice(legal)
                    source_label = "Хаос (Рандом)"
            elif self.current_strategy in STRATEGIES and STRATEGIES[self.current_strategy]:
                best_move = self.get_strategy_move(board)
                if best_move:
                    source_label = f"Стратегия «{self.current_strategy}»"
                else:
                    best_move = self.get_engine_move(board)
            else:
                best_move = self.get_engine_move(board)

            if best_move:
                uci = best_move.uci()
                pretty_move = f"{uci[:2].upper()} → {uci[2:4].upper()}"
                self.after(0, lambda m=best_move: self.draw_arrow(m))
                self.set_status(f"Источник: {source_label}", "#10b981", pretty_move)
            else:
                self.set_status("Ходов нет (партия завершена).", "#f59e0b", "—")
        except Exception as e:
            print(f"Критическая ошибка при анализе: {e}")
            self.set_status("Ошибка анализа. Смотри консоль.", "#ef4444", "ОШИБКА")
        finally:
            self.is_scanning = False

    def get_engine_move(self, board):
        if not self.engine:
            return None
        with self.engine_lock:
            result = self.engine.play(board, chess.engine.Limit(time=0.8))
            return result.move

    def make_window_clickthrough(self, window):
        """Делает окно оверлея прозрачным для кликов мыши в Windows."""
        try:
            hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
            if not hwnd:
                hwnd = window.winfo_id()
            gwl_exstyle = -20
            ws_ex_layered = 0x00080000
            ws_ex_transparent = 0x00000020
            style = ctypes.windll.user32.GetWindowLongW(hwnd, gwl_exstyle)
            ctypes.windll.user32.SetWindowLongW(hwnd, gwl_exstyle, style | ws_ex_layered | ws_ex_transparent)
        except Exception:
            pass

    def draw_arrow(self, move):
        if self.overlay_window and self.overlay_window.winfo_exists():
            self.overlay_window.destroy()

        self.overlay_window = tk.Toplevel(self)
        self.overlay_window.overrideredirect(True)
        self.overlay_window.geometry(f"{self.winfo_screenwidth()}x{self.winfo_screenheight()}+0+0")
        self.overlay_window.attributes("-topmost", True)
        self.overlay_window.attributes("-transparentcolor", "black")
        self.overlay_window.configure(bg="black")

        canvas = tk.Canvas(
            self.overlay_window,
            width=self.winfo_screenwidth(),
            height=self.winfo_screenheight(),
            bg="black",
            highlightthickness=0
        )
        canvas.pack()

        self.overlay_window.update_idletasks()
        self.make_window_clickthrough(self.overlay_window)

        sq_w = BOARD_COORDS["width"] / 8.0
        sq_h = BOARD_COORDS["height"] / 8.0

        def get_coords(square):
            file = chess.square_file(square)
            rank = chess.square_rank(square)
            if self.my_color == "black":
                file = 7 - file
            else:
                rank = 7 - rank
            x = BOARD_COORDS["left"] + (file * sq_w) + (sq_w / 2.0)
            y = BOARD_COORDS["top"] + (rank * sq_h) + (sq_h / 2.0)
            return x, y

        start_x, start_y = get_coords(move.from_square)
        end_x, end_y = get_coords(move.to_square)

        # Подсветка стартовой клетки кружком и красивая стрелка
        r = 10
        canvas.create_oval(
            start_x - r, start_y - r, start_x + r, start_y + r,
            fill="#10b981", outline="#10b981"
        )
        canvas.create_line(
            start_x,
            start_y,
            end_x,
            end_y,
            arrow=tk.LAST,
            fill="#10b981",
            width=9,
            capstyle=tk.ROUND,
            arrowshape=(18, 22, 7)
        )
        self.overlay_window.after(3000, self.overlay_window.destroy)

    def on_close(self):
        try:
            keyboard.unhook_all_hotkeys()
        except Exception:
            pass
        if self.engine:
            try:
                self.engine.quit()
            except Exception:
                pass
        self.destroy()


if __name__ == "__main__":
    app = ChessOverlay()
    app.mainloop()
