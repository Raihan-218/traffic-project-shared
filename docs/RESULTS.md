# Results and limits

Module owner: Vaibhav Malav (evaluation)

Raw numbers are in `docs/results/`. Signal results come from simulation, not from a road.

## 1. Adaptive or fixed-time signals

Average delay per vehicle in seconds, one simulated hour, mean of 5 random seeds.
Demand is the D1 survey of 10 August 2026, scaled. Vehicles still waiting at the
end are included.

| Period | Demand | Fixed 30 s | Fixed, tuned | Adaptive | Adaptive, 30 % of vehicles missed |
|---|---|---|---|---|---|
| Morning peak | 50 % | 227.1 | 75.8 | **37.7** | 43.0 |
| Midday | 50 % | 94.1 | 53.9 | **32.6** | 37.9 |
| Evening peak | 50 % | 54.0 | 78.6 | **32.4** | 37.7 |
| Night | 50 % | 48.7 | 48.0 | **22.2** | 23.0 |
| Morning peak | 100 % | 741.7 | 727.8 | **596.3** | 607.3 |
| Evening peak | 100 % | 595.5 | 607.6 | **440.3** | 442.2 |

Adaptive control had the lowest delay in all 16 conditions tested. At full survey
demand every method is overloaded: giving one approach at a time a green does not
offer enough capacity, so delays stay long. Adaptive control shares capacity
better, but cannot create more road.

Assumptions: approach width 10.5 m (525 PCU per hour per metre), free left turns,
and sheets V_13 and V_14 are a separate carriageway. Please confirm these on site.

## 2. Ambulance priority

Time an ambulance spends in queues while crossing three junctions (40 seeds).

| Demand | Without priority | With priority | Worst case with priority |
|---|---|---|---|
| 25 % | 41.9 s | **5.1 s** | 10 s |
| 50 % | 49.8 s | **9.0 s** | 16 s |
| 75 % | 52.5 s | **10.3 s** | 18 s |

## 3. Coordination between junctions

Sharing traffic data between junctions changed the average delay by about 1 % or
less (for example 23.4 s to 23.3 s at 50 % demand). The benefit of the link is
passing ambulance priority ahead, not shorter everyday delays. J2 and J3 are
demonstration junctions with assumed demand.

## 4. Vehicle detection

300 random Bengaluru CCTV images from the UVH-26 validation split, IoU 0.5.

| Model | Precision | Recall | F1 | Count error per image |
|---|---|---|---|---|
| YOLO11s trained on UVH-26 (used here) | 0.811 | 0.804 | **0.807** | 15.0 % |
| YOLO11s trained on COCO | 0.519 | 0.359 | 0.424 | 33.8 % |

The UVH-26 model was **trained and published by AIM @ IISc**, not by this team.
COCO has no auto-rickshaw class, which explains part of the difference. IISc may
have used the validation split to choose its model, so the score can be slightly
optimistic. Weakest classes: truck and bicycle (F1 about 0.61).

Tracking was tried on a European motorway clip only. It ran, but drew one false
truck and missed some cars. Accuracy on video of the target junction is unknown.

## 5. Ambulance detection

YOLO11n trained by this project on 328 ambulance photos (Open Images) and 240
CCTV images without ambulances. Tested on 61 unseen ambulance photos and 300
other CCTV images.

| Confidence | Ambulances found | CCTV images with a false alarm |
|---|---|---|
| 0.4 | 86.9 % | 3 of 300 |
| **0.5 (used)** | **75.4 %** | **1 of 300** |
| 0.6 | 59.0 % | 1 of 300 |

These are single images. In use, an alarm needs 3 of the last 5 frames. The
threshold was chosen on these same images, so expect somewhat lower results.
False alarms were vans, a minibus and trucks. Most ambulance photos are not from
India: Indian ambulance images should be added before relying on this model.

## 6. Data quality

- D1, D2 and D3 are the same junction on 10, 11 and 12 August 2026. Every non-zero
  count in D3 equals the average of D1 and D2, so D3 is not independent. Only D1 is used.
- In 328 D1 rows the reported slow-vehicle total does not match its parts.

## 7. Not yet tested

Real GPIO pins and LEDs, a live camera, video of the target junction, and running
for more than about half an hour.

## Reproduce

```powershell
python -m decision.compare
python -m decision.compare_network --seeds 40 --first-seed 101
..\venv\Scripts\python -m detection.evaluate --data ..\assets\uvh26 --weights ..\assets\weights\uvh26_yolo11s.pt
```

## Sources

- A. Sharma et al., *The Urban Vision Hackathon Dataset and Models*, arXiv:2511.02563, 2025. Data CC BY 4.0, models Apache 2.0.
- A. Irrahman et al., *Adaptive vehicle counting method using YOLOv10 integrated with BoostTrack at symmetrical traffic light intersections*, Franklin Open 16, 100720, 2026.
- Open Images: annotations CC BY 4.0, images listed as CC BY 2.0.
- Ultralytics YOLO, AGPL-3.0.
