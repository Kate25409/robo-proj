# Лёгкий write-only драйвер DFPlayer Mini для MicroPython (Raspberry Pi Pico)
# Настроен специально под клон-чип MH2024K-24SS:
# - не ждёт ответов по RX (исключает зависания буфера UART);
# - держит безопасную паузу 80 мс после каждой команды.

from machine import UART, Pin
import time


class DFPlayer:
    def __init__(self, uart_id=1, tx_pin=4, rx_pin=5, volume=18):
        self.uart = UART(
            uart_id,
            baudrate=9600,
            bits=8,
            parity=None,
            stop=1,
            tx=Pin(tx_pin),
            rx=Pin(rx_pin),
        )
        # Даём модулю время проснуться и прочитать microSD после подачи питания
        time.sleep_ms(600)
        self.set_volume(volume)

    def _send(self, cmd, param_hi=0, param_lo=0):
        # Формат пакета DFPlayer:
        # 7E FF 06 CMD FEEDBACK(00) PARAM_H PARAM_L CHECKSUM_H CHECKSUM_L EF
        checksum = -(0xFF + 0x06 + cmd + 0x00 + param_hi + param_lo) & 0xFFFF
        frame = bytearray(
            [
                0x7E,
                0xFF,
                0x06,
                cmd & 0xFF,
                0x00,  # без обратной связи (write-only)
                param_hi & 0xFF,
                param_lo & 0xFF,
                (checksum >> 8) & 0xFF,
                checksum & 0xFF,
                0xEF,
            ]
        )
        self.uart.write(frame)
        # MH2024K-24SS теряет команды, если слать их подряд без паузы
        time.sleep_ms(80)

    def set_volume(self, vol):
        """Громкость от 0 до 30 (для питания от USB лучше держать 12..22)."""
        vol = max(0, min(30, int(vol)))
        self._send(0x06, 0x00, vol)

    def play_folder(self, folder, track):
        """
        Воспроизвести файл из папки с двузначным именем и 3-значным номером.
        Например: play_folder(1, 2) -> /01/002.mp3
        """
        self._send(0x0F, folder, track)

    def stop(self):
        self._send(0x16)
