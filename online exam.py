# Online Examination System — Kivy Only
# Single-file project using Kivy + sqlite3
# How to run:
#   1) pip install kivy
#   2) python main.py

import os
import random
import sqlite3
from dataclasses import dataclass

from kivy.app import App
from kivy.clock import Clock
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.screenmanager import Screen, ScreenManager, FadeTransition
from kivy.uix.textinput import TextInput
from kivy.uix.togglebutton import ToggleButton

DB_PATH = "exam_kivy.db"

# ---------------------- Data Models ----------------------
@dataclass
class Question:
    id: int
    text: str
    options: list  # [opt1, opt2, opt3, opt4]
    answer: str

# ---------------------- Database Helpers ----------------------
class ExamDB:
    def __init__(self, db_path=DB_PATH):
        self.conn = sqlite3.connect(db_path)
        self._init_schema()
        self._seed()

    def _init_schema(self):
        cur = self.conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                username TEXT PRIMARY KEY,
                password TEXT NOT NULL
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question TEXT NOT NULL,
                option1 TEXT NOT NULL,
                option2 TEXT NOT NULL,
                option3 TEXT NOT NULL,
                option4 TEXT NOT NULL,
                answer TEXT NOT NULL
            )
            """
        )
        self.conn.commit()

    def _seed(self):
        cur = self.conn.cursor()
        # seed user
        cur.execute("INSERT OR IGNORE INTO users(username, password) VALUES(?,?)", ("student", "1234"))
        # seed a few questions if table empty
        cur.execute("SELECT COUNT(*) FROM questions")
        (count,) = cur.fetchone()
        if count == 0:
            samples = [
                ("What is the capital of India?", "Mumbai", "New Delhi", "Kolkata", "Chennai", "New Delhi"),
                ("Which is the largest planet?", "Earth", "Mars", "Jupiter", "Saturn", "Jupiter"),
                ("Python was created by?", "Guido van Rossum", "James Gosling", "Dennis Ritchie", "Linus Torvalds", "Guido van Rossum"),
                ("Which of these is a Python GUI framework?", "React", "Tkinter", "Laravel", "Django", "Tkinter"),
                ("SQLite stores data in?", "Server process", "In-memory only", "Self-contained file", "Blockchain", "Self-contained file"),
            ]
            cur.executemany(
                "INSERT INTO questions(question, option1, option2, option3, option4, answer) VALUES(?,?,?,?,?,?)",
                samples,
            )
        self.conn.commit()

    def validate_user(self, username, password):
        cur = self.conn.cursor()
        cur.execute("SELECT 1 FROM users WHERE username=? AND password=?", (username, password))
        return cur.fetchone() is not None

    def load_questions(self):
        cur = self.conn.cursor()
        cur.execute("SELECT id, question, option1, option2, option3, option4, answer FROM questions")
        res = []
        for row in cur.fetchall():
            qid, qtext, o1, o2, o3, o4, ans = row
            res.append(Question(id=qid, text=qtext, options=[o1, o2, o3, o4], answer=ans))
        return res

# ---------------------- Screens ----------------------
class LoginScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        root = BoxLayout(orientation="vertical", padding=dp(24), spacing=dp(16))

        title = Label(text="[b]Online Examination System[/b]", markup=True, font_size=dp(24), size_hint_y=None, height=dp(40))
        subtitle = Label(text="Login to continue", font_size=dp(14), size_hint_y=None, height=dp(24))
        root.add_widget(title)
        root.add_widget(subtitle)

        self.username = TextInput(hint_text="Username", multiline=False, size_hint_y=None, height=dp(44))
        self.password = TextInput(hint_text="Password", multiline=False, password=True, size_hint_y=None, height=dp(44))
        root.add_widget(self.username)
        root.add_widget(self.password)

        btns = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(12))
        login_btn = Button(text="Login", on_release=self._on_login)
        clear_btn = Button(text="Clear", on_release=lambda *_: self._clear())
        btns.add_widget(login_btn)
        btns.add_widget(clear_btn)
        root.add_widget(btns)

        self.add_widget(root)

    def _clear(self):
        self.username.text = ""
        self.password.text = ""

    def _on_login(self, *_):
        app = App.get_running_app()
        u, p = self.username.text.strip(), self.password.text.strip()
        if not u or not p:
            app.alert("Please enter username and password.")
            return
        if app.db.validate_user(u, p):
            app.current_user = u
            app.start_exam()
        else:
            app.alert("Invalid credentials. Try username=student, password=1234")

class ExamScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.q_index = 0
        self.questions = []
        self.selected = {}  # qid -> option text
        self.timer_total = 30  # seconds per question
        self.timer_remaining = self.timer_total
        self.timer_event = None

        self.layout = BoxLayout(orientation="vertical", padding=dp(16), spacing=dp(12))
        self.header = BoxLayout(size_hint_y=None, height=dp(36))
        self.lbl_user = Label(text="User: -", halign="left")
        self.lbl_timer = Label(text="Time: 30", halign="right")
        self.header.add_widget(self.lbl_user)
        self.header.add_widget(self.lbl_timer)

        self.q_label = Label(text="", font_size=dp(18), valign="top")

        self.options_layout = GridLayout(cols=1, spacing=dp(8), size_hint_y=None)
        self.options_layout.bind(minimum_height=self.options_layout.setter('height'))

        nav = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        self.prev_btn = Button(text="Previous", on_release=self.prev_question)
        self.next_btn = Button(text="Next", on_release=self.next_question)
        self.submit_btn = Button(text="Submit", on_release=self.submit_exam)
        nav.add_widget(self.prev_btn)
        nav.add_widget(self.next_btn)
        nav.add_widget(self.submit_btn)

        self.layout.add_widget(self.header)
        self.layout.add_widget(self.q_label)
        self.layout.add_widget(self.options_layout)
        self.layout.add_widget(nav)
        self.add_widget(self.layout)

    def on_pre_enter(self, *args):
        app = App.get_running_app()
        self.lbl_user.text = f"User: {app.current_user}"
        self.questions = app.exam_questions[:]
        self.q_index = 0
        self.selected = {}
        self.show_question()
        self._start_timer()

    def _start_timer(self):
        self._stop_timer()
        self.timer_remaining = self.timer_total
        self.lbl_timer.text = f"Time: {self.timer_remaining}"
        self.timer_event = Clock.schedule_interval(self._tick, 1)

    def _stop_timer(self):
        if self.timer_event is not None:
            self.timer_event.cancel()
            self.timer_event = None

    def _tick(self, dt):
        self.timer_remaining -= 1
        self.lbl_timer.text = f"Time: {self.timer_remaining}"
        if self.timer_remaining <= 0:
            # Auto move to next or submit
            if self.q_index < len(self.questions) - 1:
                self.next_question()
            else:
                self.submit_exam()

    def show_question(self):
        self.options_layout.clear_widgets()
        q = self.questions[self.q_index]
        self.q_label.text = f"Q{self.q_index + 1}. {q.text}"

        # Shuffle options each time question is shown (deterministic per question display)
        opts = q.options[:]
        random.shuffle(opts)

        # Render options as radio-like ToggleButtons
        group_name = f"q_{q.id}"
        current = self.selected.get(q.id)
        for opt in opts:
            tb = ToggleButton(text=opt, group=group_name, size_hint_y=None, height=dp(42), allow_no_selection=True)
            if current == opt:
                tb.state = "down"
            tb.bind(on_release=lambda btn, qid=q.id: self._capture(qid, btn))
            self.options_layout.add_widget(tb)

        self.prev_btn.disabled = self.q_index == 0
        self.next_btn.disabled = self.q_index >= len(self.questions) - 1

    def _capture(self, qid, btn):
        if btn.state == "down":
            self.selected[qid] = btn.text
        else:
            # deselected
            if qid in self.selected:
                del self.selected[qid]

    def next_question(self, *_):
        if self.q_index < len(self.questions) - 1:
            self.q_index += 1
            self.show_question()
            self._start_timer()

    def prev_question(self, *_):
        if self.q_index > 0:
            self.q_index -= 1
            self.show_question()
            self._start_timer()

    def submit_exam(self, *_):
        self._stop_timer()
        app = App.get_running_app()
        score = 0
        for q in self.questions:
            if self.selected.get(q.id) == q.answer:
                score += 1
        app.exam_score = score
        app.exam_total = len(self.questions)
        app.sm.current = "result"

class ResultScreen(Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        layout = BoxLayout(orientation="vertical", padding=dp(24), spacing=dp(12))
        self.lbl_title = Label(text="[b]Exam Result[/b]", markup=True, font_size=dp(24), size_hint_y=None, height=dp(40))
        self.lbl_score = Label(text="", font_size=dp(18))
        self.lbl_pct = Label(text="", font_size=dp(16))

        btns = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(12))
        btn_retry = Button(text="Retake", on_release=self._retake)
        btn_logout = Button(text="Logout", on_release=self._logout)
        btns.add_widget(btn_retry)
        btns.add_widget(btn_logout)

        layout.add_widget(self.lbl_title)
        layout.add_widget(self.lbl_score)
        layout.add_widget(self.lbl_pct)
        layout.add_widget(btns)
        self.add_widget(layout)

    def on_pre_enter(self, *args):
        app = App.get_running_app()
        score = getattr(app, 'exam_score', 0)
        total = getattr(app, 'exam_total', 0)
        pct = (score / total * 100) if total else 0
        self.lbl_score.text = f"Score: {score} / {total}"
        self.lbl_pct.text = f"Percentage: {pct:.2f}%"

    def _retake(self, *_):
        app = App.get_running_app()
        app.start_exam()

    def _logout(self, *_):
        app = App.get_running_app()
        app.current_user = None
        app.sm.current = "login"

# ---------------------- App ----------------------
class OnlineExamApp(App):
    def build(self):
        self.title = "Online Examination System — Kivy"
        self.db = ExamDB()
        self.current_user = None
        self.exam_questions = []
        self.exam_score = 0
        self.exam_total = 0

        self.sm = ScreenManager(transition=FadeTransition())
        self.sm.add_widget(LoginScreen(name="login"))
        self.sm.add_widget(ExamScreen(name="exam"))
        self.sm.add_widget(ResultScreen(name="result"))
        return self.sm

    def alert(self, message, title="Info"):
        box = BoxLayout(orientation="vertical", padding=dp(16), spacing=dp(12))
        box.add_widget(Label(text=message))
        btn = Button(text="OK", size_hint_y=None, height=dp(44))
        box.add_widget(btn)
        popup = Popup(title=title, content=box, size_hint=(None, None), size=(dp(360), dp(220)))
        btn.bind(on_release=popup.dismiss)
        popup.open()

    def start_exam(self):
        # Load and randomize questions for this session
        qs = self.db.load_questions()
        random.shuffle(qs)
        self.exam_questions = qs
        self.sm.current = "exam"

if __name__ == "__main__":
    OnlineExamApp().run()
