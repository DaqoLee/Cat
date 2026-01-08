
#if 0
//#pragma once
#include <Arduino.h>
#include <Wire.h>
#include <WiFi.h>
#include "Servo16.h"
#include <WIFIUdp.h> //引用以使用异步UDP
#include "SparkFun_BNO080_Arduino_Library.h" // Click here to get the library: http://librarymanager/All#SparkFun_BNO080
#include <AsyncUDP.h> //引用以使用异步UDP
#include "esp_rom_sys.h"
#include <soc/rtc_cntl_struct.h>
#include "esp_timer.h"

#include <stdio.h>

#define SDA_PIN 0
#define SCL_PIN 1
#define FAN_PIN 6
#define LASER_PIN 5
#define EN_PIN 4
#define SERVO_R_PIN 7
#define SERVO_L_PIN 10

BNO080 myIMU;

//AsyncUDP  udp;//声明UDP对象
WiFiUDP Udp;
const char* wifi_SSID="HUAWEI-DFP";  //存储AP的名称信息
const char* wifi_Password="asdfghjkl";  //存储AP的密码信息

uint16_t udp_port=1122;  //存储需要监听的端口号

char incomingPacket[255];  //存储Udp客户端发过来的数据
IPAddress remote_IP(192,168,31,15);// 自定义远程监听 IP 地址//192,168,57,252//192.158.56.19 //192,168,50,30 192,168,50,70//


typedef struct 
{
    union 
    {
        uint8_t imuData[16];
        struct 
        {

          // float AccelX;
          // float AccelY;
          float AccelZ;

          // float GyroX;
          // float GyroY;
          float GyroZ;

          float roll;
          float pitch;        
        //  float yaw;
        };    

    };  
}IMU_t;

IMU_t IMU;

typedef struct
{
    union
    {
        uint8_t mozaData[16];
        struct
        {
            float fSteeringWheelAngle;
            int brake;
            int throttle;
            union
            {
                uint32_t buttons;
                struct
                {
                    uint32_t N : 1;
                    uint32_t WIP : 1;
                    uint32_t L : 1;
                    uint32_t D : 1;
                    uint32_t Ri : 1;
                    uint32_t U : 1;
                    uint32_t CAM : 1;
                    uint32_t RADIO : 1;
                    uint32_t FL : 1;
                    uint32_t PL : 1;
                    uint32_t BOX : 1;
                    uint32_t P : 1;
                    uint32_t S1 : 1;
                    uint32_t S2 : 1;
                    uint32_t HOME : 1;
                    uint32_t MENU : 1;
                    uint32_t START : 1;
                    uint32_t X : 1;
                    uint32_t A : 1;
                    uint32_t B : 1;
                    uint32_t Y : 1;
                    uint32_t R : 1;
                    uint32_t LG : 1;
                    uint32_t RG : 1;
                    uint32_t Other : 8;
                    /* data */
                };

            };
        };

    };
}MOZA_t;

MOZA_t mazaData;


void taskUDPread( void * parameter );
void taskUDPsend( void * parameter );
void onPacketCallBack(AsyncUDPPacket packet);

