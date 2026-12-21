# Настольный робот — стартовая прошивка v1 (MicroPython, Raspberry Pi Pico H)
# Включайте этапы по очереди, просто меняя флаги ниже на True.

from machine import I2C, Pin, PWM
import sys
import time
import random

try:
    import uselect as select
except ImportError:
    import select

from lib.ssd1306 import SSD1306_I2C
from faces import draw_face, MOODS, NO_BLINK_MOODS

# ================= НАСТРОЙКИ ЭТАПОВ =================
ENABLE_BUTTONS = False  # Шаг 1b: кнопки на GP14 и GP15
ENABLE_SERVO = False    # Шаг 1c: сервопривод SG90 на GP2
ENABLE_AUDIO = False    # Шаг 1d: DFPlayer Mini на GP4 (через 1 кОм)

AUDIO_VOLUME = 18       # Безопасная громкость от USB (0..30)

# ================= КАРТА ПИНОВ =================
I2C_SDA_PIN = 0         # Pin 1
I2C_SCL_PIN = 1         # Pin 2
SERVO_PIN = 2           # Pin 4
DFPLAYER_TX_PIN = 4     # Pin 6 (-> резистор 1 кОм -> RX DFPlayer)
DFPLAYER_RX_PIN = 5     # Pin 7 (не используется в write-only режиме)
BTN_WAKE_PIN = 14       # Pin 19 (Кнопка 1: разбудить / действие)
BTN_MOOD_PIN = 15       # Pin 20 (Кнопка 2: смена настроения)

# Треки на microSD в папке /01/ (можно добавить свои 005.mp3, 006.mp3 и т.д.)
MOOD_TRACKS = {
    "neutral": 1,
    "sad": 4,
    "cry": 4,
    "surprised": 3,
    "devil": 3,
    "coffee": 1,
    "smile": 2,
    "happy": 2,
    "laugh": 2,
    "sleep": 4,
    "love": 2,
}


class HeadServo:
    """Плавное управление сервоприводом SG90 со снятием нагрузки в покое."""

    def __init__(self, pin_num):
        self.pwm = PWM(Pin(pin_num))
        self.pwm.freq(50)
        self.angle = 90
        self.move_to(90, release=True)

    def _angle_to_duty(self, angle):
        angle = max(15, min(165, angle))
        # ~0.5 ms (1638) .. ~2.4 ms (7864) при 50 Гц (период 20 мс)
        return int(1638 + (angle / 180.0) * (7864 - 1638))

    def move_to(self, target_angle, step_delay_ms=12, release=True):
        target_angle = max(15, min(165, int(target_angle)))
        step = 3 if target_angle >= self.angle else -3
        cur = self.angle
        while (step > 0 and cur < target_angle) or (step < 0 and cur > target_angle):
            cur += step
            self.pwm.duty_u16(self._angle_to_duty(cur))
            time.sleep_ms(step_delay_ms)
        self.angle = target_angle
        self.pwm.duty_u16(self._angle_to_duty(self.angle))
        time.sleep_ms(120)
        if release:
            # Снимаем сигнал, чтобы SG90 не гудел и не тянул ток в покое
            self.pwm.duty_u16(0)

    def nod(self):
        self.move_to(70, release=False)
        self.move_to(110, release=False)
        self.move_to(90, release=True)

    def glance(self, angle):
        self.move_to(angle, release=True)


# ================= ИНИЦИАЛИЗАЦИЯ ЖЕЛЕЗА =================
i2c = I2C(0, sda=Pin(I2C_SDA_PIN), scl=Pin(I2C_SCL_PIN), freq=400_000)
oled = SSD1306_I2C(128, 64, i2c)

btn_wake = Pin(BTN_WAKE_PIN, Pin.IN, Pin.PULL_UP) if ENABLE_BUTTONS else None
btn_mood = Pin(BTN_MOOD_PIN, Pin.IN, Pin.PULL_UP) if ENABLE_BUTTONS else None
servo = HeadServo(SERVO_PIN) if ENABLE_SERVO else None

