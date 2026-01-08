import sys
import cv2
import pandas as pd
import socket
import struct
import time
import numpy as np
import pygame
import subprocess
import os

from PyQt5.QtWidgets import (QApplication, QWidget, QLabel, QVBoxLayout,
                             QHBoxLayout, QPushButton, QFileDialog, QLineEdit,
                             QTextEdit, QGroupBox, QFormLayout, QMessageBox,
                             QFrame, QSizePolicy, QCheckBox)
from PyQt5.QtCore import pyqtSignal, pyqtSlot, Qt, QThread, QTimer
from PyQt5.QtGui import QPixmap, QImage, QKeyEvent


# --- 音频播放器类 ---
class AudioPlayer:
    def __init__(self):
        pygame.mixer.init()
        self.sound = None
        self.is_playing = False
        self.audio_start_time = 0
        self.audio_path = None
        self.paused_at = 0
        self.is_paused = False

    def load_audio(self, video_path):
        """从视频文件中提取音频"""
        try:
            # 使用OpenCV获取视频时长
            cap = cv2.VideoCapture(video_path)
            fps = cap.get(cv2.CAP_PROP_FPS)
            frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
            duration = frame_count / fps if fps > 0 else 0
            cap.release()

            # 方法1: 使用moviepy (优先)
            moviepy_available = False
            try:
                from moviepy.editor import VideoFileClip
                moviepy_available = True
            except ImportError:
                pass

            if moviepy_available:
                try:
                    clip = VideoFileClip(video_path)
                    audio = clip.audio
                    if audio is not None:
                        self.audio_path = "temp_audio.wav"
                        # logger=None 禁止输出进度条，加快速度
                        audio.write_audiofile(self.audio_path, verbose=False, logger=None)
                        self.sound = pygame.mixer.Sound(self.audio_path)
                        clip.close()
                        return True, duration
                except Exception as e:
                    print(f"MoviePy提取失败，尝试FFmpeg: {e}")

            # 方法2: 使用ffmpeg命令行
            try:
                self.audio_path = "temp_audio.wav"
                ffmpeg_cmd = ["ffmpeg", "-i", video_path, "-vn", "-acodec", "pcm_s16le",
                              "-ar", "44100", "-ac", "2", self.audio_path, "-y"]

                # creationflags 用于隐藏控制台窗口 (Windows only)
                creation_flags = 0
                if sys.platform == "win32":
                    creation_flags = subprocess.CREATE_NO_WINDOW

                result = subprocess.run(ffmpeg_cmd, capture_output=True, text=True, creationflags=creation_flags)

                if result.returncode == 0 and os.path.exists(self.audio_path):
                    if os.path.getsize(self.audio_path) > 0:
                        self.sound = pygame.mixer.Sound(self.audio_path)
                        return True, duration
                    else:
                        return False, "提取的音频文件为空"
                else:
                    return False, "ffmpeg提取音频失败或未安装ffmpeg"

            except Exception as e:
                return False, f"音频提取失败: {str(e)}"

        except Exception as e:
            return False, f"读取视频失败: {str(e)}"

    def start(self):
        """开始播放音频"""
        if self.sound:
            try:
                self.sound.play()
                self.is_playing = True
                self.is_paused = False
                self.audio_start_time = time.time()
                return True
            except Exception as e:
                print(f"音频播放失败: {e}")
                return False
        return False

    def stop(self):
        """停止播放音频"""
        if self.sound:
            try:
                pygame.mixer.stop()
                self.is_playing = False
                return True
            except Exception as e:
                print(f"停止音频失败: {e}")
                return False
        return False

    def pause(self):
        """暂停播放音频"""
        if self.sound and self.is_playing and not self.is_paused:
            try:
                pygame.mixer.pause()
                self.paused_at = time.time() - self.audio_start_time
                self.is_paused = True
                return True
            except Exception as e:
                print(f"暂停音频失败: {e}")
                return False
        return False

    def unpause(self):
        """继续播放音频"""
        if self.sound and self.is_paused:
            try:
                pygame.mixer.unpause()
                # 重新校准开始时间，就像从未暂停过一样
                self.audio_start_time = time.time() - self.paused_at
                self.is_paused = False
                return True
            except Exception as e:
                print(f"继续音频失败: {e}")
                return False
        return False

    def get_current_time(self):
        """获取当前播放进度（秒），处理暂停逻辑"""
        if not self.is_playing:
            return 0
        if self.is_paused:
            return self.paused_at
        return time.time() - self.audio_start_time

    def set_volume(self, volume):
        if self.sound:
            self.sound.set_volume(max(0.0, min(1.0, volume)))

    def cleanup(self):
        try:
            if self.sound:
                self.stop()
                self.sound = None  # 释放对象
            # 稍微等待一下确保文件被释放
            time.sleep(0.1)
            if self.audio_path and os.path.exists(self.audio_path):
                try:
                    os.remove(self.audio_path)
                except PermissionError:
                    pass  # 如果被占用就不删了
                self.audio_path = None
        except Exception as e:
            print(f"清理临时文件失败: {e}")