Servo M1;
Servo M2;
void setup()
{
  // Serial1.begin(115200);
  // Serial1.setPins(5,6);

  Serial.begin(115200);
  Serial.println();
  // Serial1.println("BNO080 Read Example");

  pinMode(EN_PIN,OUTPUT);
  pinMode(LASER_PIN,OUTPUT);
  // pinMode(FAN_PIN,OUTPUT);

  digitalWrite(EN_PIN,HIGH);
  digitalWrite(LASER_PIN,LOW);
  // digitalWrite(FAN_PIN,HIGH);



  Wire.begin(SDA_PIN, SCL_PIN, 400000);//16,15

  myIMU.begin();

  Wire.setClock(400000); //Increase I2C data rate to 400kHz

  myIMU.enableGyro(50); //Send data update every 50ms
  myIMU.enableAccelerometer(50); //Send data update every 50ms
  myIMU.enableRotationVector(50); //Send data update every 50ms


  // myIMU.enableAccelerometer(50);    //We must enable the accel in order to get MEMS readings even if we don't read the reports.
  // myIMU.enableRawAccelerometer(50); //Send data update every 50ms
  // myIMU.enableGyro(50);
  // myIMU.enableRawGyro(50);
  // myIMU.enableMagnetometer(50);
  // myIMU.enableRawMagnetometer(50);

  Serial.println(F("Gyro enabled"));
  Serial.println(F("Output in form x, y, z, in radians per second"));

  WiFi.mode(WIFI_STA);
  WiFi.begin(wifi_SSID, wifi_Password);
  while (!WiFi.isConnected())
  {
    delay(500);
    Serial.print(".");
  }
  Serial.println("Connected");
  Serial.print("IP Address:");
  Serial.println(WiFi.localIP());

  Udp.begin(udp_port); //启用UDP监听以接收数据

  //  while (!udp.listen(udp_port)) //等待udp监听设置成功
  // {
  // }
  // udp.onPacket(onPacketCallBack); //注册收到数据包事件

  M1.setPeriodHertz(50);
  M1.attach(SERVO_L_PIN, 0, 1000, 2000);
  M1.writeMicroseconds(1500);

  M2.setPeriodHertz(50);
  M2.attach(SERVO_R_PIN, 1, 1000, 2000);
  M2.writeMicroseconds(1500);

  ledcSetup(2, 200, 10);
  ledcAttachPin(FAN_PIN, 2);
  ledcWrite(2, 800);

  //xTaskCreatePinnedToCore(taskUDPread, "taskUDPread", 4096, NULL, 1, NULL,1);
 xTaskCreatePinnedToCore(taskUDPsend, "taskUDPsend", 4096, NULL, 1, NULL,0);

}



void taskUDPsend( void * parameter )
{
  while (1)
  {
   // static uint8_t i = 0;
 #if 1
  //Look for reports from the IMU
  if (myIMU.dataAvailable() == true)
  {

    // IMU.AccelX = myIMU.getAccelX();
    // IMU.AccelY = myIMU.getAccelY();
    IMU.AccelZ = myIMU.getAccelZ()-9.8;

    // IMU.GyroX = myIMU.getGyroX();
    // IMU.GyroY = myIMU.getGyroY();
    IMU.GyroZ = myIMU.getGyroZ();

    IMU.pitch =  (myIMU.getPitch()) * 180.0 / PI;
    IMU.roll = (myIMU.getRoll()) * 180.0 / PI; ; // Convert pitch to degrees
   // IMU.yaw = myIMU.getYaw()*180.0 / PI; // Convert yaw / heading to degrees

    // float roll = (myIMU.getRoll()) * 180.0 / PI; // Convert roll to degrees
    // float pitch = (myIMU.getPitch()) * 180.0 / PI; // Convert pitch to degrees
    // float yaw = (myIMU.getYaw()) * 180.0 / PI; // Convert yaw / heading to degrees

    Udp.beginPacket(remote_IP, 4124); //准备发送数据
    Udp.write(IMU.imuData, 16);
    Udp.println();
    Udp.endPacket();            //发送数据

    Serial.printf("roll:%.2f   pitch:%.2f  \r\n", IMU.roll,  IMU.pitch);
    //Serial.println();
  }
#endif

   delay(10);

  }

  
}


/*
N :     19
WIP:    20
L:      8
D:      7
Ri:      6
U:      5
CAM:    22
RADIO   23

FL      21
PL      34

BOX     33
P       32

S1      24
S2      37
HOME    25
MENU    38

START   36



X       3
A       1
B       2
Y       4

R       35

LG      13
RG      14

*/

