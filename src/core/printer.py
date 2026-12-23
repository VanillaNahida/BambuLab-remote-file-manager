"""打印机实时状态：MQTT over TLS (8883)。

主题为 device/{serial}/report，订阅后发 pushall 拿全量状态；
A1 / P1 只推变化字段，需要与上一份状态合并。
"""

from __future__ import annotations

import json
import ssl
import time
import uuid

import paho.mqtt.client as mqtt
from PyQt6.QtCore import QObject, pyqtSignal

from src.utils.logger import get_logger

logger = get_logger('printer.mqtt')

MQTT_PORT = 8883
MQTT_USER = 'bblp'

STATE_TEXT = {
    'IDLE': '空闲',
    'PREPARE': '准备中',
    'RUNNING': '打印中',
    'PAUSE': '已暂停',
    'FINISH': '已完成',
    'FAILED': '失败',
    'SLICING': '切片中',
    'UNKNOWN': '未知',
}

STAGE_TEXT = {
    0: '打印中',
    1: '自动调平',
    2: '加热热床',
    3: '调平中',
    4: '清扫喷嘴',
    5: '换料中',
    6: '加热喷嘴',
    7: '校准中',
    8: '冷却中',
    9: '暂停中',
    10: '检测中',
    13: '挤出校准',
    14: '振动校准',
    17: '激光扫描',
    20: '冷却',
    21: '识别异物',
    22: '暂停',
    23: '首层检测',
    24: '打印中',
    25: '打印中',
    26: '打印中',
    27: '调平',
    28: '打印中',
    29: '打印中',
}


def _merge(target: dict, source: dict) -> dict:
    """把增量上报合并进已有状态（P1/A1 只推变化字段）。"""
    for key, value in source.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _merge(target[key], value)
        else:
            target[key] = value
    return target