# --- 核心工作线程：视频播放 + 数据同步 + UDP发送 ---
class VideoThread(QThread):
    change_pixmap_signal = pyqtSignal(np.ndarray)
    update_log_signal = pyqtSignal(str)
    update_stats_signal = pyqtSignal(str)
    audio_status_signal = pyqtSignal(str, bool)

    def __init__(self, video_path, csv_path, ip, port, enable_audio=True):
        super().__init__()
        self.video_path = video_path
        self.csv_path = csv_path
        self.ip = ip
        self.port = int(port)
        self.enable_audio = enable_audio
        self._run_flag = True
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

        self.audio_player = AudioPlayer() if enable_audio else None
        self.video_fps = 30
        self.video_duration = 0
        self.is_paused = False

    def run(self):
        # 1. 加载 CSV
        self.update_log_signal.emit(f"正在加载 CSV: {self.csv_path} ...")
        try:
            df = pd.read_csv(self.csv_path)
            df.columns = [c.strip() for c in df.columns]

            # 列名兼容性处理
            required_cols = ['timestamp_ms', 'org_acc_z', 'org_gyro_z', 'org_roll', 'org_pitch']
            missing = [col for col in required_cols if col not in df.columns]

            # 简单的列名映射尝试
            if missing:
                for col in df.columns:
                    if 'acc_z' in col: df['org_acc_z'] = df[col]
                    if 'gyro_z' in col: df['org_gyro_z'] = df[col]
                    if 'roll' in col: df['org_roll'] = df[col]
                    if 'pitch' in col: df['org_pitch'] = df[col]
                    if 'yaw' in col and 'org_roll' not in df.columns: df['org_roll'] = df[col]  # 这里原本可能是笔误，roll用yaw代替?

            # 再次检查
            missing = [col for col in required_cols if col not in df.columns]
            if missing:
                self.update_log_signal.emit(f"警告: CSV 缺少列: {missing}，将使用0值填充")
                for m in missing:
                    df[m] = 0.0

            df = df.sort_values('timestamp_ms').reset_index(drop=True)
            self.update_log_signal.emit(f"CSV 加载成功: {len(df)} 行数据")

        except Exception as e:
            self.update_log_signal.emit(f"读取 CSV 失败: {e}")
            return

        # 2. 打开视频
        cap = cv2.VideoCapture(self.video_path)
        if not cap.isOpened():
            self.update_log_signal.emit("无法打开视频文件")
            return

        self.video_fps = cap.get(cv2.CAP_PROP_FPS)
        if self.video_fps <= 0: self.video_fps = 30

        # 每一帧的理论间隔 (秒)
        frame_interval = 1.0 / self.video_fps

        frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        self.video_duration = frame_count / self.video_fps
        self.update_log_signal.emit(f"视频: {self.video_fps:.1f} FPS, {self.video_duration:.1f}s")

        # 3. 加载音频
        has_audio = False
        if self.enable_audio and self.audio_player:
            self.update_log_signal.emit("正在提取音频(可能需要几秒)...")
            success, result = self.audio_player.load_audio(self.video_path)
            if success:
                self.update_log_signal.emit("音频就绪")
                self.audio_status_signal.emit("音频正常", False)
                has_audio = True
            else:
                self.update_log_signal.emit(f"音频加载失败: {result}")
                self.audio_status_signal.emit(f"无音频: {result}", True)

        self.update_log_signal.emit(f"开始播放 (UDP -> {self.ip}:{self.port})")

        # --- 播放循环初始化 ---

        # 数据指针
        csv_idx = 0
        max_csv_idx = len(df) - 1

        # 启动音频
        start_wall_time = time.time()
        if has_audio:
            self.audio_player.start()
            # 使用音频作为主时钟
            # audio_player.get_current_time() 返回当前应该播放到的秒数

        # 视频当前帧号
        frame_idx = 0

        while self._run_flag:
            # 暂停逻辑
            if self.is_paused:
                time.sleep(0.1)
                # 暂停期间不断重置开始时间，防止恢复时跳变
                start_wall_time = time.time() - (frame_idx * frame_interval)
                continue

            # 1. 获取主时钟时间 (Master Clock)
            if has_audio:
                # 以音频播放进度为准
                current_time = self.audio_player.get_current_time()
            else:
                # 以系统时间为准
                current_time = time.time() - start_wall_time

            # 2. 计算当前应该显示的帧号
            target_frame_idx = int(current_time * self.video_fps)

            # 3. 同步控制
            if target_frame_idx > frame_idx:
                # 视频落后了 (Video Lagging) -> 需要追赶
                frames_to_skip = target_frame_idx - frame_idx

                # 如果落后太多（比如超过5帧），就只读不解（grab）来快速快进
                if frames_to_skip > 5:
                    # print(f"跳帧追赶: {frames_to_skip}")
                    for _ in range(frames_to_skip):
                        if not cap.grab():  # 快速读取，不解码图像
                            self._run_flag = False
                            break
                        frame_idx += 1
                    # 跳完后，读取当前这一帧用于显示
                    ret, frame = cap.read()
                    frame_idx += 1
                else:
                    # 落后不多，正常读一帧
                    ret, frame = cap.read()
                    frame_idx += 1

            elif target_frame_idx < frame_idx:
                # 视频太快了 (Video Leading) -> 等待
                # 计算需要睡多久
                wait_time = (frame_idx * frame_interval) - current_time
                if wait_time > 0.002:  # 如果偏差大于2ms才睡，避免频繁sleep(0)
                    time.sleep(wait_time)
                continue  # 跳过本次循环，不读新帧，直到时间匹配

            else:
                # 正好是这一帧
                ret, frame = cap.read()
                frame_idx += 1

            if not ret or not self._run_flag:
                self.update_log_signal.emit("视频播放结束")
                break

            # 4. 同步 CSV 数据 (根据当前视频时间查找)
            video_ms = (frame_idx / self.video_fps) * 1000.0

            # 优化查找：不需要每次从头查，从上次位置继续
            while csv_idx < max_csv_idx:
                curr_t = df.at[csv_idx, 'timestamp_ms']
                next_t = df.at[csv_idx + 1, 'timestamp_ms']

                # 如果当前视频时间超过了下一行的时间，说明要往后找
                if video_ms > next_t:
                    csv_idx += 1
                else:
                    # 找到了最近的一行（简单起见，取最近的前一行，或者做插值）
                    # 这里保持你的逻辑
                    if abs(video_ms - next_t) < abs(video_ms - curr_t):
                        csv_idx += 1
                    break

            # 提取并发送数据
            try:
                row = df.iloc[csv_idx]
                val_acc_z = float(row.get('org_acc_z', 0.0)) - 9.8
                val_gyro_z = float(row.get('org_gyro_z', 0.0))
                val_roll = float(row.get('org_roll', 0.0))
                val_pitch = float(row.get('org_pitch', 0.0))

                binary_data = struct.pack('<ffff', val_acc_z, val_gyro_z, val_roll, val_pitch)
                self.sock.sendto(binary_data, (self.ip, self.port))

                # 构建状态文本
                stats_text = (f"进度: {current_time:.1f}s / {self.video_duration:.1f}s\n"
                              f"AccZ: {val_acc_z:.4f}\n"
                              f"GyroZ: {val_gyro_z:.4f}\n"
                              f"Roll: {val_roll:.2f}\n"
                              f"Pitch: {val_pitch:.2f}")

                if has_audio:
                    stats_text += f"\n音频: 正在播放"

                self.update_stats_signal.emit(stats_text)

            except Exception as e:
                pass

            # 5. 更新画面
            self.change_pixmap_signal.emit(frame)

            # 6. 稍微让出CPU，避免死循环占用100%
            # 注意：这里不再是主要的控速手段，控速靠上面的 time.sleep
            time.sleep(0.001)

        cap.release()
        self.sock.close()

        if self.enable_audio and self.audio_player:
            self.audio_player.stop()
            self.audio_player.cleanup()

    def pause_toggle(self):
        self.is_paused = not self.is_paused
        if self.enable_audio and self.audio_player:
            if self.is_paused:
                self.audio_player.pause()
            else:
                self.audio_player.unpause()

    def stop(self):
        self._run_flag = False
        self.wait()


