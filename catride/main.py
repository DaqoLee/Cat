import sys
import cv2
import pandas as pd
import socket
import struct
import time
import numpy as np

from PyQt5.QtWidgets import (QApplication, QWidget, QLabel, QVBoxLayout,
                             QHBoxLayout, QPushButton, QFileDialog, QLineEdit,
                             QTextEdit, QGroupBox, QFormLayout, QMessageBox)
from PyQt5.QtCore import pyqtSignal, pyqtSlot, Qt, QThread
from PyQt5.QtGui import QPixmap, QImage


# --- 核心工作线程：视频播放 + 数据同步 + UDP发送 ---
class VideoThread(QThread):
    change_pixmap_signal = pyqtSignal(np.ndarray)  # 用于更新画面
    update_log_signal = pyqtSignal(str)  # 用于更新日志
    update_stats_signal = pyqtSignal(str)  # 用于更新数值显示

    def __init__(self, video_path, csv_path, ip, port):
        super().__init__()
        self.video_path = video_path
        self.csv_path = csv_path
        self.ip = ip
        self.port = int(port)
        self._run_flag = True
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def run(self):
        # 1. 加载并处理 CSV 数据
        self.update_log_signal.emit(f"正在加载 CSV: {self.csv_path} ...")
        try:
            df = pd.read_csv(self.csv_path)
            # 清理列名空格
            df.columns = [c.strip() for c in df.columns]

            # 检查必须的列名
            # 注意：不同版本的 Gyroflow 导出列名可能略有不同，这里兼容 org_ 和 stab_ 前缀
            # 根据你提供的数据，列名应为：org_acc_z, org_gyro_z, org_roll, org_pitch
            required_cols = ['timestamp_ms', 'org_acc_z', 'org_gyro_z', 'org_roll', 'org_pitch']

            # 简单的列名检查
            missing = [col for col in required_cols if col not in df.columns]
            if missing:
                self.update_log_signal.emit(f"错误: CSV 缺少列: {missing}")
                return

            # 确保按时间排序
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

        fps = cap.get(cv2.CAP_PROP_FPS)
        if fps <= 0: fps = 30
        delay = int(1000 / fps)

        self.update_log_signal.emit(f"开始播放 (UDP: {self.ip}:{self.port})")
        self.update_log_signal.emit("发送格式: struct.pack('<ffff', AccZ, GyroZ, Roll, Pitch)")

        # 同步指针
        idx = 0
        max_idx = len(df) - 1

        while self._run_flag:
            ret, frame = cap.read()
            if not ret:
                self.update_log_signal.emit("视频播放结束")
                break

            # 当前视频时间 (ms)
            video_ms = cap.get(cv2.CAP_PROP_POS_MSEC)

            # --- 同步查找算法 ---
            # 移动指针直到找到最接近当前视频时间的 CSV 行
            while idx < max_idx:
                curr_t = df.at[idx, 'timestamp_ms']
                next_t = df.at[idx + 1, 'timestamp_ms']

                if video_ms > next_t:
                    idx += 1
                else:
                    # 比较当前点和下一点，谁离 video_ms 更近
                    if abs(video_ms - next_t) < abs(video_ms - curr_t):
                        idx += 1
                    break

            # 获取当前行数据
            row = df.iloc[idx]

            # --- 提取数据 ---
            # 使用 .get(key, 0.0) 防止空值崩溃
            val_acc_z = float(row.get('org_acc_z', 0.0))-9.8
            val_gyro_z = float(row.get('org_gyro_z', 0.0))
            val_roll = float(row.get('org_yaw', 0.0))
            val_pitch = float(row.get('org_pitch', 0.0))

            # --- 二进制打包发送 ---
            # '<ffff' : 小端序, 4个 float (每个4字节), 共16字节
            try:
                binary_data = struct.pack('<ffff', val_acc_z, val_gyro_z, val_roll, val_pitch)
                self.sock.sendto(binary_data, (self.ip, self.port))

                # 更新界面文字
                stats_text = (f"Time : {video_ms:.0f} ms\n"
                              f"AccZ : {val_acc_z:.4f}\n"
                              f"GyroZ: {val_gyro_z:.4f}\n"
                              f"Roll : {val_roll:.2f}\n"
                              f"Pitch: {val_pitch:.2f}")
                self.update_stats_signal.emit(stats_text)

            except Exception as e:
                print(f"UDP Error: {e}")

            # 更新画面
            self.change_pixmap_signal.emit(frame)

            # 控制播放速度
            self.msleep(delay)

        cap.release()
        self.sock.close()

    def stop(self):
        self._run_flag = False
        self.wait()


