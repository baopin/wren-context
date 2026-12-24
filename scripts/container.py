import signal,subprocess,time
from pathlib import Path
root=Path(__file__).resolve().parents[1]
command=[str(root/'scripts/python'),str(root/'scripts/manage.py')]
subprocess.run(command+['start'],check=True)
stopped=False
def stop(*args):
 global stopped
 stopped=True
signal.signal(signal.SIGTERM,stop)
signal.signal(signal.SIGINT,stop)
try:
 while not stopped:time.sleep(1)
finally:subprocess.run(command+['stop'],check=True)
