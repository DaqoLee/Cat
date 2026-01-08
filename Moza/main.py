"""
MOZA R3 方向盘数据读取与UDP发送程序 (精简版)
自动选择第一个游戏控制器，仅显示关键数据
"""

import pygame
import time
import json
import socket
import struct
import sys

class MozaR3SimpleReader:
    def __init__(self, udp_ip="192.168.28.82", udp_port=1122):
        """初始化程序"""
        pygame.init()
        pygame.joystick.init()

        self.joystick = None
        self.running = True

        # UDP配置
        self.udp_ip = udp_ip
        self.udp_port = udp_port
        self.udp_socket = None
        self.enable_udp = True

        # 轴映射 (常见默认值，适用于大多数MOZA设备)
        self.axis_mapping = {
            'steering': 0,    # 方向盘轴
            'throttle': 2,    # 油门轴
            'brake': 5,       # 刹车轴
        }

        # 数据统计
        self.packet_count = 0
        self.start_time = time.time()

        print("=" * 60)
        print("MOZA R3 数据读取与UDP发送程序 (精简版)")
        print("=" * 60)

    def connect_device(self):
        """自动连接第一个检测到的游戏控制器"""
        # 给设备枚举一点时间
        time.sleep(0.5)

        joystick_count = pygame.joystick.get_count()
        print(f"检测到 {joystick_count} 个游戏控制器")

        if joystick_count == 0:
            print("错误: 未找到任何游戏控制器!")
            print("请检查:")
            print("  1. MOZA R3是否已连接并处于PC模式")
            print("  2. 是否安装了MOZA Pit House驱动")
            print("  3. 是否关闭了占用设备的其他程序")
            return False

        # 自动选择第一个设备
        self.joystick = pygame.joystick.Joystick(0)
        self.joystick.init()

        print(f"已连接: {self.joystick.get_name()}")
        print(f"轴数量: {self.joystick.get_numaxes()}")
        print(f"按钮数量: {self.joystick.get_numbuttons()}")

        return True

    def setup_udp(self):
        """设置UDP连接"""
        if not self.enable_udp:
            return True

        try:
            self.udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.udp_socket.settimeout(0.1)
            print(f"UDP目标: {self.udp_ip}:{self.udp_port}")
            return True
        except Exception as e:
            print(f"UDP设置失败: {e}")
            self.enable_udp = False
            return False

    def send_udp_data(self, data):
        """通过UDP发送数据（保留3位小数，添加换行）"""
        if not self.enable_udp or not self.udp_socket:
            return False

        try:
            # 创建数据包，数值保留3位有效数字
            packet = {
                # 'timestamp': round(data['timestamp'], 3),
                'steering': round(data['steering']['angle'], 3),
                # 'steering_raw': round(data['steering']['raw'], 3),
                'throttle': round(data['throttle']['percent'], 3),
                # 'throttle_raw': round(data['throttle']['raw'], 3),
                'brake': round(data['brake']['percent'], 3),
                # 'brake_raw': round(data['brake']['raw'], 3),
                # 'buttons': data['buttons'],
                # 'sequence': self.packet_count
            }

            # 转换为JSON字符串并添加换行符
            json_data = json.dumps(packet) + '\n'
            self.udp_socket.sendto(json_data.encode('utf-8'),
                                   (self.udp_ip, self.udp_port))
            self.packet_count += 1
            return True

        except Exception as e:
            # 静默处理UDP错误，避免影响数据读取
            return False

    def get_device_data(self):
        """从设备读取数据"""
        pygame.event.pump()  # 重要: 更新设备状态

        # 读取轴数据
        axes = []
        for i in range(self.joystick.get_numaxes()):
            axes.append(self.joystick.get_axis(i))

        # 读取按钮状态
        buttons = []
        for i in range(min(16, self.joystick.get_numbuttons())):
            buttons.append(self.joystick.get_button(i))

        return axes, sum(buttons)  # 返回轴数据和按下的按钮数量

    def process_data(self, axes, buttons_pressed):
        """处理原始数据"""
        # 确保有足够的轴数据
        if len(axes) < 3:
            # 如果轴数量不足，使用默认值
            while len(axes) < 3:
                axes.append(0.0)

        steering_raw = axes[self.axis_mapping['steering']]
        throttle_raw = axes[self.axis_mapping['throttle']]
        brake_raw = axes[self.axis_mapping['brake']]

        # 方向盘角度 (±900度)
        steering_angle = steering_raw * 900

        # 踏板百分比 (0-100%)
        # 注意: 有些设备踏板输出范围是-1到1，有些是0到1
        throttle_percent = max(0, min(100, (throttle_raw + 1) * 50))
        brake_percent = max(0, min(100, (brake_raw + 1) * 50))

        # 创建进度条可视化
        steering_bar = self.create_steering_bar(steering_raw)
        throttle_bar = self.create_progress_bar(throttle_percent)
        brake_bar = self.create_progress_bar(brake_percent)

        return {
            'steering': {
                'raw': steering_raw,
                'angle': steering_angle,
                'bar': steering_bar
            },
            'throttle': {
                'raw': throttle_raw,
                'percent': throttle_percent,
                'bar': throttle_bar
            },
            'brake': {
                'raw': brake_raw,
                'percent': brake_percent,
                'bar': brake_bar
            },
            'buttons': buttons_pressed,
            'timestamp': time.time() - self.start_time
        }

    def create_steering_bar(self, value, width=40):
        """创建方向盘位置可视化条"""
        position = int((value + 1) * width / 2)
        position = max(0, min(width, position))
        return "[" + " " * position + "●" + " " * (width - position - 1) + "]"

    def create_progress_bar(self, percent, width=30):
        """创建踏板进度条"""
        filled = int(width * percent / 100)
        return "[" + "█" * filled + " " * (width - filled) + "]"

    def display_data(self, data):
        """显示数据到控制台"""
        # 清屏 (跨平台)
        print("\033[H\033[J", end="")

        print("=" * 60)
        print("MOZA R3 实时数据")
        print("=" * 60)
        print(f"运行时间: {data['timestamp']:7.2f}秒 | ", end="")
        print(f"数据包: {self.packet_count} | ", end="")
        print(f"UDP: {'✓' if self.enable_udp else '✗'}")

        print("\n【方向盘】")
        print(f"  角度: {data['steering']['angle']:7.1f}°")
        print(f"  原始值: {data['steering']['raw']:7.3f}")
        print(f"  位置: {data['steering']['bar']}")
        print("          ← 左" + " " * 16 + "中" + " " * 16 + "右 →")

        print("\n【油门】")
        print(f"  开度: {data['throttle']['percent']:6.1f}%")
        print(f"  原始值: {data['throttle']['raw']:7.3f}")
        print(f"  状态: {data['throttle']['bar']}")

        print("\n【刹车】")
        print(f"  开度: {data['brake']['percent']:6.1f}%")
        print(f"  原始值: {data['brake']['raw']:7.3f}")
        print(f"  状态: {data['brake']['bar']}")

        print(f"\n按下的按钮: {data['buttons']}")
        print("=" * 60)
        print("提示: 按 Ctrl+C 退出程序")

    def auto_detect_axes(self):
        """尝试自动检测轴映射"""
        print("\n正在检测轴映射...")

        axes_count = self.joystick.get_numaxes()
        print(f"设备有 {axes_count} 个轴")

        if axes_count >= 3:
            # 显示所有轴当前值
            pygame.event.pump()
            for i in range(min(axes_count, 6)):
                value = self.joystick.get_axis(i)
                print(f"  轴{i}: {value:7.3f}")

            # 常见MOZA设备使用前3个轴
            print(f"\n使用默认映射:")
            print(f"  方向盘 -> 轴{self.axis_mapping['steering']}")
            print(f"  油门   -> 轴{self.axis_mapping['throttle']}")
            print(f"  刹车   -> 轴{self.axis_mapping['brake']}")
            print("如果映射不正确，请手动修改代码中的axis_mapping字典")
        else:
            print("警告: 设备轴数量不足，可能无法正确读取所有数据")

        print("-" * 60)

    def run(self):
        """主运行循环"""
        # 检查pygame是否可用
        try:
            pygame.joystick.get_count()
        except:
            print("Pygame初始化失败，请确保已安装pygame")
            print("安装命令: python -m pip install pygame")
            return

        # 连接设备
        if not self.connect_device():
            return

        # 尝试自动检测轴
        self.auto_detect_axes()

        # 设置UDP
        self.setup_udp()

        print("\n开始读取数据...")
        print("按 Ctrl+C 退出程序\n")

        # 显示初始信息
        print(f"UDP目标地址: {self.udp_ip}:{self.udp_port}")
        print("等待2秒后开始...")
        time.sleep(2)

        # 主循环
        try:
            last_display_time = time.time()
            display_interval = 0.05  # 20 FPS显示

            while self.running:
                current_time = time.time()

                # 处理Pygame事件 (保持响应)
                for event in pygame.event.get():
                    if event.type == pygame.QUIT:
                        self.running = False

                # 读取和处理数据
                axes, buttons = self.get_device_data()
                processed_data = self.process_data(axes, buttons)

                # 发送UDP数据
                self.send_udp_data(processed_data)

                # 显示数据
                if current_time - last_display_time >= display_interval:
                    self.display_data(processed_data)
                    last_display_time = current_time

                # 降低CPU使用率
                time.sleep(0.001)

        except KeyboardInterrupt:
            print("\n\n程序被用户中断")
        except Exception as e:
            print(f"\n程序运行出错: {e}")
        finally:
            self.cleanup()

    def cleanup(self):
        """清理资源"""
        if self.udp_socket:
            self.udp_socket.close()

        pygame.quit()

        print("\n" + "=" * 60)
        print("程序运行统计:")
        print(f"  总运行时间: {time.time() - self.start_time:.2f}秒")
        print(f"  发送数据包: {self.packet_count}")
        print(f"  平均频率: {self.packet_count/max(1, time.time()-self.start_time):.1f}Hz")
        print("=" * 60)
        print("程序已退出")


def main():
    """主函数"""
    # UDP配置 - 在这里修改目标地址
    UDP_IP = "192.168.28.14"    # 目标IP地址
    UDP_PORT = 1122         # 目标端口号

    # 创建并运行读取器
    reader = MozaR3SimpleReader(udp_ip=UDP_IP, udp_port=UDP_PORT)
    reader.run()


if __name__ == "__main__":
    main()