# --- 全屏窗口 ---
class FullScreenWindow(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent_window = parent
        self.setWindowTitle("全屏播放")
        self.setStyleSheet("background-color: black;")
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)

        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        self.video_label = QLabel()
        self.video_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.video_label)
        self.setLayout(layout)

        # 控制条
        self.control_frame = QFrame(self)
        self.control_frame.setStyleSheet("background-color: rgba(0, 0, 0, 150); border-radius: 5px;")
        cl = QHBoxLayout()
        self.stats_label = QLabel()
        self.stats_label.setStyleSheet("color: #0f0; font-weight: bold; font-family: monospace;")
        cl.addWidget(self.stats_label)
        cl.addStretch()
        btn = QPushButton("退出(ESC)")
        btn.setStyleSheet("color: white; border: 1px solid white; padding: 5px;")
        btn.clicked.connect(self.exit_fullscreen)
        cl.addWidget(btn)
        self.control_frame.setLayout(cl)

        self.mouse_timer = QTimer(self)
        self.mouse_timer.timeout.connect(self.check_mouse)
        self.mouse_timer.start(200)
        self.last_pos = None

    def check_mouse(self):
        pos = self.mapFromGlobal(self.cursor().pos())
        if self.last_pos and (pos - self.last_pos).manhattanLength() > 5:
            self.control_frame.show()
            QTimer.singleShot(2000, self.control_frame.hide)
        self.last_pos = pos

    def update_image(self, pixmap):
        self.video_label.setPixmap(pixmap.scaled(
            self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def update_stats(self, text):
        self.stats_label.setText(text.replace('\n', '  '))

    def resizeEvent(self, event):
        self.control_frame.setGeometry(20, self.height() - 60, self.width() - 40, 50)
        super().resizeEvent(event)

    def keyPressEvent(self, event):
        self.parent_window.keyPressEvent(event)

    def exit_fullscreen(self):
        self.parent_window.exit_fullscreen()


# --- 主界面逻辑 ---
class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("UDP Sync Player (Fixed Sync)")
        self.resize(1000, 750)
        self.thread = None
        self.fullscreen_window = None
        self.is_fullscreen = False
        self.volume = 0.7
        self.is_muted = False
        self.init_ui()

    def init_ui(self):
        main_layout = QVBoxLayout()

        # 顶部设置
        settings = QGroupBox("设置")
        form = QFormLayout()

        # 文件
        l1 = QHBoxLayout()
        self.video_edit = QLineEdit()
        b1 = QPushButton("选视频")
        b1.clicked.connect(lambda: self.sel_file(self.video_edit, "Video (*.mp4 *.insv *.avi)"))
        l1.addWidget(self.video_edit)
        l1.addWidget(b1)

        l2 = QHBoxLayout()
        self.csv_edit = QLineEdit()
        b2 = QPushButton("选CSV")
        b2.clicked.connect(lambda: self.sel_file(self.csv_edit, "CSV (*.csv)"))
        l2.addWidget(self.csv_edit)
        l2.addWidget(b2)

        # 网络
        l3 = QHBoxLayout()
        self.ip_edit = QLineEdit("192.168.3.9")
        self.port_edit = QLineEdit("9999")
        l3.addWidget(QLabel("IP:"))
        l3.addWidget(self.ip_edit)
        l3.addWidget(QLabel("Port:"))
        l3.addWidget(self.port_edit)

        # 音频
        l4 = QHBoxLayout()
        self.chk_audio = QCheckBox("开启音频")
        self.chk_audio.setChecked(True)
        self.lbl_audio = QLabel("未加载")
        self.btn_mute = QPushButton("静音(M)")
        self.btn_pause = QPushButton("暂停(Space)")

        self.btn_mute.clicked.connect(self.toggle_mute)
        self.btn_pause.clicked.connect(self.toggle_pause)

        l4.addWidget(self.chk_audio)
        l4.addWidget(self.lbl_audio)
        l4.addWidget(self.btn_mute)
        l4.addWidget(self.btn_pause)

        form.addRow("视频:", l1)
        form.addRow("CSV:", l2)
        form.addRow("UDP:", l3)
        form.addRow("音频:", l4)
        settings.setLayout(form)

        # 视频显示
        self.video_label = QLabel("预览区域")
        self.video_label.setAlignment(Qt.AlignCenter)
        self.video_label.setStyleSheet("background: black; color: white; font-size: 20px;")
        self.video_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.video_label.mouseDoubleClickEvent = lambda e: self.toggle_fullscreen()

        # 底部控制
        bot = QHBoxLayout()
        self.btn_start = QPushButton("开始播放")
        self.btn_start.setStyleSheet("background: #4CAF50; color: white; font-weight: bold; padding: 10px;")
        self.btn_start.clicked.connect(self.start)

        self.btn_stop = QPushButton("停止")
        self.btn_stop.setStyleSheet("background: #f44336; color: white; padding: 10px;")
        self.btn_stop.clicked.connect(self.stop)
        self.btn_stop.setEnabled(False)

        self.stats = QLabel("数据...")
        self.stats.setFixedWidth(200)
        self.stats.setStyleSheet("font-family: monospace; background: #eee; padding: 5px;")

        self.log = QTextEdit()
        self.log.setFixedHeight(100)
        self.log.setReadOnly(True)

        v_btns = QVBoxLayout()
        v_btns.addWidget(self.btn_start)
        v_btns.addWidget(self.btn_stop)

        bot.addLayout(v_btns)
        bot.addWidget(self.stats)
        bot.addWidget(self.log)

        main_layout.addWidget(settings)
        main_layout.addWidget(self.video_label, stretch=1)
        main_layout.addLayout(bot)
        self.setLayout(main_layout)

    def sel_file(self, edit, flt):
        f, _ = QFileDialog.getOpenFileName(self, "选择文件", "", flt)
        if f: edit.setText(f)

    def start(self):
        v = self.video_edit.text()
        c = self.csv_edit.text()
        if not v or not c:
            return QMessageBox.warning(self, "错误", "请选择文件")

        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.log.append("正在启动...")

        self.thread = VideoThread(v, c, self.ip_edit.text(), self.port_edit.text(), self.chk_audio.isChecked())
        self.thread.change_pixmap_signal.connect(self.update_img)
        self.thread.update_log_signal.connect(self.log.append)
        self.thread.update_stats_signal.connect(self.update_stats)
        self.thread.audio_status_signal.connect(self.update_audio_status)
        self.thread.finished.connect(self.on_finish)
        self.thread.start()

    def stop(self):
        if self.thread:
            self.thread.stop()

    def on_finish(self):
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.log.append("播放结束")
        if self.is_fullscreen: self.exit_fullscreen()

    def update_img(self, cv_img):
        rgb = cv2.cvtColor(cv_img, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape
        qt_img = QImage(rgb.data, w, h, ch * w, QImage.Format_RGB888)
        pix = QPixmap.fromImage(qt_img)

        # 预览窗口
        self.video_label.setPixmap(pix.scaled(self.video_label.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

        # 全屏窗口
        if self.is_fullscreen and self.fullscreen_window:
            self.fullscreen_window.update_image(pix)

    def update_stats(self, t):
        self.stats.setText(t)
        if self.is_fullscreen and self.fullscreen_window:
            self.fullscreen_window.update_stats(t)

    def update_audio_status(self, t, err):
        self.lbl_audio.setText(t)
        self.lbl_audio.setStyleSheet("color: red" if err else "color: green")

    def toggle_pause(self):
        if self.thread:
            self.thread.pause_toggle()

    def toggle_mute(self):
        if self.thread and self.thread.audio_player:
            self.is_muted = not self.is_muted
            self.thread.audio_player.set_volume(0 if self.is_muted else self.volume)
            self.btn_mute.setText("取消静音" if self.is_muted else "静音(M)")

    def toggle_fullscreen(self):
        if self.is_fullscreen:
            self.exit_fullscreen()
        else:
            self.enter_fullscreen()

    def enter_fullscreen(self):
        if not self.thread or not self.thread.isRunning(): return
        self.fullscreen_window = FullScreenWindow(self)
        self.fullscreen_window.showFullScreen()
        self.is_fullscreen = True

    def exit_fullscreen(self):
        if self.fullscreen_window:
            self.fullscreen_window.close()
            self.fullscreen_window = None
        self.is_fullscreen = False

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.exit_fullscreen()
        elif event.key() == Qt.Key_F:
            self.toggle_fullscreen()
        elif event.key() == Qt.Key_Space:
            self.toggle_pause()
        elif event.key() == Qt.Key_M:
            self.toggle_mute()

    def closeEvent(self, e):
        self.stop()
        pygame.quit()
        e.accept()


if __name__ == "__main__":
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    app = QApplication(sys.argv)
    w = MainWindow()
    w.show()
    sys.exit(app.exec_())