void loop()
{
  static uint8_t i = 0;
 #if 0
  //Look for reports from the IMU
  if (myIMU.dataAvailable() == true)
  {
    // float x = myIMU.getGyroX();
    // float y = myIMU.getGyroY();

    // IMU.AccelX = myIMU.getAccelX();
    // IMU.AccelY = myIMU.getAccelY();
    IMU.AccelZ = myIMU.getAccelZ()-9.8;

    // IMU.GyroX = myIMU.getGyroX();
    // IMU.GyroY = myIMU.getGyroY();
    IMU.GyroZ = myIMU.getGyroZ();

    // float roll = myIMU.getRoll();
    // float pitch = myIMU.getPitch();
    // float yaw = myIMU.getYaw();

    // float roll = myIMU.getRoll(); // Convert roll to degrees
    // float pitch = myIMU.getPitch(); // Convert pitch to degrees
    // float yaw = myIMU.getYaw(); // Convert yaw / heading to degrees


    IMU.pitch =  myIMU.getPitch();
    IMU.roll = myIMU.getRoll(); // Convert pitch to degrees
   // IMU.yaw = myIMU.getYaw()*180.0 / PI; // Convert yaw / heading to degrees


    // float roll = (myIMU.getRoll()) * 180.0 / PI; // Convert roll to degrees
    // float pitch = (myIMU.getPitch()) * 180.0 / PI; // Convert pitch to degrees
    // float yaw = (myIMU.getYaw()) * 180.0 / PI; // Convert yaw / heading to degrees



    Udp.beginPacket(remote_IP, 4124); //准备发送数据
    Udp.write(IMU.imuData, 16);
    Udp.println();
    Udp.endPacket();            //发送数据

    //Serial.printf("roll:%.2f   pitch:%.2f  \r\n",IMU.roll, IMU.pitch);
    //Serial.println();
  }
#endif
  // M1.writeMicroseconds(1300);
  // M2.writeMicroseconds(1300);
  // delay(1000);
  // M1.writeMicroseconds(1700);
  // M2.writeMicroseconds(1700);
  delay(1000);
}


#endif

#if 1
//#pragma once
#include <Arduino.h>
#include <Wire.h>
#include <WiFi.h>
#include "Servo16.h"
#include <WIFIUdp.h> //引用以使用异步UDP
#include "SparkFun_BNO080_Arduino_Library.h" // Click here to get the library: http://librarymanager/All#SparkFun_BNO080
#include <AsyncUDP.h> //引用以使用异步UDP
#include "esp_rom_sys.h"
#include <soc/rtc_cntl_struct.h>
#include "esp_timer.h"
#include <stdio.h>
#include <ArduinoJson.h> // 需要安装ArduinoJson库

#define SDA_PIN 0
#define SCL_PIN 1
#define FAN_PIN 6
#define LASER_PIN 5
#define EN_PIN 4
#define SERVO_R_PIN 7
#define SERVO_L_PIN 10

BNO080 myIMU;

WiFiUDP Udp;
const char* wifi_SSID="csmy102";  //存储AP的名称信息
const char* wifi_Password="asdfghjkl";  //存储AP的密码信息

uint16_t udp_port=1122;  //存储需要监听的端口号

char incomingPacket[512];  //增大缓冲区大小以存储JSON数据
IPAddress remote_IP(192,168,31,15);// 自定义远程监听 IP 地址

// UDP接收数据结构
struct ControlData {
    float steering;     // 方向盘角度
    float throttle;     // 油门百分比
    float brake;        // 刹车百分比
    uint8_t buttons;    // 按钮状态
    bool valid;         // 数据是否有效
};

ControlData controlData;

typedef struct 
{
    union 
    {
        uint8_t imuData[16];
        struct 
        {
          float AccelZ;
          float GyroZ;
          float roll;
          float pitch;        
        };    
    };  
} IMU_t;

IMU_t IMU;

