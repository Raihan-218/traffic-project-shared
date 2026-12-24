# Lab guide: Raspberry Pi and LEDs

## Bring

Raspberry Pi with Raspberry Pi OS, 4 red, 4 yellow and 4 green LEDs, 12 resistors
(330 ohm suits ordinary 5 mm LEDs), breadboard, jumper wires, and a laptop with
the backend working. Laptop and Pi must be on the same network.

## 1. Wire the LEDs with the Pi switched off

GPIO pin, resistor, long LED leg; short LED leg to a GND pin. Numbers are BCM,
not physical positions, and come from `config.py`.

| J1 approach | J2/J3 approach | Red | Yellow | Green |
|---|---|---|---|---|
| Nindar | North | 4 | 5 | 6 |
| Delhi | East | 17 | 18 | 22 |
| Chomu Pulia | South | 23 | 24 | 25 |
| Mansarovar | West | 12 | 13 | 16 |

Start with one approach and add the rest when it works. Traffic-light modules
that need more current than a single LED must be switched by a transistor with
their own supply, never directly from a GPIO pin.

## 2. Start the backend so the Pi can reach it

```powershell
..\venv-server\Scripts\python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

Allow Python on *private* networks if Windows asks. Find the laptop's IPv4
address with `ipconfig`.

## 3. Start the agent on the Pi

```bash
sudo apt install -y python3-gpiozero python3-lgpio
git clone https://github.com/vaibhav3209/SKIT_DS_2023_2027_18
cd SKIT_DS_2023_2027_18
export DEVICE_KEY='same value as DEVICE_KEY in the laptop .env'
python3 -m hardware.pi_agent --server http://LAPTOP_IP:8000 --junction J1
```

The first line must say `GPIO mode: Raspberry Pi hardware`. If it says
`SIMULATION`, gpiozero could not use the pins. The dashboard should then show
"Signal hardware connected".

## 4. Checks to record for the report

| Check | Expected |
|---|---|
| Watch two full changes | Green, yellow 3 s, all red 2 s, next green |
| Press "Give priority" for a red approach | It turns green after yellow and all red |
| Stop the backend | After 5 s the Pi runs its own fixed cycle |
| Start the backend again | The Pi follows it again, with yellow before red |
| Wrong DEVICE_KEY | The Pi does not follow the server |

## 5. Camera

Record a few minutes of an approach from a fixed, high position with the queue
and stop line visible. Then draw a zone and run the detector:

```powershell
..\venv\Scripts\python -m detection.draw_zone --source video.mp4 --out zones\J1-Delhi.json
..\venv\Scripts\python -m detection.camera --source video.mp4 --junction J1 --approach Delhi `
    --zone zones\J1-Delhi.json --weights ..\assets\weights\uvh26_yolo11s.pt --show
```

A junction leaves the fallback cycle only when all four approaches send counts.
With one camera, use four recorded videos.

The connection uses HTTP. Commands to the Pi are signed, but the device key
itself is sent with each request, so use a private network or put HTTPS in front.