player = None
if ENABLE_AUDIO:
    from dfplayer import DFPlayer

    player = DFPlayer(
        uart_id=1,
        tx_pin=DFPLAYER_TX_PIN,
        rx_pin=DFPLAYER_RX_PIN,
        volume=AUDIO_VOLUME,
    )

# Неблокирующее чтение команд по USB Serial (для управления с ноутбука)
poll = select.poll()
poll.register(sys.stdin, select.POLLIN)

# ================= СОСТОЯНИЕ РОБОТА =================
mood_index = 0
current_mood = MOODS[mood_index]
last_btn_ms = 0


def next_blink_deadline():
    return time.ticks_add(time.ticks_ms(), random.randint(2500, 5500))


next_blink_ms = next_blink_deadline()


def do_blink():
    if current_mood in NO_BLINK_MOODS:
        return
    draw_face(oled, current_mood, blink_stage=1)
    time.sleep_ms(45)
    draw_face(oled, current_mood, blink_stage=2)
    time.sleep_ms(95)
    draw_face(oled, current_mood, blink_stage=1)
    time.sleep_ms(40)
    draw_face(oled, current_mood, blink_stage=0)


def set_mood(new_mood, with_reaction=True):
    global current_mood, mood_index, next_blink_ms
    if new_mood not in MOODS:
        return
    current_mood = new_mood
    mood_index = MOODS.index(new_mood)
    draw_face(oled, current_mood)
    next_blink_ms = next_blink_deadline()

    if not with_reaction:
        return

    # Сначала звук, потом короткое движение (чтобы не складывать пики тока от USB)
    if player is not None:
        track = MOOD_TRACKS.get(current_mood)
        if track:
            player.play_folder(1, track)

    if servo is not None:
        if current_mood in ("happy", "laugh", "love", "smile"):
            servo.nod()
        elif current_mood in ("devil", "coffee"):
            servo.glance(115)
        elif current_mood in ("surprised", "sad", "cry"):
            servo.glance(75)
        else:
            servo.glance(90)


def handle_serial_command(line):
    cmd = line.strip().lower()
    if not cmd:
        return
    if cmd in MOODS:
        set_mood(cmd)
        print("OK mood:", cmd)
    elif cmd == "blink":
        do_blink()
        print("OK blink")
    elif cmd == "nod" and servo is not None:
        servo.nod()
        print("OK nod")
    elif cmd.startswith("play ") and player is not None:
        try:
            track = int(cmd.split()[1])
            player.play_folder(1, track)
            print("OK play:", track)
        except ValueError:
            print("ERR play <number>")
    else:
        print("Unknown cmd:", cmd, "| Try:", ", ".join(MOODS) + ", blink, nod, play 1")


# ================= СТАРТ =================
draw_face(oled, current_mood)
if player is not None:
    player.play_folder(1, 1)
print("Robot ready! Mood:", current_mood)

while True:
    now = time.ticks_ms()

    # 1. Автоматическое моргание
    if time.ticks_diff(now, next_blink_ms) >= 0:
        do_blink()
        next_blink_ms = next_blink_deadline()

    # 2. Обработка кнопок (с антидребезгом 250 мс)
    if ENABLE_BUTTONS and time.ticks_diff(now, last_btn_ms) > 250:
        if btn_wake.value() == 0:
            last_btn_ms = now
            if current_mood == "sleep":
                set_mood("happy")
            else:
                do_blink()
                if servo is not None:
                    servo.nod()
                if player is not None:
                    player.play_folder(1, 1)
        elif btn_mood.value() == 0:
            last_btn_ms = now
            next_idx = (mood_index + 1) % len(MOODS)
            set_mood(MOODS[next_idx])

    # 3. Неблокирующий приём команд по USB Serial (для управления с ноутбука)
    if poll.poll(0):
        line = sys.stdin.readline()
        if line:
            handle_serial_command(line)

    time.sleep_ms(20)