typedef struct
{
    union
    {
        uint8_t mozaData[16];
        struct
        {
            float fSteeringWheelAngle;
            int brake;
            int throttle;
            union
            {
                uint32_t buttons;
                struct
                {
                    uint32_t N : 1;
                    uint32_t WIP : 1;
                    uint32_t L : 1;
                    uint32_t D : 1;
                    uint32_t Ri : 1;
                    uint32_t U : 1;
                    uint32_t CAM : 1;
                    uint32_t RADIO : 1;
                    uint32_t FL : 1;
                    uint32_t PL : 1;
                    uint32_t BOX : 1;
                    uint32_t P : 1;
                    uint32_t S1 : 1;
                    uint32_t S2 : 1;
                    uint32_t HOME : 1;
                    uint32_t MENU : 1;
                    uint32_t START : 1;
                    uint32_t X : 1;
                    uint32_t A : 1;
                    uint32_t B : 1;
                    uint32_t Y : 1;
                    uint32_t R : 1;
                    uint32_t LG : 1;
                    uint32_t RG : 1;
                    uint32_t Other : 8;
                };
            };
        };
    };
} MOZA_t;

MOZA_t mazaData;

void taskUDPsend(void *parameter);
void parseUDPData(const char* jsonStr);
void controlServosAndLaser();

Servo M1;
Servo M2;

void setup()
{
    Serial.begin(115200);
    Serial.println();
    
    pinMode(EN_PIN, OUTPUT);
    pinMode(LASER_PIN, OUTPUT);
    digitalWrite(EN_PIN, HIGH);
    digitalWrite(LASER_PIN, LOW);
    
    // 初始化控制数据结构
    controlData.steering = 0;
    controlData.throttle = 0;
    controlData.brake = 0;
    controlData.buttons = 0;
    controlData.valid = false;
    
    Wire.begin(SDA_PIN, SCL_PIN, 400000);
    myIMU.begin();
    Wire.setClock(400000);
    
    myIMU.enableGyro(50);
    myIMU.enableAccelerometer(50);
    myIMU.enableRotationVector(50);
    
    Serial.println(F("Gyro enabled"));
    Serial.println(F("Output in form x, y, z, in radians per second"));
    
    WiFi.mode(WIFI_STA);
    WiFi.begin(wifi_SSID, wifi_Password);
    while (!WiFi.isConnected())
    {
        delay(500);
        Serial.print(".");
    }
    Serial.println("Connected");
    Serial.print("IP Address:");
    Serial.println(WiFi.localIP());
    
    Udp.begin(udp_port);
    Serial.print("UDP Listening on port: ");
    Serial.println(udp_port);
    
    // 初始化舵机
    M1.setPeriodHertz(50);
    M1.attach(SERVO_L_PIN, 0, 1000, 2000);
    M1.writeMicroseconds(1500);
    
    M2.setPeriodHertz(50);
    M2.attach(SERVO_R_PIN, 1, 1000, 2000);
    M2.writeMicroseconds(1500);
    
    // 初始化风扇
    ledcSetup(2, 200, 10);
    ledcAttachPin(FAN_PIN, 2);
    ledcWrite(2, 800);
    
    // 创建UDP发送任务
    xTaskCreatePinnedToCore(taskUDPsend, "taskUDPsend", 4096, NULL, 1, NULL, 0);
}

void loop()
{
    // 处理UDP接收
    int packetSize = Udp.parsePacket();
    if (packetSize) {
        int len = Udp.read(incomingPacket, sizeof(incomingPacket) - 1);
        if (len > 0) {
            incomingPacket[len] = '\0'; // 确保字符串以null结尾
            parseUDPData(incomingPacket);
        }
    }
    
    // 根据接收到的数据控制舵机和激光
    if (controlData.valid) {
        controlServosAndLaser();
        
        // 打印接收到的数据（可选，用于调试）
        static unsigned long lastPrintTime = 0;
        if (millis() - lastPrintTime > 100) { // 每100ms打印一次
            Serial.printf("Steering: %.1f°, Throttle: %.1f%%, Brake: %.1f%%\n", 
                          controlData.steering, controlData.throttle, controlData.brake);
            lastPrintTime = millis();
        }
    }
    
    delay(10); // 短暂延迟，避免占用过多CPU
}

