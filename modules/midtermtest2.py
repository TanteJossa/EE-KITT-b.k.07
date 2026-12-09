import time
from modules.module1.kitt import KITT
kitt = KITT('COM4', 10000, 5000, 2500, 0xDEADBEEF)
Test 1: Baken aanzetten ZONDER configure_beacon (fabrieksinstelling)
kitt.start_beacon()
time.sleep(1.0)
kitt.port.write(b'S
')
print("=== STATUS 1 (zonder configure) ===")
print(kitt.port.read_until(b'\x04').decode('utf-8', errors='ignore'))
Test 2: Nu MET configure_beacon
kitt.configure_beacon()
time.sleep(0.1)
kitt.start_beacon()
time.sleep(1.0)
kitt.port.write(b'S
')
print("=== STATUS 2 (met configure) ===")
print(kitt.port.read_until(b'\x04').decode('utf-8', errors='ignore'))
kitt.stop_beacon()
kitt.close()