# --- 主界面逻辑 ---
class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Insta360 UDP Data Streamer")
        self.resize(900, 600)
        self.thread = None
        self.init_ui()

    def init_ui(self):
        main_layout = QVBoxLayout()

        # 1. 设置区域
        settings_group = QGroupBox("播放设置")
        form_layout = QFormLayout()

        # 文件选择
        file_layout_v = QHBoxLayout()
        self.video_edit = QLineEdit()
        btn_video = QPushButton("选择视频")
        btn_video.clicked.connect(lambda: self.select_file(self.video_edit, "Video (*.mp4 *.insv)"))
        file_layout_v.addWidget(self.video_edit)
        file_layout_v.addWidget(btn_video)

        file_layout_c = QHBoxLayout()
        self.csv_edit = QLineEdit()
        btn_csv = QPushButton("选择 CSV")
        btn_csv.clicked.connect(lambda: self.select_file(self.csv_edit, "CSV (*.csv)"))
        file_layout_c.addWidget(self.csv_edit)
        file_layout_c.addWidget(btn_csv)

        # 网络设置
        net_layout = QHBoxLayout()
        self.ip_edit = QLineEdit("192.168.3.9")
        self.port_edit = QLineEdit("9999")
        net_layout.addWidget(QLabel("IP:"))
        net_layout.addWidget(self.ip_edit)
        net_layout.addWidget(QLabel("Port:"))
        net_layout.addWidget(self.port_edit)

        form_layout.addRow("视频文件:", file_layout_v)
        form_layout.addRow("CSV 数据:", file_layout_c)
        form_layout.addRow("UDP 目标:", net_layout)
        settings_group.setLayout(form_layout)

        # 2. 视频预览区域
        self.video_label = QLabel()
        self.video_label.setStyleSheet("background-color: #222; color: #555;")
        self.video_label.setAlignment(Qt.AlignCenter)
        self.video_label.setText("视频预览区域")
        self.video_label.setMinimumSize(640, 360)
        self.video_label.setSizePolicy(self.video_label.sizePolicy().Expanding, self.video_label.sizePolicy().Expanding)

        # 3. 底部区域 (按钮 + 数据 + 日志)
        bottom_layout = QHBoxLayout()

        # 按钮
        btn_layout = QVBoxLayout()
        self.btn_start = QPushButton("开始播放")
        self.btn_start.setFixedHeight(40)
        self.btn_start.clicked.connect(self.start_stream)

        self.btn_stop = QPushButton("停止")
        self.btn_stop.setFixedHeight(40)
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self.stop_stream)

        btn_layout.addWidget(self.btn_start)
        btn_layout.addWidget(self.btn_stop)
        btn_layout.addStretch()

        # 实时数据面板
        self.stats_label = QLabel("等待数据...")
        self.stats_label.setStyleSheet(
            "background-color: #eee; padding: 5px; border: 1px solid #ccc; font-family: monospace; font-weight: bold;")
        self.stats_label.setFixedWidth(180)

        # 日志
        self.log_box = QTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setFixedHeight(120)

        bottom_layout.addLayout(btn_layout)
        bottom_layout.addWidget(self.stats_label)
        bottom_layout.addWidget(self.log_box)

        # 组合主布局
        main_layout.addWidget(settings_group)
        main_layout.addWidget(self.video_label, stretch=1)
        main_layout.addLayout(bottom_layout)
        self.setLayout(main_layout)

    def select_file(self, line_edit, filter_str):
        fname, _ = QFileDialog.getOpenFileName(self, "选择文件", "", filter_str)
        if fname:
            line_edit.setText(fname)

    def start_stream(self):
        video = self.video_edit.text()
        csv = self.csv_edit.text()
        ip = self.ip_edit.text()
        port = self.port_edit.text()

        if not video or not csv:
            QMessageBox.warning(self, "警告", "请选择视频和 CSV 文件")
            return

        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.settings_enable(False)

        self.log_box.append("=== 正在启动 ===")

        self.thread = VideoThread(video, csv, ip, port)
        self.thread.change_pixmap_signal.connect(self.update_image)
        self.thread.update_log_signal.connect(self.append_log)
        self.thread.update_stats_signal.connect(self.update_stats)
        self.thread.finished.connect(self.on_finished)
        self.thread.start()

    def stop_stream(self):
        if self.thread:
            self.append_log("正在停止...")
            self.thread.stop()

    def on_finished(self):
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.settings_enable(True)
        self.append_log("=== 已停止 ===")

    def settings_enable(self, enable):
        self.video_edit.setEnabled(enable)
        self.csv_edit.setEnabled(enable)
        self.ip_edit.setEnabled(enable)
        self.port_edit.setEnabled(enable)

    @pyqtSlot(np.ndarray)
    def update_image(self, cv_img):
        # OpenCV BGR -> Qt RGB
        rgb_img = cv2.cvtColor(cv_img, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb_img.shape
        bytes_per_line = ch * w
        qt_img = QImage(rgb_img.data, w, h, bytes_per_line, QImage.Format_RGB888)
        # 缩放以适应 Label 大小
        scaled_pixmap = QPixmap.fromImage(qt_img).scaled(
            self.video_label.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.video_label.setPixmap(scaled_pixmap)

    @pyqtSlot(str)
    def append_log(self, text):
        self.log_box.append(text)
        # 自动滚动到底部
        sb = self.log_box.verticalScrollBar()
        sb.setValue(sb.maximum())

    @pyqtSlot(str)
    def update_stats(self, text):
        self.stats_label.setText(text)

    def closeEvent(self, event):
        self.stop_stream()
        event.accept()


if __name__ == "__main__":
    # 高分屏适配
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec_())