class PrinterMonitor(QObject):
    """维护一条 MQTT 连接，把状态整理成界面友好的字典。"""

    retryFailed = pyqtSignal(str)
    stateChanged = pyqtSignal(dict)
    statusChanged = pyqtSignal(str, str)  # status: connecting / online / offline / unavailable

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._client: mqtt.Client | None = None
        self._data: dict = {}
        self._serial = ''
        self._host = ''
        self._last_emit = 0.0
        self._failures = 0
        self._last_state: dict = {}

    # ------------------------------------------------------------------ 生命周期

    def start(self, host: str, serial: str, access_code: str) -> None:
        self.stop()
        self._host = host
        self._serial = serial.strip()
        if not self._serial:
            self.statusChanged.emit('unavailable', '无法获取设备序列号，状态监控不可用')
            return
        if not access_code:
            self.statusChanged.emit('unavailable', '缺少访问码，无法连接 MQTT')
            return

        self.statusChanged.emit('connecting', '正在连接状态通道…')
        client_id = f'bambu-a1-files-{uuid.uuid4().hex[:8]}'
        client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=client_id,
            protocol=mqtt.MQTTv311,
        )
        client.username_pw_set(MQTT_USER, access_code)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        client.tls_set_context(context)
        client.tls_insecure_set(True)
        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message
        client.on_connect_fail = self._on_connect_fail
        client.reconnect_delay_set(min_delay=2, max_delay=30)

        self._failures = 0
        self._client = client
        try:
            client.connect_async(host, MQTT_PORT, keepalive=30)
            client.loop_start()
        except Exception as exc:  # 端口未开放等
            logger.warning('MQTT 连接失败：%s', exc)
            self.statusChanged.emit('unavailable', f'状态通道不可用：{exc}')

    def stop(self) -> None:
        client, self._client = self._client, None
        if client is None:
            return
        try:
            client.loop_stop()
            client.disconnect()
        except Exception:
            pass

    def refresh(self) -> None:
        if self._client is None or not self._serial:
            return
        topic = f'device/{self._serial}/request'
        payload = {'pushing': {'sequence_id': '0', 'command': 'pushall', 'version': 1, 'push_target': 1}}
        try:
            self._client.publish(topic, json.dumps(payload))
        except Exception as exc:
            logger.debug('pushall 失败：%s', exc)

    @property
    def online(self) -> bool:
        return self._client is not None

    # ------------------------------------------------------------------ 回调

    def _on_connect(self, client, userdata, flags, reason_code, properties=None) -> None:
        if client is not self._client:
            return
        if reason_code != 0:
            self._record_failure()
            logger.warning('MQTT 连接被拒绝：%s', reason_code)
            self.statusChanged.emit('offline', '状态通道连接被拒绝（检查局域网模式 / 访问码）')
            return
        self._failures = 0
        logger.info('MQTT 已连接，订阅 device/%s/report', self._serial)
        client.subscribe(f'device/{self._serial}/report', qos=0)
        self.refresh()
        self.statusChanged.emit('online', '状态实时更新中')

    def _on_disconnect(self, client, userdata, flags, reason_code, properties=None) -> None:
        if client is not self._client:
            return
        logger.info('MQTT 断开：%s', reason_code)
        if self._failures == 0:
            self._failures = 1
        self.statusChanged.emit('offline', '状态通道已断开，正在重连…')

    def _on_connect_fail(self, client, userdata) -> None:
        if client is not self._client:
            return
        self._record_failure()
        self.statusChanged.emit('offline', '无法连接状态通道，正在重连…')

    def _record_failure(self) -> None:
        self._failures += 1
        if self._failures == 4:
            self.retryFailed.emit('状态通道重试 3 次仍未连接，将继续在后台重连。')

    def _on_message(self, client, userdata, message) -> None:
        try:
            payload = json.loads(message.payload.decode('utf-8', 'ignore'))
        except (ValueError, UnicodeDecodeError):
            return
        section = payload.get('print')
        if not isinstance(section, dict):
            return
        command = section.get('command')
        if command and command not in ('push_status', 'project_file'):
            return
        _merge(self._data, section)
        self._emit_state(force=self._last_emit == 0)

    # ------------------------------------------------------------------ 状态整理

    def _emit_state(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_emit < 0.25:
            return
        self._last_emit = now
        state = self.build_state(self._data)
        self._last_state = state
        self.stateChanged.emit(state)

    @staticmethod
    def build_state(data: dict) -> dict:
        raw = data or {}

        def number(key, default=0):
            value = raw.get(key, default)
            try:
                return float(value)
            except (TypeError, ValueError):
                return default

        gcode_state = str(raw.get('gcode_state') or 'UNKNOWN').upper()
        stage_id = raw.get('stg_cur')
        stage_text = ''
        try:
            stage_text = STAGE_TEXT.get(int(stage_id), '')
        except (TypeError, ValueError):
            stage_text = ''

        layer = int(number('layer_num'))
        layers = int(number('total_layer_num'))
        job = str(raw.get('subtask_name') or '')
        if not job:
            gcode_file = str(raw.get('gcode_file') or '')
            job = gcode_file.rsplit('/', 1)[-1]

        hms = raw.get('hms') or []
        error_code = int(number('print_error'))

        return {
            'gcode_state': gcode_state,
            'state_text': STATE_TEXT.get(gcode_state, gcode_state),
            'stage_text': stage_text,
            'progress': int(number('mc_percent')),
            'remaining': int(number('mc_remaining_time')),
            'nozzle': number('nozzle_temper'),
            'nozzle_target': number('nozzle_target_temper'),
            'bed': number('bed_temper'),
            'bed_target': number('bed_target_temper'),
            'chamber': number('chamber_temper') if 'chamber_temper' in raw else None,
            'job': job,
            'layer': layer,
            'layers': layers,
            'wifi': str(raw.get('wifi_signal') or ''),
            'error_code': error_code,
            'hms_count': len(hms),
            'ams': raw.get('ams') or {},
            'online': True,
            'updated_at': time.time(),
        }