void parseUDPData(const char* jsonStr) {
    // 使用ArduinoJson解析JSON数据
    StaticJsonDocument<512> doc;
    DeserializationError error = deserializeJson(doc, jsonStr);
    
    if (error) {
        Serial.print("JSON解析错误: ");
        Serial.println(error.c_str());
        controlData.valid = false;
        return;
    }
    
    // 提取数据
    controlData.steering = doc["steering"] | 0.0;
    controlData.throttle = doc["throttle"] | 0.0;
    controlData.brake = doc["brake"] | 0.0;
    controlData.buttons = doc["buttons"] | 0;
    controlData.valid = true;
}

void controlServosAndLaser() {
    // 1. 控制舵机（方向盘）
    // 将方向盘角度（-900°到+900°）映射到舵机脉冲宽度（1000-2000μs）
    // 注意：两个舵机可能需要对称运动，一个左转一个右转
    
    float steeringAngle = controlData.steering;
    
    // 限制方向盘角度范围
    if (steeringAngle < -900) steeringAngle = -900;
    if (steeringAngle > 900) steeringAngle = 900;
    
    // 将角度映射到舵机脉冲（1500±500μs）
    // 基本映射：-900° -> 1000μs, 0° -> 1500μs, +900° -> 2000μs
    int servoPulse = 1500 - (steeringAngle / 900.0) * 300;
    
    // 确保脉冲在安全范围内
    if (servoPulse < 1000) servoPulse = 1000;
    if (servoPulse > 2000) servoPulse = 2000;
    
    // 控制两个舵机
    // 根据你的机械结构，可能需要设置不同的方向
    // 这里假设两个舵机同向运动，如果需要对称运动，可以调整第二个舵机
    M1.writeMicroseconds(servoPulse - (controlData.throttle*2) + 200);
    M2.writeMicroseconds(servoPulse + (controlData.throttle*2) - 200); // 如果需要对称运动，可以改为 (3000 - servoPulse)
    
    // 2. 控制激光（油门和刹车）
    // 规则：油门控制激光打开，刹车控制激光关闭
    // 当油门超过10%时打开激光，当刹车超过10%时关闭激光
    
    if (controlData.brake > 10.0) {
        // 刹车优先：如果刹车超过10%，关闭激光
        digitalWrite(LASER_PIN, LOW);
        Serial.println("激光: 关闭 (刹车)");
    } else if (controlData.throttle > 10.0) {
        // 油门超过10%时打开激光
        digitalWrite(LASER_PIN, HIGH);
        Serial.println("激光: 打开 (油门)");
    } else {
        // 油门和刹车都低于阈值时，保持当前状态或关闭激光
        // 这里选择关闭激光
        digitalWrite(LASER_PIN, LOW);
    }
    
    // 3. 可选：根据按钮状态执行其他操作
    // 例如：某个按钮可以切换激光模式等
    if (controlData.buttons > 0) {
        // 这里可以根据具体的按钮位执行操作
        // 例如：如果第一个按钮按下，执行特定动作
        // 注意：这取决于你的按钮映射
    }
}

void taskUDPsend(void *parameter) {
    while (1) {
        // 发送IMU数据（保持原有功能）
        if (myIMU.dataAvailable() == true) {
            IMU.AccelZ = myIMU.getAccelZ() - 9.8;
            IMU.GyroZ = myIMU.getGyroZ();
            IMU.pitch = (myIMU.getPitch()) * 180.0 / PI;
            IMU.roll = (myIMU.getRoll()) * 180.0 / PI;
            
            Udp.beginPacket(remote_IP, 4124);
            Udp.write(IMU.imuData, 16);
            Udp.println();
            Udp.endPacket();
            
            // Serial.printf("roll:%.2f   pitch:%.2f\n", IMU.roll, IMU.pitch);
        }
        
        delay(10);
    }
}
#endif